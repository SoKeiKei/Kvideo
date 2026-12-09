// Kvideo 面板：剪辑台右侧可收起的一栏，“审片”和“字幕”两页。由 boot.js 载入（ES 模块）。
// 审片：按 C 在播放头记意见（自动截图），提交本轮修改 / 通过，确认 / 打回助手的回应；意见存集目录 review/意见.json。
// 字幕：列出工程 subs.js 的字幕并跟随播放头，行内改字、回车拆分（对准配音停顿）、行首退格合并、⌘B / 按钮标重点（字里直接标红）、查找替换、⌘Z 撤销、体检。
import * as M from '/kv/subsModel.js';

const KV = window.KV;
const $ = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) e.setAttribute(k, v === true ? '' : v);
  }
  for (const k of kids.flat()) if (k != null && k !== false) e.append(k.nodeType ? k : String(k));
  return e;
};
const api = async (path, opts = {}) => {
  const r = await fetch('/kv/api/' + path, { headers: { 'Content-Type': 'application/json' }, ...opts, body: opts.body ? JSON.stringify(opts.body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(j.error || '操作失败'); e.status = r.status; throw e; }
  return j;
};
const fmt = (s) => { s = Math.max(0, s); const m = Math.floor(s / 60); return `${m}:${(s - m * 60).toFixed(1).padStart(4, '0')}`; };
const store = { get(k, d) { try { const v = localStorage.getItem('kv.' + k); return v === null ? d : JSON.parse(v); } catch { return d; } }, set(k, v) { try { localStorage.setItem('kv.' + k, JSON.stringify(v)); } catch { /* */ } } };
const typing = (el) => el && (el.closest('input,textarea,select,[contenteditable=""],[contenteditable="true"],.cm-editor,.monaco-editor'));

// ---------- 外壳 ----------
const panel = $('div', { id: 'kv-panel', class: store.get('open', true) ? '' : 'closed' });
const tabs = { review: $('button', { class: 'kv-tab', onclick: () => show('review') }, '审片', $('span', { class: 'kv-badge' })), subs: $('button', { class: 'kv-tab', onclick: () => show('subs') }, '字幕') };
const body = { review: $('div', { class: 'kv-page' }), subs: $('div', { class: 'kv-page' }) };
const toggle = $('button', { id: 'kv-toggle', title: '收起 / 展开 Kvideo 面板', onclick: () => { panel.classList.toggle('closed'); store.set('open', !panel.classList.contains('closed')); } }, '审片 · 字幕');
const widen = $('button', { class: 'kv-mini', title: '加宽 / 变窄', onclick: () => { panel.classList.toggle('wide'); store.set('wide', panel.classList.contains('wide')); } }, '↔');
if (store.get('wide', false)) panel.classList.add('wide');
panel.append($('div', { class: 'kv-head' }, tabs.review, tabs.subs, $('span', { class: 'kv-grow' }), widen, $('button', { class: 'kv-mini', title: '收起', onclick: () => toggle.click() }, '×')), body.review, body.subs);
document.body.append(panel, toggle);
const sync = () => { const h = document.documentElement.classList; h.toggle('kv-open', !panel.classList.contains('closed')); h.toggle('kv-wide', panel.classList.contains('wide')); window.dispatchEvent(new Event('resize')); };
new MutationObserver(sync).observe(panel, { attributes: true, attributeFilter: ['class'] });
sync();
function show(name) {
  for (const k of Object.keys(tabs)) { tabs[k].classList.toggle('on', k === name); body[k].style.display = k === name ? '' : 'none'; }
  store.set('tab', name);
  if (name === 'subs') Subs.load();
  else Review.load();
}

function toast(msg, bad) {
  const t = $('div', { class: 'kv-toast' + (bad ? ' bad' : '') }, msg);
  document.body.append(t);
  setTimeout(() => t.remove(), 3500);
}

// ---------- 审片 ----------
const Review = (() => {
  let data = null, pendingT = null, loading = false;
  const STATUS = { open: '待改', fixed: '已改', confirmed: '已确认' };
  const STATE = { reviewing: '审片中', changes: '已提交本轮修改', approved: '已提交：通过' };
  const info = $('div', { class: 'kv-info' });
  const at = $('span', { class: 'kv-at' }, '—');
  const input = $('textarea', { class: 'kv-input', rows: 2, placeholder: '按 C 在当前时间记一条意见。回车保存，Shift+回车换行，Esc 取消' });
  const list = $('div', { class: 'kv-list' });
  const note = $('textarea', { class: 'kv-input', rows: 2, placeholder: '整体备注（可不填）' });
  const msg = $('div', { class: 'kv-msg' });
  const addBtn = $('button', { class: 'kv-btn ok', disabled: true, onclick: () => addComment() }, '保存这条');
  const cancelBtn = $('button', { class: 'kv-btn ghost', disabled: true, onclick: () => cancelAdd() }, '取消');
  /** 输入框里有字才能点“保存这条”“取消”。 */
  const syncAdd = () => { const has = !!input.value.trim(); addBtn.disabled = !has; cancelBtn.disabled = !has && pendingT === null; };
  body.review.append(info,
    $('div', { class: 'kv-add' }, $('div', { class: 'kv-row' }, $('span', {}, '时间 '), at, $('span', { class: 'kv-grow' }), $('button', { class: 'kv-btn', onclick: () => begin() }, '取当前时间')), input,
      $('div', { class: 'kv-row' }, addBtn, cancelBtn, $('span', { class: 'kv-dim' }, '回车也能保存，Shift+回车换行'))),
    list,
    $('div', { class: 'kv-foot' }, note, $('div', { class: 'kv-row' },
      $('button', { class: 'kv-btn warn', onclick: () => submit('changes') }, '提交本轮修改'),
      $('button', { class: 'kv-btn ok', onclick: () => submit('approved') }, '通过'),
      $('span', { class: 'kv-grow' }),
      $('button', { class: 'kv-btn ghost', title: '把意见整理成一段文字，贴给助手', onclick: () => navigator.clipboard.writeText(data?.message || '').then(() => toast('已复制，贴给助手即可')) }, '复制给助手')), msg));

  async function begin() {
    try { KV.pause(); } catch { /* 暂停不了也照样记 */ }
    try { const p = await KV.playhead(); pendingT = p.t; at.textContent = fmt(p.t); } catch (e) { toast(e.message, true); }
    panel.classList.remove('closed'); show('review'); input.focus(); syncAdd();
  }
  async function addComment() {
    const text = input.value.trim();
    if (!text) { input.focus(); return toast('先写一句要改什么', true); }
    if (pendingT === null) { try { pendingT = (await KV.playhead()).t; } catch { pendingT = 0; } }
    try {
      const p = await KV.playhead().catch(() => ({}));
      await api('review/comments', { method: 'POST', body: { t: pendingT, text, duration: p.duration || undefined } });
      input.value = ''; pendingT = null; at.textContent = '—'; input.blur(); syncAdd();
      await load();
    } catch (err) { toast(err.message, true); }
  }
  function cancelAdd() { input.value = ''; pendingT = null; at.textContent = '—'; input.blur(); syncAdd(); }
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { cancelAdd(); return; }
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing) return;
    e.preventDefault(); addComment();
  });
  input.addEventListener('input', () => syncAdd());
  // C：记意见（输入框、代码编辑器里不算）
  window.addEventListener('keydown', (e) => {
    if (e.key.toLowerCase() !== 'c' || e.metaKey || e.ctrlKey || e.altKey || typing(e.target)) return;
    e.preventDefault(); e.stopPropagation(); begin();
  }, true);

  async function act(c, body) { try { await api('review/comments/' + c.id, { method: 'PATCH', body }); await load(); } catch (e) { toast(e.message, true); } }
  function item(c) {
    const text = $('div', { class: 'kv-text', title: '双击修改' }, c.text);
    text.addEventListener('dblclick', () => {
      const ed = $('textarea', { class: 'kv-input', rows: 2 }); ed.value = c.text;
      ed.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); act(c, { text: ed.value }); } if (e.key === 'Escape') load(); });
      text.replaceWith(ed); ed.focus();
    });
    const frame = c.frame ? $('img', { class: 'kv-frame', src: '/kv/api/review/frames/' + c.id + '.jpg?' + encodeURIComponent(c.updatedAt || c.createdAt), title: '点开看大图', onclick: (e) => e.currentTarget.classList.toggle('big') })
      : c.framePending ? $('div', { class: 'kv-frame wait' }, '截图中…') : c.frameError ? $('div', { class: 'kv-frame wait', title: c.frameError }, '没截到图') : null;
    const btns = [];
    if (c.status === 'fixed') btns.push($('button', { class: 'kv-btn ok', onclick: () => act(c, { status: 'confirmed' }) }, '确认'), $('button', { class: 'kv-btn warn', onclick: () => act(c, { status: 'open' }) }, '打回'));
    if (c.status === 'confirmed') btns.push($('button', { class: 'kv-btn ghost', onclick: () => act(c, { status: 'open' }) }, '重开'));
    if (!c.frame) btns.push($('button', { class: 'kv-btn ghost', onclick: () => api('review/comments/' + c.id + '/frame', { method: 'POST', body: {} }).then(load).catch(e => toast(e.message, true)) }, '重新截图'));
    btns.push($('button', { class: 'kv-btn ghost', onclick: () => { if (confirm('删除这条意见？')) api('review/comments/' + c.id, { method: 'DELETE' }).then(load).catch(e => toast(e.message, true)); } }, '删除'));
    return $('div', { class: 'kv-item s-' + c.status + (c.id === flashId ? ' flash' : ''), 'data-cid': c.id },
      $('div', { class: 'kv-row' }, $('button', { class: 'kv-time', title: '跳到这里', onclick: () => KV.seek(c.t).catch(e => toast(e.message, true)) }, fmt(c.t)),
        $('span', { class: 'kv-chip s-' + c.status }, STATUS[c.status]), $('span', { class: 'kv-dim' }, c.id + (c.round > 1 ? ` · 第${c.round}轮` : '')), $('span', { class: 'kv-grow' })),
      text, c.reply ? $('div', { class: 'kv-reply' }, '助手：' + c.reply) : null, frame, $('div', { class: 'kv-row kv-acts' }, btns));
  }
  async function load() {
    if (loading) return; loading = true;
    try {
      data = await api('review');
      info.replaceChildren(`第 ${data.round} 轮 · ${STATE[data.state] || data.state}` + (data.linkError ? ` · ${data.linkError}` : ''),
        data.waiting ? $('span', { class: 'kv-waiting', title: '助手在后台等你提交：点“提交本轮修改”或“通过”后它会自动收到意见，不用回去说' }, '助手在等') : '');
      const open = data.comments.filter(c => c.status === 'open').length;
      tabs.review.querySelector('.kv-badge').textContent = open ? String(open) : '';
      if (document.activeElement && list.contains(document.activeElement)) return; // 正在改某一条，先不刷
      list.replaceChildren(...(data.comments.length ? data.comments.map(item) : [$('div', { class: 'kv-empty' }, '还没有意见。播放到要改的地方，按 C 记一条。')]));
      if (flashId) list.querySelector(`[data-cid="${flashId}"]`)?.scrollIntoView({ block: 'nearest' });
      marks(data.comments);
    } catch (e) { info.textContent = e.message; }
    finally { loading = false; }
  }
  async function submit(st) {
    try {
      const r = await api('review/submit', { method: 'POST', body: { state: st, note: note.value } });
      note.value = '';
      const ASK = '如果助手没反应，回到助手窗口说一声“看意见”（或点“复制给助手”贴过去）。';
      msg.textContent = r.waiting ? '已提交。助手在后台等着，应该已经收到了。' + ASK
        : r.notify && r.notify.ok ? '已提交，已通知助手。' + ASK
          : r.notify && !r.notify.ok ? `已提交，但没通知到助手（${r.notify.error}）。回到助手窗口说一声“看意见”，或点“复制给助手”贴过去。`
            : '已提交。回到助手窗口说一声“看意见”（或点“复制给助手”贴过去）。';
      await load();
    } catch (e) { toast(e.message, true); }
  }
  // 时间线刻度条上的意见小旗：挂进刻度条里，跟着时间线缩放、滚动走。
  // 换算用轨道里的“时间层”（data-timeline-time-layer）：它的左边是 0 秒，画出来的宽度正好是 1 秒的像素数，片段都按它定位。
  function scaleMap() {
    const ruler = [...document.querySelectorAll('div[data-timeline-zoom-scale]')].find(e => e.querySelector('[data-timeline-grid-cell]'));
    const layer = document.querySelector('[data-timeline-time-layer]');
    if (!ruler || !layer) return null;
    const lr = layer.getBoundingClientRect(), rr = ruler.getBoundingClientRect();
    const pps = lr.width;   // 用实际画出来的宽度（轨道外面可能套着缩放）
    if (!(pps > 0) || !rr.width) return null;
    return { ruler, x: (t) => lr.left - rr.left + t * pps };
  }
  let flagKey = '';
  function marks(comments) {
    const map = scaleMap();
    let host = document.getElementById('kv-marks');
    if (!map) { host?.remove(); flagKey = ''; return; }
    if (!host || host.parentElement !== map.ruler) { host?.remove(); host = $('div', { id: 'kv-marks' }); map.ruler.append(host); flagKey = ''; }
    const shown = (comments || []).filter(c => c.status !== 'confirmed');
    const key = shown.map(c => `${c.id}|${c.status}|${Math.round(map.x(c.t) * 10)}`).join(',') + '|' + map.ruler.clientWidth;
    if (key === flagKey) return;
    flagKey = key;
    host.replaceChildren(...shown.map(c => $('span', { class: 'kv-flag s-' + c.status, style: `left:${map.x(c.t)}px`, title: `${fmt(c.t)} ${c.text}`,
      onpointerdown: (e) => e.stopPropagation(), onclick: (e) => { e.stopPropagation(); KV.seek(c.t); focusComment(c.id); } })));
  }
  /** 点小旗：右边面板打开审片页，滚到那条意见并闪一下。 */
  let flashId = null;
  function focusComment(id) {
    panel.classList.remove('closed');
    flashId = id; setTimeout(() => { flashId = null; list.querySelector('.kv-item.flash')?.classList.remove('flash'); }, 1500);
    show('review');   // 会重新载入列表；载入后 item() 按 flashId 加闪烁
    const el = list.querySelector(`[data-cid="${id}"]`);
    if (el) { el.classList.add('flash'); el.scrollIntoView({ block: 'nearest' }); }
  }
  // 缩放、滚动、换布局后刻度会变：经常对一下（没变就不重画）
  setInterval(() => { if (data && !document.hidden) marks(data.comments); }, 300);
  setInterval(() => { if (!document.hidden) load(); }, 4000);
  return { load, begin };
})();

