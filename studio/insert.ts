// “文本”页（剪辑台左上，零件库旁边）：在播放头插入一段文字（中性默认样式，不套风格包），给选中的元素加入场 / 强调 / 出场动效。
// 直接改工程文件（文字进 index.html；动效写进元素所在文件的 GSAP 时间线），引擎会发现文件变了、记进版本历史、刷新预览。
// 插入的文字元素带 data-kv-insert="text"。动效写成普通的 GSAP 一行（引擎“属性 → 动画”能读能改），不加记号：
// 列出、改时长、删除、入场出场的替换都走引擎自己的动画接口（studio_inspect / update / delete_animation，在 text.js 里）。
import path from 'node:path';
import type { IncomingMessage, ServerResponse } from 'node:http';
import { KvideoError, readBody, readText, sendJson, withLock, writeAtomic } from './common.ts';

type Project = { dir: string; id: string };

const FONT = '"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC","Source Han Sans SC",sans-serif';

/** 文字预设：只决定一开始的样子，插入后在画面里拖位置、双击改字、右侧“设计”页改颜色字号。 */
export const TEXT_PRESETS: Record<string, { name: string; style: (w: number, h: number) => string }> = {
  title: {
    name: '大标题',
    style: (w, h) => `left:${r(w * 0.06)}px;top:${r(h * (h > w ? 0.28 : 0.2))}px;width:${r(w * 0.88)}px;text-align:center;font-size:${r(w * (h > w ? 0.085 : 0.06))}px;font-weight:900;color:#ffffff;line-height:1.2;text-shadow:0 0 ${r(w * 0.006)}px rgba(0,0,0,.6),${s(w, 4)} ${s(w, 4)} 0 #111,-${s(w, 4)} ${s(w, 4)} 0 #111,${s(w, 4)} -${s(w, 4)} 0 #111,-${s(w, 4)} -${s(w, 4)} 0 #111,0 ${s(w, 7)} 0 #111;`,
  },
  note: {
    name: '说明条',
    style: (w, h) => `left:0;right:0;margin:0 auto;width:fit-content;max-width:${r(w * 0.86)}px;top:${r(h * (h > w ? 0.62 : 0.7))}px;text-align:center;font-size:${r(w * (h > w ? 0.05 : 0.032))}px;font-weight:700;color:#ffffff;line-height:1.3;background:rgba(0,0,0,.62);padding:.35em .8em;border-radius:.4em;`,
  },
  tag: {
    name: '小标签',
    style: (w, h) => `left:${r(w * 0.06)}px;top:${r(h * (h > w ? 0.14 : 0.1))}px;width:fit-content;max-width:${r(w * 0.6)}px;font-size:${r(w * (h > w ? 0.04 : 0.026))}px;font-weight:700;color:#111111;line-height:1.3;background:#FFD400;padding:.25em .6em;border-radius:.25em;`,
  },
};
const r = (x: number) => Math.round(x);
const s = (w: number, px1080: number) => `${Math.max(1, Math.round(px1080 * w / 1080))}px`;

