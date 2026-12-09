// 剪辑台里改字幕：读写工程里的 subs.js（window.KV_SUBS = [{text, start, end, keywords}]，由 tools/episode_tracks.py 生成），
// 工程在集目录里时同步回集目录的 assets/audio/subs_units.json（和同目录的 .js / .srt）。
//
// 时间偏移：subs.js 的时间 = subs_units 的 t0/t1 + 这一段在片中的起点（--vo-start 或多段原声的 --place）。
// 偏移没有记在任何文件里，所以逐条反推（off = start − t0），改完按各自的 off 换算回去，不把片中时间写乱。
// 两边对不上（条数、时长或文字不一致，比如有人手改过其中一个）时只改工程，不碰集目录，界面上说明原因。
// 写前比对 subs.js 的内容版本，别处（助手、剪辑台里手改）先改过就返回 409，让界面重新载入，不覆盖别人的改动。
//   GET /kv/api/subs   字幕快照    PUT /kv/api/subs   保存 {baseVersion, unitsVersion?, cues, style?}
//   GET /kv/api/subs/energy   配音能量（片中时间每 0.05 秒一格），拆字幕时找停顿用
import path from 'node:path';
import { spawn } from 'node:child_process';
import { existsSync, statSync } from 'node:fs';
import { readdir } from 'node:fs/promises';
import type { IncomingMessage, ServerResponse } from 'node:http';
import { fileURLToPath } from 'node:url';
import { KvideoError, readBody, readText, sendJson, sha256, subtitleMaxChars, withLock, writeAtomic } from './common.ts';

const KV = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
type KvideoLink = { episodeDir: string; name: string };
type Project = { dir: string; id: string; episode: string | null; name: string };
const linkOf = (p: Project): { link: KvideoLink | null; error?: string } => ({ link: p.episode ? { episodeDir: p.episode, name: p.name } : null });

export const MAX_CUES = 3000;
export const MAX_CUE_TEXT = 200;
const STYLE_VAR = 'KV_SUB_STYLE';
const STYLE_RANGE = { top: [0, 4000], size: [12, 300] } as const;
const UNITS_REL = 'assets/audio/subs_units.json';

export type Marks = [number, number][];
export type SubCue = {
  text: string; start: number; end: number; marks?: Marks;
  /** subs.js 里这一条的其他字段（如 top、bare），原样带回去。 */
  extra?: Record<string, unknown>;
  /** 片中时间 − subs_units 时间；只有和集目录对得上时才有。 */
  off?: number;
  /** subs_units 里这一条的其他字段（如 line、clip），原样带回去。 */
  unit?: Record<string, unknown>;
};
export type SubStyle = { top?: number; size?: number };
export type UnitsState = 'synced' | 'diverged' | 'missing' | 'unlinked' | 'error';

const r3 = (v: number) => Math.round(v * 1000) / 1000;
const isObject = (v: unknown): v is Record<string, unknown> => Boolean(v) && typeof v === 'object' && !Array.isArray(v);

