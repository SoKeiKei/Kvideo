// 审片意见：用户在剪辑台里按时间点记意见，存到集目录 review/意见.json（格式 kvideo-review/1，kv.py review 读写同一份），
// 截图在后台向引擎要一帧存到 review/frames/<编号>.jpg；点“提交本轮修改 / 通过”时按 review/推送.json 的设置通知助手。
// 工程在集目录的 project/ 里，所以不需要另外“关联”：工程的上一级就是集目录。不往工程目录写，免得进版本历史。
//   GET    /kv/api/review                      意见列表、轮次、推送设置、可复制的正文
//   POST   /kv/api/review/comments             记一条 {t, text, comp?, duration?}
//   PATCH  /kv/api/review/comments/<c>         改文字 / 状态 {text?, status?}
//   DELETE /kv/api/review/comments/<c>         删除（连截图）
//   POST   /kv/api/review/comments/<c>/frame   重新截图
//   GET    /kv/api/review/frames/<c>.jpg       截图
//   POST   /kv/api/review/submit               {state: changes|approved, note?}
import { execFile } from 'node:child_process';
import { realpathSync } from 'node:fs';
import { readFile, rm } from 'node:fs/promises';
import type { IncomingMessage, ServerResponse } from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { KvideoError, readBody, readText, sendFile, sendJson, withLock, writeAtomic } from './common.ts';

export const REVIEW_SCHEMA = 'kvideo-review/1';
const NOTIFY_TIMEOUT_MS = 10_000;
const FRAME_TIMEOUT_MS = 90_000;
const NOTIFY_MAX_LIST = 20;
const MAX_TEXT = 2000;

type Project = { dir: string; id: string; port: number; episode: string | null; name: string };
type Status = 'open' | 'fixed' | 'confirmed';
type State = 'reviewing' | 'changes' | 'approved';
type Comment = { id: string; t: number; text: string; status: Status; round: number; createdAt: string; frame: string | null; reply: string; projectId: string; comp: string; updatedAt?: string; repliedAt?: string };
type Data = { schema: string; projectId: string; round: number; state: State; submittedAt: string | null; note: string; comments: Comment[] };
type Notify = { mode: 'none' | 'wait' | 'command' | 'cmux'; command?: string[]; cmux?: string };

export const validCommentId = (id: string) => /^c\d{1,6}$/.test(id);

export function fmtTime(seconds: number) {
  const s = Math.round(Math.max(0, seconds) * 10) / 10, m = Math.floor(s / 60);
  return `${m}:${(s - m * 60).toFixed(1).padStart(4, '0')}`;
}

/** 意见放哪：集目录（工程的上一级）。没有集卡的工程（单独打开的目录）也放上一级的 review/。 */
function base(p: Project) {
  const b = p.episode ?? path.dirname(p.dir);
  return { base: b, file: path.join(b, 'review', '意见.json'), frames: path.join(b, 'review', 'frames'), name: p.name };
}

/** 有没有助手在后台跑 kv.py review wait 等这一集提交（它每 2 秒写一次心跳 review/.助手在等.json）。 */
async function assistantWaiting(b: string): Promise<boolean> {
  try {
    const w = JSON.parse((await readText(path.join(b, 'review', '.助手在等.json'))) ?? 'null');
    if (!w || !Number.isInteger(w.pid) || !(Date.now() / 1000 - Number(w.beat) < 15)) return false;
    try { process.kill(w.pid, 0); return true; } catch (e) { return (e as NodeJS.ErrnoException).code === 'EPERM'; }
  } catch { return false; }
}

async function notifyOf(b: string): Promise<Notify> {
  try {
    const raw = JSON.parse((await readText(path.join(b, 'review', '推送.json'))) ?? 'null');
    if (raw?.mode === 'command' && Array.isArray(raw.command) && raw.command.length && raw.command.every((x: unknown) => typeof x === 'string')) return { mode: 'command', command: raw.command };
    if (raw?.mode === 'cmux' && typeof raw.cmux === 'string' && raw.cmux && !raw.cmux.startsWith('-')) return { mode: 'cmux', cmux: raw.cmux };
    if (raw?.mode === 'wait') return { mode: 'wait' };
  } catch { /* 没设置就不推送 */ }
  return { mode: 'none' };
}