type Slot = 'in' | 'emph' | 'out';
const f2 = (x: number) => String(Math.round(x * 100) / 100);
/** 动效预设。code(选择器, 开始秒, 时长) 返回一行 GSAP；slot 决定默认什么时候开始：入场 = 元素出现时，出场 = 元素消失前，强调 = 播放头。 */
export const FX: Record<string, { name: string; slot: Slot; dur: number; code: (sel: string, at: string, d: number) => string }> = {
  fadeIn: { name: '淡入', slot: 'in', dur: 0.5, code: (q, at, d) => `tl.from(${q}, { opacity: 0, duration: ${f2(d)}, ease: "power1.out" }, ${at});` },
  upIn: { name: '上滑进入', slot: 'in', dur: 0.6, code: (q, at, d) => `tl.from(${q}, { opacity: 0, y: 80, duration: ${f2(d)}, ease: "power3.out" }, ${at});` },
  popIn: { name: '弹出', slot: 'in', dur: 0.5, code: (q, at, d) => `tl.from(${q}, { opacity: 0, scale: 0.6, duration: ${f2(d)}, ease: "back.out(2)" }, ${at});` },
  wipeIn: { name: '擦除进入', slot: 'in', dur: 0.6, code: (q, at, d) => `tl.fromTo(${q}, { clipPath: "inset(0% 100% 0% 0%)" }, { clipPath: "inset(0% 0% 0% 0%)", duration: ${f2(d)}, ease: "power2.inOut" }, ${at});` },
  blurIn: { name: '模糊进入', slot: 'in', dur: 0.6, code: (q, at, d) => `tl.from(${q}, { opacity: 0, filter: "blur(20px)", duration: ${f2(d)}, ease: "power2.out" }, ${at});` },
  pulse: { name: '放大一下', slot: 'emph', dur: 0.36, code: (q, at, d) => `tl.to(${q}, { scale: 1.15, duration: ${f2(d / 2)}, yoyo: true, repeat: 1, ease: "power1.inOut" }, ${at});` },
  shake: { name: '抖动', slot: 'emph', dur: 0.5, code: (q, at, d) => `tl.to(${q}, { keyframes: { x: [0, -14, 14, -10, 10, -5, 5, 0] }, duration: ${f2(d)}, ease: "none" }, ${at});` },
  flash: { name: '闪烁', slot: 'emph', dur: 0.48, code: (q, at, d) => `tl.to(${q}, { opacity: 0.2, duration: ${f2(d / 4)}, yoyo: true, repeat: 3, ease: "none" }, ${at});` },
  fadeOut: { name: '淡出', slot: 'out', dur: 0.5, code: (q, at, d) => `tl.to(${q}, { opacity: 0, duration: ${f2(d)}, ease: "power1.in" }, ${at});` },
  downOut: { name: '下滑消失', slot: 'out', dur: 0.5, code: (q, at, d) => `tl.to(${q}, { opacity: 0, y: 60, duration: ${f2(d)}, ease: "power2.in" }, ${at});` },
  shrinkOut: { name: '缩小消失', slot: 'out', dur: 0.4, code: (q, at, d) => `tl.to(${q}, { opacity: 0, scale: 0.6, duration: ${f2(d)}, ease: "back.in(2)" }, ${at});` },
};

const esc = (t: string) => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const num = (v: unknown) => { const n = Number(v); return Number.isFinite(n) ? n : null; };
const attr = (tag: string, name: string) => new RegExp(`\\s${name}="([^"]*)"`).exec(tag)?.[1] ?? null;
const round3 = (x: number) => Math.round(x * 1000) / 1000;

/** 上一次插入前的文件内容（每个文件一份），给“撤销上一步”用；文件之后被别处改过就不撤。 */
const lastUndo = new Map<string, { before: string; after: string; what: string }>();

function rootInfo(html: string) {
  const m = /<[a-z]+\b[^>]*\bdata-composition-id="[^"]*"[^>]*>/i.exec(html);
  if (!m) throw new KvideoError(409, 'index.html 里找不到根合成（data-composition-id）');
  const tag = m[0];
  return { w: num(attr(tag, 'data-width')) ?? 1920, h: num(attr(tag, 'data-height')) ?? 1080, duration: num(attr(tag, 'data-duration')) };
}

/** 时间线脚本：找到 window.__timelines['x'] = 变量 这一句，动效行插在它前面。 */
function timelineAnchor(html: string) {
  const m = /^[ \t]*window\.__timelines\[\s*['"][^'"]+['"]\s*\]\s*=\s*([A-Za-z_$][\w$]*)\s*;?/m.exec(html);
  if (!m) throw new KvideoError(409, '这个文件里没有 GSAP 时间线（window.__timelines），加不了动效。告诉助手要什么效果，让助手加');
  return { index: m.index, varName: m[1]! };
}

function freeTrack(html: string, start: number, end: number) {
  const used = new Map<number, { kv: boolean; spans: [number, number][] }>();
  for (const m of html.matchAll(/<[a-z]+\b[^>]*\bdata-track-index="(\d+)"[^>]*>/gi)) {
    const t = Number(m[1]); const s0 = num(attr(m[0], 'data-start')) ?? 0; const d = num(attr(m[0], 'data-duration')) ?? 0;
    const u = used.get(t) ?? { kv: true, spans: [] };
    u.kv &&= /\sdata-kv-insert[\s=>]/.test(m[0]); u.spans.push([s0, s0 + d]); used.set(t, u);
  }
  for (const [t, u] of [...used].sort((a, b) => a[0] - b[0])) if (u.kv && u.spans.every(([a, b]) => b <= start + 1e-3 || a >= end - 1e-3)) return t;
  for (let t = 1; ; t++) if (!used.has(t)) return t;
}

function newHfId(html: string) {
  for (;;) { const id = 'hf-' + Math.random().toString(36).slice(2, 6).padEnd(4, '0'); if (!html.includes(`"${id}"`)) return id; }
}

