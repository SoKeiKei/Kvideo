// Kvideo “文本”页：剪辑台左上，零件库旁边。借用引擎没用到的“幻灯片”面板位（boot.js 把它放进左上那组、改名“文本”），
// 这里把面板内容换成自己的：在当前时间插一段文字（中性样式，不套风格包）、给选中的元素加入场 / 强调 / 出场动效（小方块里循环演示；没选中时点动效 = 插一段带这个动效的默认文字），
// 列出选中元素的动画（读引擎自己的动画系统：谁加的都列，改时长、删掉也走引擎接口），细调（属性、速度曲线、关键帧）和文字颜色字号到引擎的“属性”页。由 boot.js 载入（ES 模块）。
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
  if (!r.ok) throw new Error(j.error || '操作失败');
  return j;
};
const store = { get(k, d) { try { const v = localStorage.getItem('kv.' + k); return v === null ? d : JSON.parse(v); } catch { return d; } }, set(k, v) { try { localStorage.setItem('kv.' + k, JSON.stringify(v)); } catch { /* */ } } };
const fmt = (s) => { s = Math.max(0, s); const m = Math.floor(s / 60); return `${m}:${(s - m * 60).toFixed(1).padStart(4, '0')}`; };
function toast(msg, bad) {
  const t = $('div', { class: 'kv-toast' + (bad ? ' bad' : '') }, msg);
  document.body.append(t);
  setTimeout(() => t.remove(), 3500);
}

const SLOTS = [['in', '入场', '元素出现时'], ['emph', '强调', '加在当前时间，可以加多个'], ['out', '出场', '元素消失前']];
// 引擎动画类型 / 属性 / 速度曲线的中文（和 zh-kv.json 一致）
const METHOD = { from: '从…出现', to: '变化到', fromTo: '从…到…', set: '瞬间设定' };
const PROP = { x: '左右移动', y: '上下移动', opacity: '透明度', autoAlpha: '透明度', scale: '缩放', scaleX: '横向缩放', scaleY: '纵向缩放', rotation: '旋转', filter: '滤镜', clipPath: '裁切', color: '颜色', backgroundColor: '背景', fontSize: '字号', letterSpacing: '字间距', width: '宽', height: '高', keyframes: '关键帧' };
const EASE = { none: '匀速', 'power1.out': '减速·轻', 'power2.out': '减速·中', 'power3.out': '减速·强', 'power4.out': '减速·很强', 'power1.in': '加速·轻', 'power2.in': '加速·中', 'power3.in': '加速·强', 'power1.inOut': '慢-快-慢·轻', 'power2.inOut': '慢-快-慢·中', 'power3.inOut': '慢-快-慢·强', 'circ.inOut': '圆滑慢-快-慢', 'back.in': '先往回拉再出发', 'back.out': '冲过头再回弹', 'back.inOut': '两头回弹', 'elastic.out': '弹性收尾', 'bounce.out': '落地弹跳', 'expo.out': '急刹车', 'expo.in': '急加速', hold: '定住' };
const easeName = (e) => EASE[e] || EASE[String(e).replace(/\(.*\)$/, '')] || e || '默认';

let presets = null, sel = null, kind = store.get('insKind', 'title'), busy = false, anims = [], selInfo = null;

// ---------- 界面 ----------
const text = $('textarea', { class: 'kvt-input', rows: 2, placeholder: '要插入的文字，回车换行' });
const dur = $('input', { class: 'kvt-input kvt-num', type: 'number', min: '0.2', max: '30', step: '0.5', value: String(store.get('insDur', 3)) });
const cards = $('div', { class: 'kvt-cards' });
const selLine = $('div', { class: 'kvt-sel' });
const applied = $('div', { class: 'kvt-applied' });
const tiles = $('div', { class: 'kvt-fx' });
const undoBtn = $('button', { class: 'kvt-btn ghost', disabled: true, onclick: () => undo() }, '撤销上一步');
const root = $('div', { id: 'kv-textpage' },
  $('div', { class: 'kvt-sec' }, $('div', { class: 'kvt-h' }, '插入文字'), cards, text,
    $('div', { class: 'kvt-row' }, $('span', { class: 'kvt-dim' }, '显示'), dur, $('span', { class: 'kvt-dim' }, '秒'), $('span', { class: 'kvt-grow' }),
      $('button', { class: 'kvt-btn ok', onclick: () => addText() }, '插入到当前时间'))),
  $('div', { class: 'kvt-sec' }, $('div', { class: 'kvt-row' }, $('div', { class: 'kvt-h' }, '选中的元素'), $('span', { class: 'kvt-grow' }),
    $('button', { class: 'kvt-btn ghost', title: '在“属性”页改文字、字体、字号、颜色，细调动画（属性、速度曲线、关键帧）', onclick: () => openDesign() }, '去属性里细调')), selLine, applied),
  $('div', { class: 'kvt-sec' }, $('div', { class: 'kvt-h' }, '动效'), $('div', { class: 'kvt-dim' }, '鼠标移上去看效果。选中了元素：点一下加给它（入场、出场各留一个，再点别的会替换）；没选中：点一下插入一段带这个动效的文字'), tiles),
  $('div', { class: 'kvt-sec kvt-row' }, undoBtn, $('span', { class: 'kvt-grow' }), $('span', { class: 'kvt-dim' }, '更早的改动用“版本历史”退回')));