const emptyData = (projectId: string): Data => ({ schema: REVIEW_SCHEMA, projectId, round: 1, state: 'reviewing', submittedAt: null, note: '', comments: [] });

function normalize(raw: any, projectId: string): Data {
  const data = emptyData(projectId);
  if (Number.isInteger(raw.round) && raw.round > 0) data.round = raw.round;
  if (['reviewing', 'changes', 'approved'].includes(raw.state)) data.state = raw.state;
  if (typeof raw.submittedAt === 'string') data.submittedAt = raw.submittedAt;
  if (typeof raw.note === 'string') data.note = raw.note;
  if (Array.isArray(raw.comments)) data.comments = raw.comments.filter((c: any) => c && typeof c === 'object' && typeof c.id === 'string' && Number.isFinite(c.t))
    .map((c: any) => ({ ...c, status: ['open', 'fixed', 'confirmed'].includes(c.status) ? c.status : 'open', text: String(c.text ?? ''), reply: String(c.reply ?? ''),
      frame: typeof c.frame === 'string' ? c.frame : null, round: Number.isInteger(c.round) ? c.round : 1, comp: typeof c.comp === 'string' ? c.comp : 'index.html',
      projectId: typeof c.projectId === 'string' ? c.projectId : projectId }));
  return { ...raw, ...data };
}

async function readData(file: string, projectId: string): Promise<Data> {
  let text: string;
  try { text = await readFile(file, 'utf8'); }
  catch (error) { if ((error as NodeJS.ErrnoException).code === 'ENOENT') return emptyData(projectId); throw error; }
  let raw: any;
  try { raw = JSON.parse(text.replace(/^﻿/, '')); } catch { raw = null; }
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw new KvideoError(409, `${file} 写坏了，读不出来。我没有改动它；请让助手修好后再记意见`);
  return normalize(raw, projectId);
}

/** 每次都重新从磁盘读：助手可能刚用 kv.py review reply 回应过。 */
function changeData<T>(file: string, projectId: string, fn: (d: Data) => T): Promise<T> {
  return withLock(file, async () => {
    const d = await readData(file, projectId);
    const r = fn(d);
    await writeAtomic(file, JSON.stringify(d, null, 2) + '\n');
    return r;
  });
}

// ---------- 截图队列：一次一张 ----------
const queue: { key: string; run: () => Promise<void> }[] = [];
const pending = new Set<string>();
const errors = new Map<string, string>();
let running = false;

async function pump() {
  if (running) return;
  running = true;
  try {
    while (queue.length) {
      const job = queue.shift()!;
      try { await job.run(); errors.delete(job.key); }
      catch (e) { errors.set(job.key, (e as Error).message.slice(0, 200) || '截图失败'); }
      finally { pending.delete(job.key); }
    }
  } finally { running = false; }
}

const frameState = (file: string, id: string) => ({ framePending: pending.has(file + id), frameError: errors.get(file + id) ?? null });

function enqueueFrame(p: Project, c: Pick<Comment, 'id' | 'createdAt' | 't' | 'comp'>, duration?: number) {
  const { file, frames } = base(p);
  const key = file + c.id;
  if (pending.has(key)) return;
  pending.add(key); errors.delete(key);
  queue.push({ key, run: async () => {
    const at = duration && duration > 0.1 ? Math.min(c.t, duration - 0.05) : c.t;
    const url = new URL(`/api/projects/${encodeURIComponent(p.id)}/thumbnail/${encodeURIComponent(c.comp)}`, `http://127.0.0.1:${p.port}`);
    url.searchParams.set('t', Math.max(0, at).toFixed(3));
    url.searchParams.set('format', 'jpeg');
    url.searchParams.set('output', 'source');
    const r = await fetch(url, { signal: AbortSignal.timeout(FRAME_TIMEOUT_MS) });
    if (!r.ok) throw new Error(`截图失败（引擎返回 ${r.status}）`);
    const image = Buffer.from(await r.arrayBuffer());
    if (image.length < 64 || image[0] !== 0xff || image[1] !== 0xd8) throw new Error('截图失败（返回的不是图片）');
    const target = path.join(frames, c.id + '.jpg');
    await writeAtomic(target, image);
    const kept = await changeData(file, p.id, d => {
      const found = d.comments.find(x => x.id === c.id && x.createdAt === c.createdAt);
      if (found) found.frame = `review/frames/${c.id}.jpg`;
      return Boolean(found);
    });
    if (!kept) await rm(target, { force: true });
  } });
  void pump();
}