async function commit(file: string, before: string, after: string, what: string) {
  if (await readText(file) !== before) throw new KvideoError(409, '文件刚被别处改过（助手或剪辑台里），请再点一次');
  await writeAtomic(file, after);
  lastUndo.set('last', { before, after, what: file + '\n' + what });
}

export async function insertText(p: Project, body: any) {
  const text = String(body?.text ?? '').replace(/\r\n?/g, '\n').trim();
  if (!text) throw new KvideoError(400, '先写要插入的文字');
  if (text.length > 200) throw new KvideoError(400, '文字太长（最多 200 字），长段文字请让助手排版');
  const preset = TEXT_PRESETS[String(body?.preset)] ?? TEXT_PRESETS.title!;
  const file = path.join(p.dir, 'index.html');
  return withLock(file, async () => {
    const html = await readText(file);
    if (html === null) throw new KvideoError(404, '工程里没有 index.html');
    const root = rootInfo(html);
    let t = Math.max(0, num(body?.t) ?? 0);
    let d = Math.min(30, Math.max(0.2, num(body?.duration) ?? 3));
    if (root.duration) { t = Math.min(t, Math.max(0, root.duration - 0.2)); d = Math.min(d, root.duration - t); }
    t = round3(t); d = round3(d);
    const anchor = timelineAnchor(html);
    const close = html.lastIndexOf('</div>', html.lastIndexOf('<script', anchor.index));
    if (close < 0) throw new KvideoError(409, '没找到根合成的结尾，插不进去');
    const hf = newHfId(html);
    let n = 1; while (html.includes(`id="kv-text-${n}"`)) n++;
    const id = `kv-text-${n}`;
    const indent = /\n([ \t]*)<\/div>\s*$/.exec(html.slice(0, close + 6))?.[1] ?? '    ';
    const el = `${indent}  <div data-hf-id="${hf}" id="${id}" class="clip" data-kv-insert="text" data-start="${t}" data-duration="${d}" data-track-index="${freeTrack(html, t, t + d)}" style="position:absolute;z-index:80;white-space:pre-wrap;font-family:${FONT.replace(/"/g, "'")};${preset.style(root.w, root.h)}">${esc(text)}</div>\n`;
    const lineStart = html.lastIndexOf('\n', close) + 1;
    let out = html.slice(0, lineStart) + el + html.slice(lineStart);
    // 顺带加一个动效（在“文本”页没选中元素时直接点动效卡片）：和插入算同一步，撤销一次全撤
    const fx = body?.fx ? FX[String(body.fx)] : null;
    if (body?.fx && !fx) throw new KvideoError(400, '没有这个动效');
    if (fx) {
      const fd = Math.min(fx.dur, d);
      const at = round3(fx.slot === 'out' ? Math.max(t, t + d - fd) : t);
      const a2 = timelineAnchor(out);
      const ind = /^([ \t]*)/.exec(out.slice(a2.index))?.[1] ?? '      ';
      const line = fx.code(JSON.stringify('#' + id), String(at), fd).replace(/^tl\./, a2.varName + '.');
      out = out.slice(0, a2.index) + `${ind}${line}\n` + out.slice(a2.index);
    }
    await commit(file, html, out, `插入文字“${text.slice(0, 12)}”` + (fx ? `（带“${fx.name}”）` : ''));
    return { ok: true, id, hfId: hf, file: 'index.html', start: t, duration: d, fx: fx ? fx.name : null };
  });
}

/** handle 形如 hf:v2:<工程>:<合成文件>:<源文件>:<hf-id>，取源文件和 hf-id。 */
function parseHandle(p: Project, handle: string) {
  const parts = String(handle || '').split(':');
  const hf = parts.at(-1) ?? '', rel = parts.at(-2) ?? '';
  if (!/^hf-[\w-]+$/.test(hf) || !/\.html?$/i.test(rel)) throw new KvideoError(400, '先在画面或图层里选中一个元素');
  const file = path.resolve(p.dir, rel);
  if (!file.startsWith(path.resolve(p.dir) + path.sep)) throw new KvideoError(400, '元素不在这个工程里');
  return { file, rel, hf };
}

/** 找到选中元素：所在文件、子合成在总时间线上的偏移。 */
async function locateEl(p: Project, handle: string) {
  const { file, rel, hf } = parseHandle(p, handle);
  let offset = 0;
  if (rel !== 'index.html') {
    const rootHtml = await readText(path.join(p.dir, 'index.html')) ?? '';
    const host = [...rootHtml.matchAll(/<[a-z]+\b[^>]*\bdata-composition-src="([^"]*)"[^>]*>/gi)].find(m => path.normalize(m[1]!) === path.normalize(rel));
    offset = host ? num(attr(host[0], 'data-start')) ?? 0 : 0;
  }
  return { file, rel, hf, offset };
}