// ---------- 重点字：marks ↔ keywords ----------
/** marks：text 的字符下标区间 [起, 止)，按起点排序、不重叠、不越界；和 tools/voice/voiceover.py 的 marks 同一含义。 */
export function normMarks(marks: unknown, len: number): Marks {
  if (!Array.isArray(marks)) return [];
  const list = marks.filter((m): m is [number, number] => Array.isArray(m) && m.length === 2 && Number.isFinite(m[0]) && Number.isFinite(m[1]))
    .map(([a, b]) => [Math.max(0, Math.min(len, Math.round(a))), Math.max(0, Math.min(len, Math.round(b)))] as [number, number])
    .filter(([a, b]) => b > a).sort((x, y) => x[0] - y[0] || x[1] - y[1]);
  const out: Marks = [];
  for (const [a, b] of list) { const last = out[out.length - 1]; if (last && a <= last[1]) last[1] = Math.max(last[1], b); else out.push([a, b]); }
  return out;
}
/** 只有 keywords（subs.js）时：每个词在文字里的每一处都算重点（字幕组件就是这样画的）。 */
export function marksFromKeywords(text: string, keywords: unknown): Marks {
  if (!Array.isArray(keywords)) return [];
  const out: Marks = [];
  for (const k of keywords) {
    if (typeof k !== 'string' || !k) continue;
    for (let at = text.indexOf(k); at >= 0; at = text.indexOf(k, at + k.length)) out.push([at, at + k.length]);
  }
  return normMarks(out, text.length);
}
/** subs_units 的 marks 是 Python 写的，按“字符”（码点）计；浏览器里按 UTF-16 计。只有生僻字、emoji 这类 BMP 以外的字会让两者不同。 */
export function marksCodePointsToUtf16(text: string, marks: Marks): Marks {
  const chars = Array.from(text), at = (i: number) => chars.slice(0, i).join('').length;
  return marks.map(([a, b]) => [at(a), at(b)]);
}
export function marksUtf16ToCodePoints(text: string, marks: Marks): Marks {
  const cp = (i: number) => Array.from(text.slice(0, i)).length;
  return marks.map(([a, b]) => [cp(a), cp(b)]);
}

export function keywordsFromMarks(text: string, marks: Marks | undefined) {
  const out: string[] = [];
  for (const [a, b] of marks ?? []) { const k = text.slice(a, b).trim(); if (k && !out.includes(k)) out.push(k); }
  return out;
}

// ---------- subs.js 解析与回写 ----------
/** 从 start（指向 [ 或 {）找到配对的结束位置（含），跳过字符串和注释。找不到返回 -1。 */
function matchBracket(text: string, start: number) {
  const open = text[start], close = open === '[' ? ']' : '}';
  let depth = 0;
  for (let i = start; i < text.length; i++) {
    const c = text[i];
    if (c === '"' || c === "'" || c === '`') {
      for (i++; i < text.length && text[i] !== c; i++) if (text[i] === '\\') i++;
      continue;
    }
    if (c === '/' && text[i + 1] === '/') { const nl = text.indexOf('\n', i); if (nl < 0) return -1; i = nl; continue; }
    if (c === '/' && text[i + 1] === '*') { const endc = text.indexOf('*/', i + 2); if (endc < 0) return -1; i = endc + 1; continue; }
    if (c === open) depth++;
    else if (c === close && --depth === 0) return i;
  }
  return -1;
}

type Assignment = { name: string; stmtStart: number; valueStart: number; valueEnd: number; stmtEnd: number; value: unknown };
function assignments(text: string, opener: '[' | '{'): Assignment[] {
  const out: Assignment[] = [];
  const re = new RegExp(String.raw`(?:^|[;\s])((?:window|globalThis|self)\.)?([A-Za-z_$][\w$]*)\s*=\s*` + '\\' + opener, 'g');
  for (let m = re.exec(text); m; m = re.exec(text)) {
    const valueStart = m.index + m[0].length - 1, valueEnd = matchBracket(text, valueStart);
    if (valueEnd < 0) continue;
    let value: unknown;
    try { value = JSON.parse(text.slice(valueStart, valueEnd + 1)); } catch { continue; }
    let stmtEnd = valueEnd + 1;
    while (stmtEnd < text.length && /[ \t]/.test(text[stmtEnd]!)) stmtEnd++;
    if (text[stmtEnd] === ';') stmtEnd++;
    const stmtStart = m.index + (m[0].length - m[0].trimStart().length);
    out.push({ name: m[2]!, stmtStart, valueStart, valueEnd: valueEnd + 1, stmtEnd, value });
    re.lastIndex = valueEnd + 1;
  }
  return out;
}

const isCueList = (v: unknown): v is any[] => Array.isArray(v) && v.every(c => isObject(c) && typeof c.text === 'string' && Number.isFinite(c.start) && Number.isFinite(c.end));