text.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); addText(); } });

function drawCards() {
  cards.replaceChildren(...presets.text.map(p => $('button', { class: 'kvt-card' + (p.id === kind ? ' on' : ''), title: p.name, onclick: () => { kind = p.id; store.set('insKind', kind); drawCards(); } },
    $('div', { class: 'kvt-stage' }, $('span', { class: 'kvt-sample s-' + p.id }, '文本')), $('div', { class: 'kvt-cap' }, p.name))));
}
function drawTiles() {
  tiles.replaceChildren(...SLOTS.map(([slot, name, hint]) => $('div', { class: 'kvt-group' },
    $('div', { class: 'kvt-sub' }, name, $('span', { class: 'kvt-dim' }, ' · ' + hint)),
    $('div', { class: 'kvt-grid' }, presets.fx.filter(f => f.slot === slot).map(f => {
      return $('button', { class: 'kvt-tile', title: sel ? `给选中的元素加“${f.name}”` : `插入一段文字，带“${f.name}”`, onclick: () => addFx(f) },
        $('div', { class: 'kvt-stage' }, $('span', { class: 'kvt-glyph a-' + f.id }, '文')), $('div', { class: 'kvt-cap' }, f.name));
    })))));
}
function drawSel() {
  if (!sel) {
    selLine.replaceChildren($('span', { class: 'kvt-dim' }, '没有选中元素。在画面或“图层”里点一个元素。'));
    applied.replaceChildren();
    return;
  }
  const isText = selInfo?.dataAttributes?.['kv-insert'] === 'text';
  selLine.replaceChildren($('span', { class: 'kvt-name' }, sel.label || sel.handle.split(':').pop()), isText ? $('span', { class: 'kvt-tag' }, '插入的文字') : '',
    selInfo?.animationEditingBlocked ? $('span', { class: 'kvt-dim' }, '（这个元素的动画不能在剪辑台里改）') : '');
  applied.replaceChildren(...(anims.length ? anims.map(a => {
    const d = $('input', { class: 'kvt-input kvt-num sm', type: 'number', min: '0', max: '60', step: '0.1', value: String(Math.round((a.duration || 0) * 100) / 100), title: '时长（秒）' });
    d.addEventListener('change', () => engineEdit(a, { duration: Math.max(0, Number(d.value) || 0) }, `时长改成 ${d.value} 秒`));
    const props = Object.keys(a.properties || {}).map(k => PROP[k] || k).concat(a.hasKeyframes ? ['关键帧'] : []).join('、');
    return $('div', { class: 'kvt-fxrow' },
      $('span', { class: 'kvt-slot m-' + a.method }, METHOD[a.method] || a.method),
      $('div', { class: 'kvt-fxmain' },
        $('div', {}, $('button', { class: 'kvt-time', title: '跳到这里', onclick: () => KV.seek(a.position) }, fmt(a.position)), $('span', { class: 'kvt-dim' }, ' ' + easeName(a.ease))),
        props ? $('div', { class: 'kvt-dim kvt-props' }, props) : ''),
      $('span', { class: 'kvt-grow' }), d, $('span', { class: 'kvt-dim' }, '秒'),
      $('button', { class: 'kvt-x', title: '删掉这段动画', onclick: () => engineDelete(a) }, '×'));
  }) : [$('div', { class: 'kvt-dim' }, '这个元素还没有动画。')]));
}

