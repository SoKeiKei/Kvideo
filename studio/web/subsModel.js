const WARN_KINDS = ["long", "empty", "overlap", "punct"];
const WARN_LABEL = { long: "\u8D85\u957F", empty: "\u7A7A\u884C", overlap: "\u91CD\u53E0", punct: "\u542B\u6807\u70B9" };
const SPLIT_MIN = 0.3;
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const r3 = (v) => Math.round(v * 1e3) / 1e3;
let seq = 0;
const newRowId = () => `r${(++seq).toString(36)}`;
const toRows = (cues) => cues.map((c) => ({ ...c, id: newRowId() }));
const toCues = (rows) => rows.map(({ id: _id, ...cue }) => cue);
const fmtSubTime = (seconds) => {
  const s = Math.max(0, seconds || 0);
  const m = Math.floor(s / 60);
  return `${m}:${String(Math.floor(s % 60)).padStart(2, "0")}.${Math.floor(s * 10 % 10)}`;
};
const textLen = (text) => Array.from(String(text || "").replace(/\s+/g, "")).length;
const countChars = (text) => Array.from(String(text || "").replace(/[\s\p{P}\p{S}]/gu, "")).length;
function normMarks(marks, len) {
  const list = (marks || []).map(([a, b]) => [clamp(a, 0, len), clamp(b, 0, len)]).filter(([a, b]) => b > a).sort((x, y) => x[0] - y[0] || x[1] - y[1]);
  const out = [];
  for (const [a, b] of list) {
    const last = out[out.length - 1];
    if (last && a <= last[1]) last[1] = Math.max(last[1], b);
    else out.push([a, b]);
  }
  return out;
}
function toggleMarks(marks, a, b, len) {
  a = clamp(a, 0, len);
  b = clamp(b, 0, len);
  const cur = normMarks(marks, len);
  if (!(a < b)) return cur;
  if (cur.some(([x, y]) => x <= a && b <= y)) {
    const out = [];
    for (const [x, y] of cur) {
      if (y <= a || x >= b) out.push([x, y]);
      else {
        if (x < a) out.push([x, a]);
        if (y > b) out.push([b, y]);
      }
    }
    return normMarks(out, len);
  }
  return normMarks([...cur, [a, b]], len);
}
function shiftMarksRange(marks, p, oldEnd, newLen, newTextLen) {
  const delta = newLen - (oldEnd - p);
  const out = [];
  for (const [a, b] of marks || []) {
    if (a < p && b > oldEnd) out.push([a, b + delta]);
    else {
      if (a < p) out.push([a, Math.min(b, p)]);
      if (b > oldEnd) out.push([Math.max(a, oldEnd) + delta, b + delta]);
    }
  }
  return normMarks(out, newTextLen);
}
function shiftMarks(oldText, newText, marks) {
  if (!marks?.length) return [];
  let p = 0;
  const lo = oldText.length, ln = newText.length;
  while (p < lo && p < ln && oldText[p] === newText[p]) p++;
  let q = 0;
  while (q < lo - p && q < ln - p && oldText[lo - 1 - q] === newText[ln - 1 - q]) q++;
  return shiftMarksRange(marks, p, lo - q, ln - q - p, ln);
}
function splitMarks(marks, cut) {
  const left = [], right = [];
  for (const [a, b] of marks || []) {
    if (a < cut) left.push([a, Math.min(b, cut)]);
    if (b > cut) right.push([Math.max(a, cut) - cut, b - cut]);
  }
  return [left, right];
}
const withMarks = (row, marks) => {
  const m = normMarks(marks, row.text.length);
  const next = { ...row };
  if (m.length) next.marks = m;
  else delete next.marks;
  return next;
};
function markedParts(text, marks) {
  const parts = [];
  let at = 0;
  for (const [a, b] of normMarks(marks, text.length)) {
    if (a > at) parts.push({ text: text.slice(at, a), mark: false });
    parts.push({ text: text.slice(a, b), mark: true });
    at = b;
  }
  if (at < text.length) parts.push({ text: text.slice(at), mark: false });
  return parts;
}
const replaceRow = (rows, id, fn) => rows.map((row) => row.id === id ? fn(row) : row);
function setRowText(rows, id, text) {
  const clean = text.replace(/[\r\n]+/g, " ");
  return replaceRow(rows, id, (row) => row.text === clean ? row : withMarks({ ...row, text: clean }, shiftMarks(row.text, clean, row.marks)));
}
function toggleRowMark(rows, id, a, b, text) {
  let next = typeof text === "string" ? setRowText(rows, id, text) : [...rows];
  next = replaceRow(next, id, (row) => withMarks(row, toggleMarks(row.marks, a, b, row.text.length)));
  return next;
}
// 拆分时间点：先按字数比例估算（标点、空白不算）；有配音能量（energy：片中时间每 1/rate 秒一格）时，
// 在估算点前后 SPLIT_WIN 秒里找最安静的位置（相邻三格平均最低；一样低取离估算点近的）；两边各至少 SPLIT_MIN 秒。
const SPLIT_WIN = 0.35;
function energyAt(energy, t) {
  if (!energy || !energy.data || !energy.data.length) return null;
  const k = Math.floor(t * energy.rate);
  if (k < 0 || k >= energy.data.length) return null;
  const v = [k - 1, k, k + 1].filter((i) => i >= 0 && i < energy.data.length).map((i) => energy.data[i] || 0);
  return v.reduce((a, b) => a + b, 0) / v.length;
}
function splitTimeInfo(row, charIndex, energy) {
  const full = row.text, a = row.start, b = row.end;
  const left = countChars(full.slice(0, charIndex)), total = countChars(full);
  const frac = total ? left / total : charIndex / Math.max(1, full.length);
  if (b - a < SPLIT_MIN * 2) return { t: r3((a + b) / 2), quiet: false };
  const lo = a + SPLIT_MIN, hi = b - SPLIT_MIN, est = a + (b - a) * frac;
  let best = null;
  for (let t = Math.max(lo, est - SPLIT_WIN); t <= Math.min(hi, est + SPLIT_WIN) + 1e-9; t += 0.05) {
    const e = energyAt(energy, t);
    if (e === null) continue;
    if (!best || e < best.e - 1e-9 || (Math.abs(e - best.e) <= 1e-9 && Math.abs(t - est) < Math.abs(best.t - est))) best = { t, e };
  }
  return { t: r3(clamp(best ? best.t : est, lo, hi)), quiet: Boolean(best) };
}
function splitTime(row, charIndex, energy) { return splitTimeInfo(row, charIndex, energy).t; }
function splitRow(rows, id, charIndex, text, energy) {
  const i = rows.findIndex((r) => r.id === id);
  if (i < 0) return { error: "missing" };
  const source = typeof text === "string" ? setRowText(rows, id, text)[i] : rows[i];
  const full = source.text, ci = clamp(Math.round(charIndex), 0, full.length);
  const lraw = full.slice(0, ci), rraw = full.slice(ci), left = lraw.trim(), right = rraw.trim();
  if (!left || !right) return { error: "edge" };
  const { t, quiet } = splitTimeInfo(source, ci, energy);
  const [lm, rm] = splitMarks(source.marks, ci);
  const lLead = lraw.length - lraw.trimStart().length, rLead = rraw.length - rraw.trimStart().length;
  const shift = (m, n) => m.map(([x, y]) => [x - n, y - n]);
  const first = withMarks({ ...source, text: left, end: t }, shift(lm, lLead));
  const second = withMarks({ ...source, id: newRowId(), text: right, start: t }, shift(rm, rLead));
  const next = [...rows];
  next.splice(i, 1, first, second);
  return { rows: next, newId: second.id, t, quiet };
}
const isWordChar = (ch) => Boolean(ch && /[A-Za-z0-9]/.test(ch));
function mergeWithNext(rows, id) {
  const i = rows.findIndex((r) => r.id === id);
  if (i < 0) return { error: "missing" };
  const a = rows[i], b = rows[i + 1];
  if (!b) return { error: "last" };
  const sameSegment = a.off === void 0 && b.off === void 0 || a.off !== void 0 && b.off !== void 0 && Math.abs(a.off - b.off) < 2e-3 && (a.unit?.clip ?? null) === (b.unit?.clip ?? null);
  if (!sameSegment) return { error: "segment" };
  const glue = isWordChar(a.text.at(-1)) && isWordChar(b.text[0]) ? " " : "";
  const shift = a.text.length + glue.length;
  const merged = withMarks(
    { ...a, text: a.text + glue + b.text, start: Math.min(a.start, b.start), end: Math.max(a.end, b.end) },
    [...a.marks || [], ...(b.marks || []).map(([x, y]) => [x + shift, y + shift])]
  );
  const next = [...rows];
  next.splice(i, 2, merged);
  return { rows: next, id: merged.id };
}
function replaceInRows(rows, ids, find, repl) {
  if (!find) return { rows: [...rows], count: 0 };
  const want = new Set(ids);
  let count = 0;
  const next = rows.map((row) => {
    if (!want.has(row.id) || !row.text.includes(find)) return row;
    count++;
    const hits = [];
    for (let at = row.text.indexOf(find); at >= 0; at = row.text.indexOf(find, at + find.length)) hits.push(at);
    let marks = row.marks;
    for (const at of hits.reverse()) marks = shiftMarksRange(marks, at, at + find.length, repl.length, Number.POSITIVE_INFINITY);
    return withMarks({ ...row, text: row.text.split(find).join(repl) }, marks || []);
  });
  return { rows: next, count };
}
const END_PUNCT = /[。！？!?，,；;：:、.…~～]["”’」』）)》]*\s*$/;
function subtitleWarnings(rows, max) {
  const out = /* @__PURE__ */ new Map();
  rows.forEach((row, i) => {
    const w = [];
    const text = row.text.trim();
    if (!text) w.push("empty");
    if (textLen(text) > max) w.push("long");
    const prev = rows[i - 1];
    if (prev && row.start < prev.end - 1e-3) w.push("overlap");
    if (text && END_PUNCT.test(text)) w.push("punct");
    out.set(row.id, w);
  });
  return out;
}
const cueShowTime = (cue) => r3(cue.start + Math.min(0.45, Math.max(1e-3, (cue.end - cue.start) * 0.6)));
function rowIndexAt(rows, t) {
  let lo = 0, hi = rows.length - 1, found = -1;
  while (lo <= hi) {
    const mid = lo + hi >> 1;
    if (rows[mid].start <= t + 1e-6) {
      found = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return found >= 0 && t < rows[found].end - 1e-6 ? found : -1;
}
const SUB_TOP_RANGE = [0, 4e3];
const SUB_SIZE_RANGE = [12, 300];
const safeBottom = (height) => Math.round(height * 1510 / 1920);
const overSafe = (style, height) => style.top !== void 0 && style.top + (style.size ?? 64) * 1.3 > safeBottom(height);
export {
  SPLIT_MIN,
  SUB_SIZE_RANGE,
  SUB_TOP_RANGE,
  WARN_KINDS,
  WARN_LABEL,
  cueShowTime,
  fmtSubTime,
  markedParts,
  mergeWithNext,
  newRowId,
  normMarks,
  overSafe,
  r3,
  replaceInRows,
  rowIndexAt,
  safeBottom,
  setRowText,
  shiftMarks,
  shiftMarksRange,
  splitMarks,
  splitRow,
  splitTime,
  splitTimeInfo,
  energyAt,
  subtitleWarnings,
  textLen,
  toCues,
  toRows,
  toggleMarks,
  toggleRowMark
};