// ---------- 字幕 ----------
// 每条是一个自动长高的输入框，底下叠一层同字号的“影子”把重点字标红（输入框本身文字透明，光标照常）。
// 回车：光标在字中间 → 在这里拆成两条（时间点按字数估，有配音波形时挪到附近最安静处）；在行首或行尾 → 跳到下一条。
// 行首退格：和上一条合并。⌘B / Ctrl+B 或“标重点”按钮：选中的字标成重点，再按一次取消。Esc：撤回这一条刚才的改动。
const Subs = (() => {
  const MOD = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘' : 'Ctrl+';
  let snap = null, rows = [], undo = [], dirty = false, style = null, cur = -1, filter = null, energy = null;
  let hitAt = 0, lastFocus = null, busyAt = 0;
  const edited = new Set();
  const bar = $('div', { class: 'kv-row kv-tools' });
  const saveBtn = $('button', { class: 'kv-btn ok', title: MOD + 'S', onclick: () => save() }, '保存');
  const markBtn = $('button', { class: 'kv-btn', title: `先在字幕里选中字，再点这里（或按 ${MOD}B）；再点一次取消`, onmousedown: (e) => e.preventDefault(), onclick: () => markSelection() }, $('span', { class: 'kv-mk' }, '标重点'));
  const findBox = $('div', { class: 'kv-find', style: 'display:none' });
  const findIn = $('input', { class: 'kv-input', placeholder: '查找（回车下一个）' }), replIn = $('input', { class: 'kv-input', placeholder: '替换成' });
  const hitN = $('span', { class: 'kv-dim' });
  findBox.append(
    $('div', { class: 'kv-row' }, findIn, $('button', { class: 'kv-btn ghost', title: '上一个（Shift+回车）', onclick: () => goHit(-1) }, '↑'), $('button', { class: 'kv-btn ghost', title: '下一个（回车）', onclick: () => goHit(1) }, '↓'), hitN),
    $('div', { class: 'kv-row' }, replIn, $('button', { class: 'kv-btn', onclick: () => replaceOne() }, '替换这一个'), $('button', { class: 'kv-btn', onclick: () => replaceAll() }, '全部替换')));
  findIn.addEventListener('input', () => { hitAt = 0; render(); });
  findIn.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); goHit(e.shiftKey ? -1 : 1); } });
  const warnBar = $('div', { class: 'kv-row kv-warns' });
  const styleBox = $('div', { class: 'kv-row kv-style', style: 'display:none' });
  const list = $('div', { class: 'kv-list kv-subs', onwheel: () => { busyAt = Date.now(); } });
  const info = $('div', { class: 'kv-info' });
  const help = $('div', { class: 'kv-help' }, `回车：在光标处拆成两条 · 行首退格：并到上一条 · 选中字按 ${MOD}B：标重点 · Esc：撤回这一条`);
  bar.append(saveBtn, $('button', { class: 'kv-btn ghost', title: MOD + 'Z', onclick: () => doUndo() }, '撤销'), markBtn,
    $('button', { class: 'kv-btn ghost', onclick: () => { findBox.style.display = findBox.style.display ? '' : 'none'; if (!findBox.style.display) findIn.focus(); render(); } }, '查找替换'),
    $('span', { class: 'kv-grow' }), $('button', { class: 'kv-mini', title: '重新载入（丢掉没保存的改动）', onclick: () => load(true) }, '↻'));
  body.subs.append(info, bar, findBox, warnBar, styleBox, help, list);

  const push = () => { undo.push({ rows: rows.map(r => ({ ...r })), style: style && { ...style } }); if (undo.length > 100) undo.shift(); };
  const markDirty = () => { dirty = true; saveBtn.textContent = '保存 •'; };
  const changed = () => { markDirty(); render(); };
  function doUndo() { const u = undo.pop(); if (!u) return; rows = u.rows; style = u.style; changed(); }
  const playing = () => { const p = document.querySelector('hyperframes-player'); return p && p.paused === false; };

  async function load(force) {
    if (dirty && !force) { render(); return; }
    if (force && dirty && !confirm('有没保存的改动，重新载入会丢掉。继续？')) return;
    try {
      snap = await api('subs');
      rows = M.toRows(snap.cues); undo = []; dirty = false; edited.clear(); saveBtn.textContent = '保存';
      style = snap.style?.value ? { ...snap.style.value } : {};
      const u = snap.units?.state === 'synced' ? '改动会同步回集目录的字幕文件' : snap.units?.message || '';
      info.textContent = snap.readOnly || `${snap.cues.length} 条 · 每条最多 ${snap.maxChars} 字（${snap.maxSource}）` + (u ? ' · ' + u : '');
      markBtn.disabled = !!snap.readOnly; help.style.display = snap.readOnly ? 'none' : '';
      buildStyle();
      render();
      api('subs/energy').then(e => { energy = e.data ? e : null; }).catch(() => { energy = null; });
    } catch (e) { info.textContent = e.message; }
  }
  function buildStyle() {
    styleBox.replaceChildren();
    if (!snap?.style?.supported) { styleBox.style.display = 'none'; return; }
    styleBox.style.display = '';
    const num = (key, label, range) => {
      const i = $('input', { type: 'number', class: 'kv-input kv-num', min: range[0], max: range[1], placeholder: '默认' });
      if (style[key] !== undefined) i.value = style[key];
      i.addEventListener('change', () => { push(); const v = Number(i.value); if (i.value === '') delete style[key]; else style[key] = Math.max(range[0], Math.min(range[1], v)); changed(); });
      return [$('span', {}, label), i];
    };
    styleBox.append(...num('top', '字幕位置（距顶）', M.SUB_TOP_RANGE), ...num('size', '字号', M.SUB_SIZE_RANGE));
  }
  /** 影子层：同样的字，重点字上色；结尾补一个零宽字符，空行和行尾换行时高度也对。 */
  function paintMirror(mirror, row) {
    mirror.replaceChildren(...M.markedParts(row.text, row.marks).map(p => p.mark ? $('mark', { class: 'kv-mk' }, p.text) : document.createTextNode(p.text)), '​');
  }
  const hits = () => { const q = findIn.value; return q && !findBox.style.display ? rows.filter(r => r.text.includes(q)).map(r => r.id) : []; };
  function render() {
    if (!snap) return;
    const warns = M.subtitleWarnings(rows, snap.maxChars);
    const counts = {};
    for (const w of warns.values()) for (const k of w) counts[k] = (counts[k] || 0) + 1;
    warnBar.replaceChildren(...M.WARN_KINDS.filter(k => counts[k]).map(k => $('button', { class: 'kv-chip warn' + (filter === k ? ' on' : ''), onclick: () => { filter = filter === k ? null : k; render(); } }, `${M.WARN_LABEL[k]} ${counts[k]}`)));
    if (style && snap.frame && M.overSafe(style, snap.frame.height)) warnBar.append($('span', { class: 'kv-chip warn' }, '字幕位置太低，会被平台按钮挡住'));
    const hs = hits(), hitSet = new Set(hs), curHit = hs.length ? hs[((hitAt % hs.length) + hs.length) % hs.length] : null;
    hitN.textContent = findIn.value ? (hs.length ? `${((hitAt % hs.length) + hs.length) % hs.length + 1} / ${hs.length}` : '没找到') : '';
    const act = document.activeElement, focusId = act?.dataset?.id, s0 = act?.selectionStart, s1 = act?.selectionEnd;
    list.replaceChildren(...rows.map((r, i) => {
      const w = warns.get(r.id) || [];
      if (filter && !w.includes(filter)) return null;
      const mirror = $('div', { class: 'kv-mirror', 'aria-hidden': 'true' });
      paintMirror(mirror, r);
      const ta = $('textarea', { class: 'kv-subtext', 'data-id': r.id, rows: 1, spellcheck: 'false', readonly: !!snap.readOnly });
      ta.value = r.text;
      ta.addEventListener('focus', () => { lastFocus = ta; ta._before = { text: r.text, rows, undoLen: undo.length, edited: edited.has(r.id) }; ta._pushed = false; });
      ta.addEventListener('mousedown', () => { if (!playing()) KV.seek(M.cueShowTime(rows.find(x => x.id === r.id) || r)).catch(() => {}); });
      ta.addEventListener('input', () => {
        if (!ta._pushed) { push(); ta._pushed = true; }
        rows = M.setRowText(rows, r.id, ta.value); edited.add(r.id); markDirty();
        if (ta.value.includes('\n')) ta.value = ta.value.replace(/[\r\n]+/g, ' ');
        paintMirror(mirror, rows.find(x => x.id === r.id));
      });
      ta.addEventListener('blur', () => setTimeout(() => { if (!list.contains(document.activeElement)) render(); }, 0));
      ta.addEventListener('keydown', (e) => keys(e, r, ta));
      return $('div', { class: 'kv-sub' + (i === cur ? ' cur' : '') + (w.length ? ' bad' : '') + (hitSet.has(r.id) ? ' hit' : '') + (r.id === curHit ? ' curhit' : ''), 'data-i': i, 'data-row': r.id },
        $('button', { class: 'kv-time', title: '跳到这里', onclick: () => KV.seek(M.cueShowTime(r)) }, fmt(r.start)),
        $('div', { class: 'kv-tx' }, mirror, ta),
        w.length || edited.has(r.id) ? $('div', { class: 'kv-dim kv-subnote' }, edited.has(r.id) ? $('span', { class: 'kv-by' }, '改过') : null, w.map(k => k === 'long' ? `${M.textLen(r.text)} 字，超长` : M.WARN_LABEL[k]).join(' ')) : null);
    }).filter(Boolean));
    if (focusId) { const el = list.querySelector(`textarea[data-id="${focusId}"]`); if (el) { el.focus(); if (s0 != null) el.setSelectionRange(s0, s1 ?? s0); } }
  }
  const focusRow = (id, at) => { const n = list.querySelector(`textarea[data-id="${id}"]`); if (n) { n.focus(); const p = at === 'end' ? n.value.length : at ?? 0; n.setSelectionRange(p, p); n.closest('.kv-sub').scrollIntoView({ block: 'nearest' }); } return n; };
  function markSelection() {
    const ta = lastFocus && lastFocus.isConnected ? lastFocus : null;
    if (!ta || snap?.readOnly) return toast('先在下面的字幕里选中要标的字', true);
    const a = ta.selectionStart, b = ta.selectionEnd, id = ta.dataset.id;
    if (a === b) { ta.focus(); return toast('先选中要标的字（按住拖选）', true); }
    push(); rows = M.toggleRowMark(rows, id, a, b, ta.value); edited.add(id); changed();
    const n = focusRow(id); if (n) n.setSelectionRange(a, b);
  }
  function keys(e, r, ta) {
    if (snap.readOnly) return;
    const a = ta.selectionStart, b = ta.selectionEnd, mod = e.metaKey || e.ctrlKey;
    if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      const text = ta.value, i = rows.findIndex(x => x.id === r.id);
      if (!text.slice(0, a).trim() || !text.slice(a).trim()) {   // 在行首或行尾：去下一条
        const n = rows[i + 1]; if (n) { focusRow(n.id, 0); if (!playing()) KV.seek(M.cueShowTime(n)).catch(() => {}); }
        return;
      }
      push();
      const res = M.splitRow(rows, r.id, a, text, energy);
      if (res.error) { undo.pop(); toast('拆不了', true); return; }
      rows = res.rows; edited.add(r.id); edited.add(res.newId); changed();
      focusRow(res.newId, 0);
      toast(`拆成两条，分界在 ${fmt(res.t)}` + (res.quiet ? '（对准了停顿）' : energy ? '' : '（按字数估算）'));
    } else if (e.key === 'Backspace' && a === 0 && b === 0) {
      const i = rows.findIndex(x => x.id === r.id); if (i <= 0) return;
      e.preventDefault(); push();
      const prevLen = rows[i - 1].text.length;
      const res = M.mergeWithNext(M.setRowText(rows, r.id, ta.value), rows[i - 1].id);
      if (res.error) { undo.pop(); toast(res.error === 'segment' ? '这两条属于不同的配音段，不能合并' : '合并不了', true); return; }
      rows = res.rows; edited.add(res.id); changed();
      focusRow(res.id, prevLen);
    } else if (e.key === 'Escape') {
      e.preventDefault(); e.stopPropagation();
      const before = ta._before;
      if (before && ta._pushed) { rows = before.rows; undo.length = before.undoLen; ta._pushed = false; if (!before.edited) edited.delete(r.id); }
      ta.blur(); render();
    } else if (mod && e.key.toLowerCase() === 'b') {
      e.preventDefault(); e.stopPropagation(); markSelection();
    } else if (mod && e.key.toLowerCase() === 'z' && !e.shiftKey) {
      e.preventDefault(); doUndo();
    } else if (mod && e.key.toLowerCase() === 's') {
      e.preventDefault(); save();
    }
  }
  function goHit(d) {
    const hs = hits(); if (!hs.length) { render(); return; }
    hitAt += d; render();
    const id = hs[((hitAt % hs.length) + hs.length) % hs.length], r = rows.find(x => x.id === id);
    list.querySelector(`[data-row="${id}"]`)?.scrollIntoView({ block: 'nearest' });
    if (r) KV.seek(M.cueShowTime(r)).catch(() => {});
  }
  function replaceOne() {
    const f = findIn.value, hs = hits(); if (!f || !hs.length || snap?.readOnly) return;
    const id = hs[((hitAt % hs.length) + hs.length) % hs.length];
    push(); const res = M.replaceInRows(rows, [id], f, replIn.value);
    rows = res.rows; edited.add(id); changed(); goHit(0);
  }
  function replaceAll() {
    const f = findIn.value; if (!f || snap?.readOnly) return;
    push();
    const ids = rows.filter(r => r.text.includes(f)).map(r => r.id);
    const res = M.replaceInRows(rows, ids, f, replIn.value);
    if (!res.count) { undo.pop(); toast('没找到'); return; }
    rows = res.rows; ids.forEach(id => edited.add(id)); changed(); toast(`替换了 ${res.count} 条（撤销一次全部撤回）`);
  }
  async function save() {
    if (!snap || snap.readOnly) return;
    try {
      const r = await api('subs', { method: 'PUT', body: { baseVersion: snap.version, unitsVersion: snap.units?.version ?? undefined, cues: M.toCues(rows), style: snap.style?.supported ? style : undefined } });
      toast('已保存' + (r.units?.message ? '，' + r.units.message : ''));
      dirty = false; await load();
    } catch (e) {
      toast(e.message, true);
      if (e.status === 409) { dirty = false; await load(); }
    }
  }
  // 跟随播放头：当前那条高亮；用户刚滚过列表、正在改字时不抢着滚
  setInterval(() => {
    if (!snap || body.subs.style.display === 'none' || panel.classList.contains('closed')) return;
    const t = document.querySelector('hyperframes-player')?.currentTime;
    if (!Number.isFinite(t)) return;
    const i = M.rowIndexAt(rows, t);
    if (i === cur) return;
    cur = i;
    list.querySelectorAll('.kv-sub.cur').forEach(x => x.classList.remove('cur'));
    const el = list.querySelector(`.kv-sub[data-i="${i}"]`);
    if (!el) return;
    el.classList.add('cur');
    if (!list.contains(document.activeElement) && Date.now() - busyAt > 3000) el.scrollIntoView({ block: 'nearest' });
  }, 250);
  window.addEventListener('beforeunload', (e) => { if (dirty) { e.preventDefault(); e.returnValue = ''; } });
  return { load };
})();

show(['review', 'subs'].includes(store.get('tab', 'review')) ? store.get('tab', 'review') : 'review');