// ---------- 通知助手 ----------
const lastPush = new Map<string, { mode: string; ok: boolean; error: string | null; at: string }>();

function inTempDir(dir: string) {
  const real = (x: string) => { try { return realpathSync(x); } catch { return x; } };
  const under = (t: string, r: string) => { const rel = path.relative(r, t); return rel === '' || (!rel.startsWith('..') && !path.isAbsolute(rel)); };
  const roots = [os.tmpdir(), ...(process.platform === 'win32' ? [] : ['/tmp', '/private/tmp', '/var/folders', '/private/var/folders'])];
  const t = real(dir);
  return roots.some(r => under(t, r) || under(t, real(r)));
}

function runProgram(candidates: string[], args: string[], text: string, env: NodeJS.ProcessEnv, label: string): Promise<{ ok: boolean; error: string | null }> {
  return new Promise(resolve => {
    const attempt = (i: number) => {
      const child = execFile(candidates[i]!, args, { timeout: NOTIFY_TIMEOUT_MS, maxBuffer: 1024 * 1024, env, windowsHide: true }, (error, stdout, stderr) => {
        if (!error) return resolve({ ok: true, error: null });
        if ((error as NodeJS.ErrnoException).code === 'ENOENT') {
          if (i + 1 < candidates.length) return attempt(i + 1);
          return resolve({ ok: false, error: `找不到${label}程序：${candidates[0]}` });
        }
        if (error.killed) return resolve({ ok: false, error: `${label}超过 ${NOTIFY_TIMEOUT_MS / 1000} 秒没响应` });
        resolve({ ok: false, error: String(stderr || stdout || error.message).trim().split('\n').pop()!.slice(0, 200) || `${label}命令失败` });
      });
      child.stdin?.on('error', () => {});
      child.stdin?.end(text);
    };
    attempt(0);
  });
}

async function pushNotify(b: string, n: Notify, text: string, state: State) {
  if (n.mode === 'none' || n.mode === 'wait') return null;
  let r: { ok: boolean; error: string | null };
  if (inTempDir(b) && process.env.KVIDEO_REVIEW_NOTIFY_ALLOW_TMP !== '1') r = { ok: false, error: '集目录在系统临时目录里，按约定不推送' };
  else if (n.mode === 'cmux') {
    const list = ['cmux', process.env.CMUX_BUNDLED_CLI_PATH, process.env.KVIDEO_CMUX_PATH, process.platform === 'darwin' ? '/Applications/cmux.app/Contents/Resources/bin/cmux' : undefined].filter(Boolean) as string[];
    r = await runProgram(list, ['agent', 'message', n.cmux!, '--from', 'Kvideo 审片', '-'], text, process.env, ' cmux ');
  } else {
    const [program, ...args] = n.command!;
    r = await runProgram([program!], args, text, { ...process.env, KVIDEO_REVIEW_STATE: state, KVIDEO_REVIEW_EPISODE: b }, '通知');
  }
  const rec = { mode: n.mode, ok: r.ok, error: r.error, at: new Date().toISOString() };
  lastPush.set(b, rec);
  return rec;
}

const oneLine = (t: string) => t.replace(/\s*\n\s*/g, ' / ').trim();