export type ParsedSubs = { varName: string; span: [number, number]; multiline: boolean; cues: any[]; style: SubStyle | null; styleSpan: [number, number] | null };
/** 解析 subs.js。认得的写法：(window.)<变量> = [ {text, start, end, ...}, ... ]（标准 JSON）；变量名优先挑带 SUBS 的。 */
export function parseSubsJs(text: string): ParsedSubs | { error: string } {
  const lists = assignments(text, '[').filter(a => a.name !== STYLE_VAR && isCueList(a.value));
  const pick = lists.find(a => /SUBS/i.test(a.name)) ?? lists[0];
  if (!pick) return { error: '字幕文件不是标准格式（要是 window.KV_SUBS = [{"text": …, "start": …, "end": …}] 这样的 JSON），只能看不能改' };
  const styleAt = assignments(text, '{').find(a => a.name === STYLE_VAR);
  const style = styleAt && isObject(styleAt.value) ? cleanStyle(styleAt.value) : null;
  const raw = text.slice(pick.valueStart, pick.valueEnd);
  return { varName: pick.name, span: [pick.valueStart, pick.valueEnd], multiline: /\n/.test(raw), cues: pick.value as any[], style, styleSpan: styleAt ? [styleAt.stmtStart, styleAt.stmtEnd] : null };
}

function cleanStyle(raw: Record<string, unknown>): SubStyle | null {
  const out: SubStyle = {};
  for (const key of ['top', 'size'] as const) {
    const v = Number(raw[key]);
    if (raw[key] !== undefined && raw[key] !== null && Number.isFinite(v)) out[key] = Math.round(Math.max(STYLE_RANGE[key][0], Math.min(STYLE_RANGE[key][1], v)));
  }
  return Object.keys(out).length ? out : null;
}

/** 按 Python json.dumps 的样子输出（tools/ 里的脚本都用它写这些文件）：分隔符 ", " ": "，不转义中文；时间字段总带小数点。 */
const FLOAT_KEYS = new Set(['start', 'end', 't0', 't1']);
export function pyJson(value: unknown, indent: number | null = null, level = 0, key = ''): string {
  const pad = (n: number) => indent === null ? '' : '\n' + ' '.repeat(indent * n);
  if (typeof value === 'number') return FLOAT_KEYS.has(key) && Number.isInteger(value) ? value.toFixed(1) : JSON.stringify(value);
  if (Array.isArray(value)) {
    if (!value.length) return '[]';
    return '[' + value.map(v => pad(level + 1) + pyJson(v, indent, level + 1)).join(indent === null ? ', ' : ',') + pad(level) + ']';
  }
  if (isObject(value)) {
    const entries = Object.entries(value).filter(([, v]) => v !== undefined);
    if (!entries.length) return '{}';
    return '{' + entries.map(([k, v]) => pad(level + 1) + JSON.stringify(k) + ': ' + pyJson(v, indent, level + 1, k)).join(indent === null ? ', ' : ',') + pad(level) + '}';
  }
  return JSON.stringify(value ?? null);
}

/** 写回 subs.js 用的一条：text, start, end, keywords（有才写），再跟原来的其他字段。 */
function cueForFile(c: SubCue) {
  const keywords = keywordsFromMarks(c.text, c.marks);
  return { text: c.text, start: r3(c.start), end: r3(c.end), ...(keywords.length ? { keywords } : {}), ...(c.extra ?? {}) };
}
function serializeCues(cues: SubCue[], multiline: boolean) {
  const items = cues.map(c => pyJson(cueForFile(c)));
  if (!multiline) return '[' + items.join(', ') + ']';
  return items.length ? '[\n  ' + items.join(',\n  ') + '\n]' : '[]';
}