// ---------- 动作 ----------
async function playheadT() { try { KV.pause(); } catch { /* */ } return (await KV.playhead()).t; }
async function addText() {
  if (busy) return;
  const v = text.value.trim(); if (!v) { text.focus(); return toast('先写要插入的文字', true); }
  busy = true;
  try {
    const d = Number(dur.value) || 3; store.set('insDur', d);
    const r = await api('insert/text', { method: 'POST', body: { text: v, preset: kind, t: await playheadT(), duration: d } });
    text.value = ''; undoBtn.disabled = false;
    toast(`已插入（${fmt(r.start)} 起 ${r.duration} 秒）。在画面里拖位置、双击改字`);
    // 选中刚插的文字，方便接着加动效、去属性里改
    selectNew(r.hfId);
  } catch (e) { toast(e.message, true); } finally { busy = false; }
}
/** 剪辑台发现文件变了、刷新完才认得新元素：隔一会儿试一次，最多试 10 秒。 */
async function selectNew(hfId) {
  for (let i = 0; i < 14; i++) {
    await new Promise((r) => setTimeout(r, 700));
    try {
      const look = await KV.call('studio_look', { filter: hfId, limit: 5 });
      const el = (look.elements || []).find(e => String(e.handle).endsWith(':' + hfId));
      if (el && (await KV.call('studio_select', { handle: el.handle }))?.ok) return;
    } catch { /* 还没刷新好 */ }
  }
}
async function addFx(f) {
  if (busy) return;
  // 没选中元素：插一段默认文字（用上面选的样式，输入框有字就用输入框的字），带上这个动效
  if (!sel) {
    busy = true;
    try {
      const d = Number(dur.value) || 3; store.set('insDur', d);
      const v = text.value.trim() || '双击修改文字';
      const r = await api('insert/text', { method: 'POST', body: { text: v, preset: kind, t: await playheadT(), duration: d, fx: f.id } });
      text.value = ''; undoBtn.disabled = false;
      toast(`已插入文字，带“${f.name}”（${fmt(r.start)} 起 ${r.duration} 秒）。双击画面里的字改内容`);
      selectNew(r.hfId);
    } catch (e) { toast(e.message, true); } finally { busy = false; }
    return;
  }
  busy = true;
  try {
    // 入场 / 出场各留一个：先用引擎接口删掉贴着元素开头（入场）或结尾（出场）的那段旧动画，谁加的都算
    const old = slotTwins(f.slot);
    for (const a of old) await KV.call('studio_delete_animation', { handle: sel.handle, animationId: a.animationId });
    if (old.length) await new Promise((r) => setTimeout(r, 400));
    await api('insert/fx', { method: 'POST', body: { handle: sel.handle, t: await playheadT(), fx: f.id } });
    undoBtn.disabled = false;
    toast(old.length ? `已换成“${f.name}”` : `已加“${f.name}”`);
    setTimeout(refreshFx, 900);
  } catch (e) { toast(e.message, true); } finally { busy = false; }
}
/** 和这次要加的入场 / 出场同一个位置的旧动画。 */
function slotTwins(slot) {
  const st = Number(selInfo?.dataAttributes?.start), du = Number(selInfo?.dataAttributes?.duration);
  if (slot === 'emph' || !Number.isFinite(st)) return [];
  const near = (a, b) => Math.abs(a - b) < 0.05;
  if (slot === 'in') return anims.filter(a => (a.method === 'from' || a.method === 'fromTo') && near(a.position, st));
  if (!Number.isFinite(du)) return [];
  return anims.filter(a => a.method === 'to' && near(a.position + a.duration, st + du));
}
async function engineEdit(a, change, what) {
  if (busy || !sel) return; busy = true;
  try { const r = await KV.call('studio_update_animation', { handle: sel.handle, animationId: a.animationId, ...change }); if (r && r.ok === false) throw new Error(r.reason || '改不了'); toast(what); }
  catch (e) { toast(e.message, true); } finally { busy = false; setTimeout(refreshFx, 600); }
}
async function engineDelete(a) {
  if (busy || !sel) return; busy = true;
  try { const r = await KV.call('studio_delete_animation', { handle: sel.handle, animationId: a.animationId }); if (r && r.ok === false) throw new Error(r.reason || '删不了'); toast('已删掉这段动画（⌘Z 可撤销）'); }
  catch (e) { toast(e.message, true); } finally { busy = false; setTimeout(refreshFx, 600); }
}
async function undo() {
  try { const r = await api('insert/undo', { method: 'POST', body: {} }); undoBtn.disabled = true; toast('已撤销：' + r.undone); setTimeout(refreshFx, 900); }
  catch (e) { undoBtn.disabled = true; toast(e.message, true); }
}
/** 选中元素的动画：问引擎（studio_inspect），谁加的都列出来。 */
async function refreshFx() {
  if (!sel) { anims = []; selInfo = null; drawSel(); if (presets) drawTiles(); return; }
  try { selInfo = await KV.call('studio_inspect', { handle: sel.handle }); anims = (selInfo?.animations || []).slice().sort((x, y) => x.position - y.position); }
  catch { selInfo = null; anims = []; }
  drawSel(); if (presets) drawTiles();
}
/** 切到引擎的“属性”页（dockview 的标签认 pointerdown）。 */
function openDesign() {
  const t = document.querySelector('[data-tab-panel-id=design]');
  if (!t) return toast('没找到“属性”页，从“窗口”菜单打开', true);
  for (const type of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click']) t.dispatchEvent(new (type.startsWith('pointer') ? PointerEvent : MouseEvent)(type, { bubbles: true, cancelable: true, button: 0 }));
  // 展开“动画”一节（已经展开就不动：展开时下面有“添加效果”）
  setTimeout(() => {
    const open = [...document.querySelectorAll('button')].some(b => /添加效果|Add effect/.test(b.textContent || '') && b.offsetParent);
    if (open) return;
    const head = [...document.querySelectorAll('button, [role=button]')].find(b => /^(动画|Animation)\b/.test((b.textContent || '').trim()) && b.offsetParent && !b.closest('#kv-textpage'));
    head?.click();
  }, 300);
}

// ---------- 挂到“文本”面板里 ----------
// dockview 把每个面板的内容画在一个浮层（.dv-render-overlay）里，盖在所在组的内容区上；“文本”标签激活时，和内容区重合、可见的那个浮层就是它的。
let host = null;
function mount() {
  const tab = document.querySelector('[data-tab-panel-id=slideshow]');
  if (!tab) return false;
  const label = tab.querySelector('.hf-dock-tab-label'); if (label && label.textContent !== '文本') label.textContent = '文本';
  if (host && host.isConnected && root.isConnected) return isVisible();
  if (!tab.classList.contains('dv-active-tab')) return false;
  const cc = tab.closest('.dv-groupview')?.querySelector('.dv-content-container');
  if (!cc) return false;
  const r = cc.getBoundingClientRect();
  const near = (a, b) => Math.abs(a - b) < 3;
  const o = [...document.querySelectorAll('.dv-render-overlay')].find(o => o.style.visibility !== 'hidden' && !o.hasAttribute('data-kv-text') && (() => { const q = o.getBoundingClientRect(); return near(q.left, r.left) && near(q.top, r.top) && near(q.width, r.width) && near(q.height, r.height); })());
  const inner = o?.querySelector('.dv-react-part > div');
  if (!inner) return false;
  document.querySelectorAll('[data-kv-text]').forEach(x => x.removeAttribute('data-kv-text'));
  o.setAttribute('data-kv-text', '');
  inner.append(root); host = o;
  return true;
}
const isVisible = () => !!host && host.style.visibility !== 'hidden' && host.getBoundingClientRect().width > 0;

async function poll() {
  if (!mount()) return;
  if (!presets) {
    try { presets = await api('insert/presets'); undoBtn.disabled = !presets.canUndo; drawCards(); drawTiles(); drawSel(); }
    catch { return; }
  }
  try {
    const look = await KV.call('studio_look', { limit: 1 });
    const s = look.selection; const h = s && (typeof s === 'string' ? s : s.handle);
    if ((sel && sel.handle) === h) {
      // 同一个元素：动画数量变了（在“属性”里加删过）就重读
      if (sel && typeof s === 'object' && s.animationCount !== undefined && s.animationCount !== anims.length && !busy) await refreshFx();
      return;
    }
    sel = h ? { handle: h, label: typeof s === 'object' ? (s.label || '') : '' } : null;
    await refreshFx();
  } catch { /* 剪辑台还没好 */ }
}
setInterval(poll, 800);