function message(d: Data, b: string, name: string) {
  const open = d.comments.filter(c => c.status === 'open').sort((a, c) => a.t - c.t);
  const fixed = d.comments.filter(c => c.status === 'fixed');
  const head = d.state === 'approved' ? `Kvideo 审片：用户点了“通过”（第 ${d.round} 轮）。`
    : d.state === 'changes' ? `Kvideo 审片：用户点了“提交本轮修改”（第 ${d.round} 轮），待改意见 ${open.length} 条。`
      : `Kvideo 审片：用户正在审（第 ${d.round} 轮，还没提交），目前待改意见 ${open.length} 条。`;
  const lines = [head, `集：${name}（${b}）`];
  if (d.state !== 'approved' || open.length) {
    for (const c of open.slice(0, NOTIFY_MAX_LIST)) lines.push(`${c.id}  [${fmtTime(c.t)}]  ${oneLine(c.text)}`);
    if (open.length > NOTIFY_MAX_LIST) lines.push(`还有 ${open.length - NOTIFY_MAX_LIST} 条没列出`);
  }
  if (d.note.trim()) lines.push(`用户的整体备注：${oneLine(d.note)}`);
  if (d.state === 'approved') {
    if (open.length) lines.push(`注意：还有 ${open.length} 条意见没改，先问用户是不是不用改了。`);
    if (fixed.length) lines.push(`有 ${fixed.length} 条“已改”用户没点确认。`);
    lines.push('导出仍要等用户明确说“导出”。');
  }
  lines.push('', `看详情和截图：python3 tools/kv.py review "${b}"`);
  if (d.state !== 'approved') lines.push(`改完逐条回应：python3 tools/kv.py review reply "${b}" <编号> --status fixed --note "怎么改的"`);
  return lines.join('\n');
}

function cleanComp(value: unknown) {
  const comp = typeof value === 'string' && value && value !== 'master' ? value : 'index.html';
  if (comp.length > 300 || /[\u0000-\u001f\\]/.test(comp) || comp.startsWith('/') || comp.split('/').includes('..') || !comp.endsWith('.html')) throw new KvideoError(400, '合成路径不对');
  return comp;
}