/** 新的 subs.js 内容：只替换字幕数组（和样式那一句），文件里别的东西原样保留。style：undefined 不动，null 删掉，对象写入。 */
export function rebuildSubsJs(text: string, parsed: ParsedSubs, cues: SubCue[], style: SubStyle | null | undefined) {
  type Edit = { from: number; to: number; insert: string };
  const edits: Edit[] = [{ from: parsed.span[0], to: parsed.span[1], insert: serializeCues(cues, parsed.multiline) }];
  if (style !== undefined) {
    const clean = style ? cleanStyle(style as Record<string, unknown>) : null;
    const statement = clean ? `window.${STYLE_VAR} = ${pyJson(clean)};` : '';
    if (parsed.styleSpan) {
      let [from, to] = parsed.styleSpan;
      if (!statement && text[to] === '\n') to++;
      edits.push({ from, to, insert: statement });
    } else if (statement) {
      const at = text.length;
      edits.push({ from: at, to: at, insert: (text.endsWith('\n') || !text ? '' : '\n') + statement + '\n' });
    }
  }
  let out = text;
  for (const e of edits.sort((a, b) => b.from - a.from)) out = out.slice(0, e.from) + e.insert + out.slice(e.to);
  return out;
}

// ---------- 工程里找字幕文件 ----------
function cleanRel(src: string) {
  const rel = src.replace(/[?#].*$/, '').replace(/^\.\//, '');
  if (!rel || rel.startsWith('/') || /^[a-z]+:/i.test(rel) || rel.split('/').includes('..') || /[\u0000-\u001f\\]/.test(rel) || !rel.endsWith('.js')) return null;
  return rel;
}
/** 工程入口里 <script src> 引用的字幕文件（文件名含 subs）；没有就试 subs.js、assets/subs.js。 */
export async function findSubsFile(projectDir: string): Promise<string | null> {
  const index = await readText(path.join(projectDir, 'index.html')).catch(() => null) ?? '';
  const candidates: string[] = [];
  for (const m of index.matchAll(/<script\b[^>]*\bsrc\s*=\s*["']([^"']+)["']/gi)) {
    const rel = cleanRel(m[1]!);
    if (rel && /subs[^/]*\.js$/i.test(path.posix.basename(rel))) candidates.push(rel);
  }
  candidates.push('subs.js', 'assets/subs.js');
  for (const rel of candidates) {
    const text = await readText(path.join(projectDir, rel)).catch(() => null);
    if (text !== null && !('error' in parseSubsJs(text))) return rel;
  }
  for (const rel of candidates) if (await readText(path.join(projectDir, rel)).catch(() => null) !== null) return rel;
  return null;
}

/** 工程里有没有别的文件读 window.KV_SUB_STYLE（字幕组件支持的话才显示位置/字号微调）。 */
async function styleSupported(projectDir: string, subsRel: string) {
  let seen = 0;
  const walk = async (rel: string): Promise<boolean> => {
    const entries = await readdir(path.join(projectDir, rel), { withFileTypes: true }).catch(() => []);
    for (const entry of entries) {
      if (entry.name.startsWith('.') || entry.name === 'node_modules' || entry.name === 'renders' || entry.name === 'tmp') continue;
      const child = rel ? rel + '/' + entry.name : entry.name;
      if (entry.isDirectory()) { if (child.split('/').length <= 3 && await walk(child)) return true; continue; }
      if (!/\.(html|js)$/.test(entry.name) || child === subsRel || ++seen > 300) continue;
      const text = await readText(path.join(projectDir, child)).catch(() => null);
      if (text && text.length < 2_000_000 && text.includes(STYLE_VAR)) return true;
    }
    return false;
  };
  return walk('');
}

async function frameSize(projectDir: string) {
  const index = await readText(path.join(projectDir, 'index.html')).catch(() => null) ?? '';
  const num = (attr: string) => Number(new RegExp(`data-${attr}\\s*=\\s*["']?(\\d{2,5})`).exec(index)?.[1]) || null;
  return { width: num('width') ?? 1080, height: num('height') ?? 1920 };
}

// ---------- 集目录 subs_units ----------
function unitFiles(episodeDir: string) {
  const dir = path.join(episodeDir, 'assets', 'audio');
  return { json: path.join(dir, 'subs_units.json'), js: path.join(dir, 'subs_units.js'), srt: path.join(dir, 'subs_units.srt') };
}

type UnitsInfo = { state: UnitsState; version: string | null; message: string; units: any[] | null };
async function readUnits(link: KvideoLink | null, linkError: string | undefined, cues: any[]): Promise<UnitsInfo> {
  if (linkError) return { state: 'error', version: null, message: linkError, units: null };
  if (!link) return { state: 'unlinked', version: null, message: '这个工程不在集目录里，改动只保存在当前工程里', units: null };
  const text = await readText(unitFiles(link.episodeDir).json).catch(() => null);
  if (text === null) return { state: 'missing', version: null, message: `集目录里没有 ${UNITS_REL}，改动只保存在当前工程里`, units: null };
  let units: unknown;
  try { units = JSON.parse(text); } catch { units = null; }
  if (!Array.isArray(units) || !units.every(u => isObject(u) && typeof u.text === 'string' && Number.isFinite(u.t0) && Number.isFinite(u.t1)))
    return { state: 'diverged', version: sha256(text), message: `集目录的 ${UNITS_REL} 读不出来，只改工程，不动它`, units: null };
  const why = mismatch(cues, units);
  if (why) return { state: 'diverged', version: sha256(text), message: `集目录的 ${UNITS_REL} 和工程字幕对不上（${why}），这次只改工程，不动集目录`, units: null };
  return { state: 'synced', version: sha256(text), message: `改动会同步到集目录的 ${UNITS_REL}`, units };
}

/** 工程字幕和 subs_units 是不是逐条对应：条数一样、文字一样、每条时长一样（偏移各条可以不同，多段原声就是这样）。 */
function mismatch(cues: any[], units: any[]) {
  if (cues.length !== units.length) return `条数 ${cues.length} 对 ${units.length}`;
  for (let i = 0; i < cues.length; i++) {
    const c = cues[i], u = units[i];
    if (c.text !== u.text) return `第 ${i + 1} 条文字不同`;
    if (Math.abs((c.end - c.start) - (u.t1 - u.t0)) > 0.0025) return `第 ${i + 1} 条时长不同`;
  }
  return null;
}

function writeUnitsText(units: any[]) {
  return {
    json: pyJson(units, 1),
    js: 'window.SUBS = ' + pyJson(units) + ';\n',
    srt: units.map((u, i) => `${i + 1}\n${srtTime(u.t0)} --> ${srtTime(u.t1)}\n${u.text}\n`).join('\n'),
  };
}
function srtTime(t: number) {
  const ms = Math.round(t * 1000), two = (n: number) => String(n).padStart(2, '0');
  return `${two(Math.floor(ms / 3_600_000))}:${two(Math.floor(ms / 60_000) % 60)}:${two(Math.floor(ms / 1000) % 60)},${String(ms % 1000).padStart(3, '0')}`;
}

// ---------- 快照 ----------
async function locate(p: Project) {
  const projectDir = p.dir;
  const file = await findSubsFile(projectDir);
  const text = file ? await readText(path.join(projectDir, file)) : null;
  return { projectDir, file, text };
}

export async function subsSnapshot(p: Project) {
  const projectId = p.id;
  const { projectDir, file, text } = await locate(p);
  const { link, error: linkError } = linkOf(p);
  const { max, source } = await subtitleMaxChars(KV, link?.episodeDir ?? null);
  const base = {
    projectId, linked: link ? { name: link.name, episodeDir: link.episodeDir } : null, linkError: linkError ?? null,
    file, maxChars: max, maxSource: source, frame: await frameSize(projectDir),
  };
  if (!file || text === null) {
    return { ...base, version: null, varName: null, readOnly: '这个工程里没有字幕文件（subs.js）。配音阶段用 tools/episode_tracks.py 生成后再来改', cues: [], units: { state: 'unlinked' as UnitsState, version: null, message: '' }, style: { supported: false, value: null } };
  }
  const parsed = parseSubsJs(text);
  if ('error' in parsed) return { ...base, version: sha256(text), varName: null, readOnly: parsed.error, cues: [], units: { state: 'unlinked' as UnitsState, version: null, message: '' }, style: { supported: false, value: null } };
  const units = await readUnits(link, linkError, parsed.cues);
  const cues: SubCue[] = parsed.cues.map((c, i) => {
    const { text: t, start, end, keywords, ...extra } = c;
    const u = units.units?.[i];
    const unitMarks = u ? normMarks(marksCodePointsToUtf16(t, normMarks(u.marks, Array.from(t).length)), t.length) : [];
    const marks = unitMarks.length ? unitMarks : marksFromKeywords(t, keywords);
    const out: SubCue = { text: t, start, end, ...(marks.length ? { marks } : {}), ...(Object.keys(extra).length ? { extra } : {}) };
    if (u) {
      const { t0, t1: _t1, text: _text, marks: _marks, keywords: _kw, ...rest } = u;
      out.off = r3(start - t0);
      out.unit = rest;
    }
    return out;
  });
  return {
    ...base, version: sha256(text), varName: parsed.varName, readOnly: null, cues,
    units: { state: units.state, version: units.version, message: units.message },
    style: { supported: await styleSupported(projectDir, file), value: parsed.style },
  };
}

// ---------- 保存 ----------
function cleanCues(raw: unknown): SubCue[] {
  if (!Array.isArray(raw)) throw new KvideoError(400, '字幕要是一个列表');
  if (raw.length > MAX_CUES) throw new KvideoError(400, `字幕太多了（最多 ${MAX_CUES} 条）`);
  return raw.map((c, i) => {
    if (!isObject(c)) throw new KvideoError(400, `第 ${i + 1} 条字幕格式不对`);
    const text = typeof c.text === 'string' ? c.text.replace(/[\r\n]+/g, ' ') : '';
    if (text.length > MAX_CUE_TEXT) throw new KvideoError(400, `第 ${i + 1} 条字幕太长了（最多 ${MAX_CUE_TEXT} 字）`);
    const start = Number(c.start), end = Number(c.end);
    if (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end > 86_400 || end < start) throw new KvideoError(400, `第 ${i + 1} 条字幕的时间不对`);
    const marks = normMarks(c.marks, text.length);
    const out: SubCue = { text, start: r3(start), end: r3(end), ...(marks.length ? { marks } : {}) };
    if (isObject(c.extra)) {
      const { text: _a, start: _b, end: _c, keywords: _d, ...extra } = c.extra;
      if (Object.keys(extra).length) out.extra = extra;
    }
    if (Number.isFinite(c.off)) out.off = Number(c.off);
    if (isObject(c.unit)) {
      const { t0: _a, t1: _b, text: _c, marks: _d, keywords: _e, ...unit } = c.unit;
      out.unit = unit;
    }
    return out;
  });
}

export function unitsFromCues(cues: SubCue[]) {
  return cues.map(c => {
    const keywords = keywordsFromMarks(c.text, c.marks);
    const t0 = Math.max(0, r3(c.start - (c.off ?? 0))), t1 = Math.max(t0, r3(c.end - (c.off ?? 0)));
    // 键的顺序和 voiceover.py 写的一样：t0, t1, text, 其他（line、clip…）, marks, keywords
    return { t0, t1, text: c.text, ...(c.unit ?? {}), ...(c.marks?.length ? { marks: marksUtf16ToCodePoints(c.text, c.marks) } : {}), ...(keywords.length ? { keywords } : {}) };
  });
}

type SaveBody = { baseVersion?: unknown; unitsVersion?: unknown; cues?: unknown; style?: unknown };
export async function saveSubs(p: Project, body: SaveBody) {
  const projectId = p.dir;
  if (typeof body?.baseVersion !== 'string') throw new KvideoError(400, '缺少字幕文件的版本号，请重新载入');
  const cues = cleanCues(body.cues);
  const style = body.style === undefined ? undefined : body.style === null ? null : isObject(body.style) ? cleanStyle(body.style) : undefined;
  return withLock('kvideo-subs:' + projectId, async () => {
    const { projectDir, file, text } = await locate(p);
    if (!file || text === null) throw new KvideoError(404, '工程里没有字幕文件');
    if (sha256(text) !== body.baseVersion) throw new KvideoError(409, '字幕文件刚被别处改过（助手或剪辑台里），已重新载入，请再改一次');
    const parsed = parseSubsJs(text);
    if ('error' in parsed) throw new KvideoError(409, parsed.error);
    const content = rebuildSubsJs(text, parsed, cues, style);

    // 集目录：保存前确认它还是载入时那一份（kv.py 或助手可能刚重切过字幕）
    const { link, error: linkError } = linkOf(p);
    const units = await readUnits(link, linkError, parsed.cues);
    let unitsResult: { state: UnitsState; written: boolean; message: string } = { state: units.state, written: false, message: units.message };
    const syncUnits = units.state === 'synced' && link && cues.every(c => Number.isFinite(c.off));
    if (units.state === 'synced' && typeof body.unitsVersion === 'string' && body.unitsVersion !== units.version)
      throw new KvideoError(409, `集目录的 ${UNITS_REL} 刚被改过，已重新载入，请再改一次`);
    if (units.state === 'synced' && !syncUnits) unitsResult = { state: 'diverged', written: false, message: '有字幕不知道对应集目录的哪一段，这次只改了工程' };

    await writeProjectFile(path.join(projectDir, file), text, content);

    if (syncUnits && link) {
      const files = unitFiles(link.episodeDir), next = writeUnitsText(unitsFromCues(cues));
      try {
        await withLock(files.json, async () => {
          const now = await readText(files.json);
          if (now === null || sha256(now) !== units.version) throw new Error(`${UNITS_REL} 在保存时被别处改了`);
          await writeAtomic(files.json, next.json);
          if (await readText(files.js) !== null) await writeAtomic(files.js, next.js);
          if (await readText(files.srt) !== null && cues.every(c => (c.unit as any)?.clip === undefined)) await writeAtomic(files.srt, next.srt);
        });
        unitsResult = { state: 'synced', written: true, message: `已同步到集目录的 ${UNITS_REL}` };
      } catch (error) {
        unitsResult = { state: 'diverged', written: false, message: `工程已改好，但集目录没同步上（${(error as Error).message}）` };
      }
    }
    return { version: sha256(content), file, units: unitsResult, snapshot: await subsSnapshot(p) };
  });
}

/** 写工程里的字幕文件：写前再核对一次内容没被别处改过。引擎会自己发现文件变了、记进版本历史并刷新预览。 */
async function writeProjectFile(absolute: string, before: string, content: string) {
  if (await readText(absolute) !== before) throw new KvideoError(409, '字幕文件刚被别处改过（助手或剪辑台里），已重新载入，请再改一次');
  await writeAtomic(absolute, content);
}

export async function subsHttp(req: IncomingMessage, res: ServerResponse, url: URL, current: () => Project | null) {
  const p = current();
  if (!p) return sendJson(res, 409, { error: '剪辑台还没打开工程' });
  if (url.pathname === '/kv/api/subs/energy') {
    try { return sendJson(res, 200, await voiceEnergy(p.dir)); }
    catch (error) { return sendJson(res, 200, { rate: ENERGY_RATE, data: null, error: error instanceof Error ? error.message : String(error) }); }
  }
  if (!/^\/kv\/api\/subs\/?$/.test(url.pathname)) return sendJson(res, 404, { error: '没有这个字幕接口' });
  try {
    if (req.method === 'GET') return sendJson(res, 200, await subsSnapshot(p));
    if (req.method === 'PUT') return sendJson(res, 200, await saveSubs(p, await readBody(req, 4 * 1024 * 1024)));
    return sendJson(res, 405, { error: '不支持这个请求方式' });
  } catch (error) {
    if (res.headersSent) { res.destroy(); return true; }
    if (error instanceof KvideoError) return sendJson(res, error.status, { error: error.message, conflict: error.status === 409 });
    return sendJson(res, 400, { error: error instanceof Error ? error.message : '操作失败' });
  }
}

// ---------- 配音能量（拆字幕找停顿） ----------
// 工程 index.html 里 id 以 vo 开头的 <audio>（阶段 5 的约定：配音 vo…、配乐 bgm…）按各自的 data-start / data-media-start
// 铺到片中时间上，每 0.05 秒取一次音量（RMS）。多段配音重叠时取大的。解出的音量按文件缓存。
export const ENERGY_RATE = 20;
const envCache = new Map<string, number[]>();

function attrsOf(tag: string) {
  const out: Record<string, string> = {};
  for (const m of tag.matchAll(/([\w-]+)\s*=\s*("([^"]*)"|'([^']*)')/g)) out[m[1]!.toLowerCase()] = m[3] ?? m[4] ?? '';
  return out;
}

function decodeEnvelope(file: string): Promise<number[]> {
  const info = statSync(file);
  const key = `${file}|${info.size}|${info.mtimeMs}`;
  const hit = envCache.get(key);
  if (hit) return Promise.resolve(hit);
  const SR = 8000, per = SR / ENERGY_RATE;
  return new Promise((resolve, reject) => {
    const ff = process.env.HYPERFRAMES_FFMPEG_PATH || 'ffmpeg';
    const child = spawn(ff, ['-v', 'error', '-i', file, '-ac', '1', '-ar', String(SR), '-f', 's16le', '-'], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
    const env: number[] = [];
    let sum = 0, n = 0, carry: Buffer | null = null, err = '';
    child.stdout.on('data', (d: Buffer) => {
      const buf = carry ? Buffer.concat([carry, d]) : d;
      const even = buf.length - (buf.length % 2);
      for (let i = 0; i < even; i += 2) {
        const v = buf.readInt16LE(i) / 32768; sum += v * v; n++;
        if (n === per) { env.push(Math.sqrt(sum / n)); sum = 0; n = 0; }
      }
      carry = even < buf.length ? buf.subarray(even) : null;
    });
    child.stderr.on('data', (d: Buffer) => { err += d; });
    child.on('error', (e) => reject(new Error('读不了配音（需要 ffmpeg）：' + e.message)));
    child.on('close', (code) => {
      if (code !== 0) return reject(new Error('读不了配音：' + err.trim().split('\n').pop()));
      if (n) env.push(Math.sqrt(sum / n));
      if (envCache.size > 20) envCache.clear();
      envCache.set(key, env); resolve(env);
    });
  });
}

export async function voiceEnergy(projectDir: string) {
  const html = await readText(path.join(projectDir, 'index.html')) ?? '';
  const clips = [...html.matchAll(/<audio\b[^>]*>/gi)].map(m => attrsOf(m[0]))
    .filter(a => /^vo/i.test(a.id ?? '') && a.src && !('data-hidden' in a));
  if (!clips.length) return { rate: ENERGY_RATE, data: null, error: '工程里没有 id 以 vo 开头的配音轨' };
  const data: number[] = [];
  for (const a of clips) {
    let rel = a.src!; try { rel = decodeURI(rel); } catch { /* 原样用 */ }
    const file = path.resolve(projectDir, rel);
    if (!file.startsWith(projectDir + path.sep) || !existsSync(file)) continue;
    const env = await decodeEnvelope(file);
    const start = Number(a['data-start']) || 0, from = Number(a['data-media-start']) || 0;
    const dur = Number(a['data-duration']) || env.length / ENERGY_RATE - from;
    const k0 = Math.max(0, Math.floor(start * ENERGY_RATE)), k1 = Math.floor((start + dur) * ENERGY_RATE);
    for (let k = k0; k < k1; k++) {
      const v = env[Math.floor((from - start) * ENERGY_RATE + k + 1e-6)];
      if (v === undefined) continue;
      while (data.length <= k) data.push(0);
      data[k] = Math.max(data[k]!, v);
    }
  }
  return { rate: ENERGY_RATE, data: data.map(v => Math.round(v * 1000) / 1000) };
}