/** 元素开始标签和 id（没有 id 就补一个，GSAP 要靠 id 找它）。 */
function prepare(html: string, hf: string) {
  const m = new RegExp(`<([a-z][\\w-]*)\\b[^>]*\\sdata-hf-id="${hf}"[^>]*>`, 'i').exec(html);
  if (!m) throw new KvideoError(404, '文件里没找到这个元素（可能刚被改过），重新选一次');
  let tag = m[0], work = html;
  if (/\sdata-composition-id="/.test(tag) && !/\sdata-composition-src="/.test(tag)) throw new KvideoError(400, '选中的是整个合成，请选里面的某个元素');
  let id = attr(tag, 'id');
  if (!id) {
    id = 'kv-' + hf;
    const t2 = tag.replace(/^<([a-z][\w-]*)/i, `<$1 id="${id}"`);
    work = work.slice(0, m.index) + t2 + work.slice(m.index + tag.length); tag = t2;
  }
  if (!/^[A-Za-z][\w-]*$/.test(id)) throw new KvideoError(400, `元素 id “${id}” 里有特殊字符，加不了动效`);
  return { work, tag, id };
}

/** 给选中元素加一个预设动效：body = { handle, t, fx }。入场从元素出现时开始，出场在元素消失前做完，强调在播放头。 */
export async function applyFx(p: Project, body: any) {
  const fx = FX[String(body?.fx)];
  if (!fx) throw new KvideoError(400, '没有这个动效');
  const { file, rel, hf, offset } = await locateEl(p, body?.handle);
  const playhead = Math.max(0, num(body?.t) ?? 0);
  return withLock(file, async () => {
    const html = await readText(file);
    if (html === null) throw new KvideoError(404, '没找到元素所在的文件');
    const { work, tag, id } = prepare(html, hf);
    const anchor = timelineAnchor(work);
    const start = num(attr(tag, 'data-start')), clipDur = num(attr(tag, 'data-duration'));
    let at = playhead - offset;
    if (fx.slot === 'in' && start !== null) at = start;
    if (fx.slot === 'out' && start !== null && clipDur !== null) at = start + clipDur - fx.dur;
    at = round3(Math.max(0, at));
    const line = fx.code(JSON.stringify('#' + id), String(at), fx.dur).replace(/^tl\./, anchor.varName + '.');
    const indent = /^([ \t]*)/.exec(work.slice(anchor.index))?.[1] ?? '      ';
    const out = work.slice(0, anchor.index) + `${indent}${line}\n` + work.slice(anchor.index);
    await commit(file, html, out, `${id} 加动效“${fx.name}”`);
    return { ok: true, id, file: rel, at, line };
  });
}

async function undoLast() {
  const u = lastUndo.get('last');
  if (!u) throw new KvideoError(400, '没有可以撤销的插入操作');
  const [file, what] = u.what.split('\n') as [string, string];
  return withLock(file, async () => {
    if (await readText(file) !== u.after) { lastUndo.delete('last'); throw new KvideoError(409, '文件之后又被改过，不能这样撤销了。用剪辑台的版本历史回退'); }
    await writeAtomic(file, u.before);
    lastUndo.delete('last');
    return { ok: true, undone: what };
  });
}

export async function insertHttp(req: IncomingMessage, res: ServerResponse, url: URL, current: () => Project | null) {
  const p = current();
  if (!p) return sendJson(res, 409, { error: '剪辑台还没打开工程' });
  try {
    if (url.pathname === '/kv/api/insert/presets' && req.method === 'GET')
      return sendJson(res, 200, {
        text: Object.entries(TEXT_PRESETS).map(([id, v]) => ({ id, name: v.name })),
        fx: Object.entries(FX).map(([id, v]) => ({ id, name: v.name, slot: v.slot, dur: v.dur })),
        canUndo: lastUndo.has('last'),
      });
    if (req.method !== 'POST') return sendJson(res, 405, { error: '只接受 POST' });
    const body = await readBody(req);
    if (url.pathname === '/kv/api/insert/text') return sendJson(res, 200, await insertText(p, body));
    if (url.pathname === '/kv/api/insert/fx') return sendJson(res, 200, await applyFx(p, body));
    if (url.pathname === '/kv/api/insert/undo') return sendJson(res, 200, await undoLast());
    return sendJson(res, 404, { error: '没有这个接口' });
  } catch (error) {
    if (error instanceof KvideoError) return sendJson(res, error.status, { error: error.message });
    throw error;
  }
}