// ---------- HTTP ----------
export async function reviewHttp(req: IncomingMessage, res: ServerResponse, url: URL, current: () => Project | null) {
  const p = current();
  if (!p) return sendJson(res, 409, { error: '剪辑台还没打开工程' });
  const route = url.pathname.slice('/kv/api/review'.length).match(/^\/?(?:(comments|frames|submit)(?:\/(c\d+)(\.jpg|\/frame)?)?)?$/);
  if (!route) return sendJson(res, 404, { error: '没有这个审片接口' });
  const [, section, id, tail] = route;
  const m = req.method || 'GET';
  const { base: b, file, frames, name } = base(p);
  try {
    if (!section && m === 'GET') {
      const d = await readData(file, p.id);
      const n = await notifyOf(b);
      return sendJson(res, 200, {
        projectId: p.id, linked: { name, episodeDir: b }, linkError: p.episode ? null : '这个工程不在集目录里，意见记在它上一级的 review/ 里',
        round: d.round, state: d.state, submittedAt: d.submittedAt, note: d.note,
        comments: d.comments.map(c => ({ ...c, ...frameState(file, c.id) })).sort((a, c) => a.t - c.t),
        notify: { mode: n.mode, last: lastPush.get(b) ?? null }, message: message(d, b, name), waiting: await assistantWaiting(b),
      });
    }
    if (section === 'comments' && !id && m === 'POST') {
      const body = await readBody(req, 64 * 1024);
      const t = Number(body?.t), text = typeof body?.text === 'string' ? body.text.trim() : '';
      if (!Number.isFinite(t) || t < 0 || t > 86_400) throw new KvideoError(400, '意见要有时间点');
      if (!text) throw new KvideoError(400, '意见不能是空的');
      if (text.length > MAX_TEXT) throw new KvideoError(400, `意见太长了（最多 ${MAX_TEXT} 字）`);
      const comp = cleanComp(body?.comp);
      const c = await changeData(file, p.id, d => {
        if (d.state !== 'reviewing') { d.round += 1; d.state = 'reviewing'; }
        const n = d.comments.reduce((max, x) => Math.max(max, Number(/^c(\d+)$/.exec(x.id)?.[1] ?? 0)), 0) + 1;
        const c: Comment = { id: 'c' + n, t: Math.round(t * 100) / 100, text, status: 'open', round: d.round, createdAt: new Date().toISOString(), frame: null, reply: '', projectId: p.id, comp };
        d.projectId = p.id; d.comments.push(c);
        return c;
      });
      enqueueFrame(p, c, Number(body?.duration) || undefined);
      return sendJson(res, 201, { ...c, ...frameState(file, c.id) });
    }
    if (section === 'comments' && id && !tail && m === 'PATCH') {
      const body = await readBody(req, 64 * 1024);
      const text = typeof body?.text === 'string' ? body.text.trim() : undefined;
      if (text !== undefined && (!text || text.length > MAX_TEXT)) throw new KvideoError(400, '意见不能是空的，也不能超过 2000 字');
      if (body?.status !== undefined && !['open', 'fixed', 'confirmed'].includes(body.status)) throw new KvideoError(400, '状态只能是 open / fixed / confirmed');
      const found = await changeData(file, p.id, d => {
        const c = d.comments.find(x => x.id === id);
        if (!c) return null;
        if (text !== undefined) c.text = text;
        if (body?.status) c.status = body.status;
        c.updatedAt = new Date().toISOString();
        return c;
      });
      if (!found) throw new KvideoError(404, '没有这条意见');
      return sendJson(res, 200, { ...found, ...frameState(file, id) });
    }
    if (section === 'comments' && id && !tail && m === 'DELETE') {
      const removed = await changeData(file, p.id, d => { const i = d.comments.findIndex(x => x.id === id); return i < 0 ? null : d.comments.splice(i, 1)[0]; });
      if (!removed) throw new KvideoError(404, '没有这条意见');
      await rm(path.join(frames, id + '.jpg'), { force: true });
      return sendJson(res, 200, { deleted: true });
    }
    if (section === 'comments' && id && tail === '/frame' && m === 'POST') {
      const body = await readBody(req, 4096).catch(() => ({}));
      const c = (await readData(file, p.id)).comments.find(x => x.id === id);
      if (!c) throw new KvideoError(404, '没有这条意见');
      enqueueFrame(p, c, Number(body?.duration) || undefined);
      return sendJson(res, 202, frameState(file, id));
    }
    if (section === 'frames' && id && tail === '.jpg' && (m === 'GET' || m === 'HEAD')) return sendFile(res, path.join(frames, id + '.jpg'));
    if (section === 'submit' && !id && m === 'POST') {
      const body = await readBody(req, 64 * 1024);
      const state = body?.state;
      if (state !== 'changes' && state !== 'approved') throw new KvideoError(400, '只能提交“提交本轮修改”或“通过”');
      const note = typeof body?.note === 'string' ? body.note.trim().slice(0, MAX_TEXT) : '';
      const d = await changeData(file, p.id, d => {
        if (state === 'changes' && !note && !d.comments.some(c => c.status === 'open')) throw new KvideoError(400, '没有待改的意见。要是都满意，点“通过”');
        d.state = state; d.submittedAt = new Date().toISOString(); d.note = note; d.projectId = p.id;
        return structuredClone(d);
      });
      const text = message(d, b, name);
      const waiting = await assistantWaiting(b);
      const n = await notifyOf(b);
      const notify = await pushNotify(b, n, text, state);
      return sendJson(res, 200, { state, round: d.round, submittedAt: d.submittedAt, message: text, notify, mode: n.mode, waiting, linked: true });
    }
    return sendJson(res, 405, { error: '不支持这个请求方式' });
  } catch (e) {
    if (res.headersSent) { res.destroy(); return true; }
    return sendJson(res, e instanceof KvideoError ? e.status : 400, { error: e instanceof Error ? e.message : '操作失败' });
  }
}
