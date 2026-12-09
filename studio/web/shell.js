// Kvideo 外壳：左上角 logo、左侧工程栏（切换工程）、顶栏的布局切换（标准 / 竖屏）。由 boot.js 载入（ES 模块）。
// 布局本身由 boot.js 在剪辑台启动前写好（KV.setLayout 换布局会刷新页面）。
const KV = window.KV;
const $ = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v;
    else if (k === 'html') e.innerHTML = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) e.setAttribute(k, v === true ? '' : v);
  }
  for (const k of kids.flat()) if (k != null && k !== false) e.append(k.nodeType ? k : String(k));
  return e;
};
const state = KV.state || {};
const ICON = {
  side: '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.4"><rect x="1.5" y="2.5" width="13" height="11" rx="2"/><path d="M6 2.5v11"/></svg>',
  std: '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="1.5" y="2.5" width="13" height="11" rx="1.5"/><path d="M1.5 9h13M5 2.5V9M11 2.5V9"/></svg>',
  tall: '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="1.5" y="2.5" width="13" height="11" rx="1.5"/><path d="M10 2.5v11M1.5 8.5H10M5.5 2.5v6"/></svg>',
  down: '<svg viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M3 4.5l3 3 3-3"/></svg>',
};

// ---------- 顶栏：logo 和工程名 ----------
function mountBrand() {
  const logo = document.querySelector('svg[aria-label="Hyperframes"]');
  if (!logo) return false;
  if (document.getElementById('kv-brand')) return true;
  const box = logo.closest('a,button') || logo;
  const row = box.parentElement;
  box.style.display = 'none';
  const brand = $('button', { id: 'kv-brand', type: 'button', title: '工程（切换、新开）', onclick: () => Drawer.toggle() },
    $('span', { class: 'kv-side-ico', html: ICON.side }),
    $('img', { src: '/kv/logo.svg', alt: '', width: 20, height: 20 }),
    $('span', { class: 'kv-word' }, 'Kvideo'));
  row.insertBefore(brand, box);
  const name = row.querySelector('span.text-text-1');
  if (name) {
    name.textContent = state.name || name.textContent;
    name.setAttribute('data-kv-keep', '');
    name.classList.add('kv-projname');
    name.title = '切换工程';
    name.append($('span', { class: 'kv-down', html: ICON.down }));
    name.addEventListener('click', () => Drawer.toggle());
  }
  return true;
}

// ---------- 顶栏：布局切换 ----------
function mountLayout() {
  if (document.getElementById('kv-layout')) return true;
  const win = [...document.querySelectorAll('button[aria-haspopup="menu"]')].find(b => /^(窗口|Window)$/.test(b.textContent.trim()));
  if (!win || !KV.layout) return false;
  const host = win.closest('div.relative') || win;
  const seg = $('div', { id: 'kv-layout', role: 'group', 'aria-label': '布局' });
  for (const [mode, label] of Object.entries(KV.LAYOUTS)) {
    seg.append($('button', { type: 'button', class: mode === KV.layout ? 'on' : '', title: label + (mode === 'tall' ? '：预览占一整列，适合竖屏短视频' : '：预览在中间，适合横屏'), 'aria-pressed': String(mode === KV.layout),
      onclick: () => { if (mode !== KV.layout) KV.setLayout(mode); }, html: ICON[mode] + `<span>${mode === 'tall' ? '竖屏' : '标准'}</span>` }));
  }
  host.parentElement.insertBefore(seg, host);
  return true;
}

function whenReady(fn) {
  if (fn()) return;
  const t = setInterval(() => fn() && clearInterval(t), 400);
  setTimeout(() => clearInterval(t), 30000);
}
whenReady(mountBrand);
whenReady(mountLayout);

// ---------- 左侧工程栏 ----------
const Drawer = (() => {
  const list = $('div', { class: 'kv-dlist' });
  const search = $('input', { class: 'kv-input', type: 'search', placeholder: '搜工程：题目、频道、阶段' });
  const ver = $('span', { class: 'kv-dim' });
  const el = $('aside', { id: 'kv-drawer', 'aria-label': '工程', 'aria-hidden': 'true' },
    $('div', { class: 'kv-dhead' },
      $('img', { src: '/kv/logo.svg', alt: '', width: 22, height: 22 }),
      $('b', {}, 'Kvideo'), $('span', {}, '剪辑台'), ver, $('span', { class: 'kv-grow' }),
      $('button', { class: 'kv-mini', title: '关闭（Esc）', onclick: () => close() }, '×')),
    $('div', { class: 'kv-dsearch' }, search),
    list,
    $('div', { class: 'kv-dfoot' },
      $('a', { href: '/kv/' }, '全部工程'),
      $('a', { href: '/kv/templates', target: '_blank' }, '模板库'),
      $('a', { href: '/kv/about', target: '_blank' }, '关于')));
  const scrim = $('div', { id: 'kv-scrim', onclick: () => close() });
  const busy = $('div', { id: 'kv-busy' });
  document.body.append(scrim, el, busy);
  let rows = null;

  const ago = (ms) => {
    const s = (Date.now() - ms) / 1000;
    if (s < 60) return '刚刚';
    if (s < 3600) return Math.floor(s / 60) + ' 分钟前';
    if (s < 86400) return Math.floor(s / 3600) + ' 小时前';
    if (s < 86400 * 7) return Math.floor(s / 86400) + ' 天前';
    const d = new Date(ms); return `${d.getMonth() + 1}-${String(d.getDate()).padStart(2, '0')}`;
  };
  const stageShort = (s) => (s || '').replace(/[（(].*$/, '').trim();

  function render() {
    const q = search.value.trim().toLowerCase();
    list.replaceChildren();
    if (!rows) { list.append($('p', { class: 'kv-empty' }, '读取中…')); return; }
    const hit = rows.filter(r => !q || [r.name, r.channelName, r.stage, r.episode].join(' ').toLowerCase().includes(q));
    if (!hit.length) { list.append($('p', { class: 'kv-empty' }, rows.length ? '没有对得上的工程' : '还没有工程。让助手按阶段 5 建好工程后，这里会列出来。')); return; }
    const groups = new Map();
    for (const r of hit) { if (!groups.has(r.channelName)) groups.set(r.channelName, []); groups.get(r.channelName).push(r); }
    for (const [name, items] of groups) {
      list.append($('div', { class: 'kv-dgroup' }, name, $('span', {}, String(items.length))));
      for (const r of items) {
        const cur = r.dir === state.project;
        const st = stageShort(r.stage);
        const done = /^(完成|搁置)/.test(st) || r.stage.includes('已导出');
        list.append($('a', { class: 'kv-ditem' + (cur ? ' cur' : '') + (done ? ' done' : ''), href: '/kv/open?dir=' + encodeURIComponent(r.dir), title: r.episode,
          onclick: (e) => { if (cur) { e.preventDefault(); close(); return; } busy.textContent = `正在打开「${r.name}」…`; busy.classList.add('on'); } },
          $('span', { class: 'kv-dname' }, r.name),
          $('span', { class: 'kv-dmeta' },
            $('span', { class: 'kv-ratio' }, r.height > r.width ? '竖' : '横'),
            st ? $('span', {}, st) : null,
            $('span', { class: 'kv-grow' }),
            cur ? $('span', { class: 'kv-curtag' }, '正在看') : $('span', {}, ago(r.mtime)))));
      }
    }
  }
  async function load() {
    try { rows = (await (await fetch('/kv/api/projects')).json()).projects || []; }
    catch (e) { rows = []; list.replaceChildren($('p', { class: 'kv-empty' }, '读不到工程列表：' + e.message)); return; }
    render();
  }
  fetch('/kv/api/about').then(r => r.json()).then(a => { if (a.version) ver.textContent = 'v' + a.version; }).catch(() => {});
  search.addEventListener('input', render);
  function open() { el.classList.add('on'); scrim.classList.add('on'); el.setAttribute('aria-hidden', 'false'); render(); load(); setTimeout(() => search.focus(), 50); }
  function close() { el.classList.remove('on'); scrim.classList.remove('on'); el.setAttribute('aria-hidden', 'true'); }
  window.addEventListener('keydown', (e) => { if (e.key === 'Escape' && el.classList.contains('on')) { e.stopPropagation(); close(); } }, true);
  return { open, close, toggle: () => (el.classList.contains('on') ? close() : open()) };
})();
KV.projects = Drawer;

// ---------- 导出的成片：在文件夹里显示 ----------
// 剪辑台“导出”的成片在 <工程>/renders/。导出列表每一行加“在文件夹中显示”；
// 页面开着时有新导出完成，自动在访达（Mac）/ 资源管理器（Windows）里打开所在文件夹并选中它，同时提示完整路径（不用再下载一份）。
const Renders = (() => {
  const plat = navigator.userAgentData?.platform || navigator.platform || '';
  const FINDER = /Mac/i.test(plat) ? '访达' : /Win/i.test(plat) ? '资源管理器' : '文件夹';
  let known = null;   // 页面打开时已经完成的导出，不自动打开
  const reveal = async (name) => {
    const r = await fetch('/kv/api/reveal', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || '打不开文件夹');
    return j.path;
  };
  function note(html, ms = 9000) {
    const t = $('div', { class: 'kv-note' });
    t.append(...html, $('button', { class: 'kv-mini', title: '关闭', onclick: () => t.remove() }, '×'));
    document.body.append(t);
    setTimeout(() => t.remove(), ms);
  }
  async function poll() {
    let files = [];
    try { files = (await (await fetch('/kv/api/renders')).json()).files || []; } catch { return; }
    const done = files.filter(f => f.status === 'complete');
    if (known === null) { known = new Set(done.map(f => f.name)); return; }
    for (const f of done) {
      if (known.has(f.name)) continue;
      known.add(f.name);
      let shown = false;
      try { await reveal(f.name); shown = true; } catch { /* 打不开也照样给路径 */ }
      note([$('b', {}, '导出好了'), $('div', { class: 'kv-path' }, f.path),
        $('div', { class: 'kv-row' }, shown ? $('span', { class: 'kv-dim' }, `已在${FINDER}里打开`) : null,
          $('button', { class: 'kv-btn', onclick: () => reveal(f.name).catch(() => {}) }, '在文件夹中显示'),
          $('button', { class: 'kv-btn ghost', onclick: (e) => navigator.clipboard.writeText(f.path).then(() => { e.target.textContent = '已复制'; }) }, '复制路径'))], 20000);
    }
  }
  // 导出列表的每一行（缩略图按钮的 aria-label 是“打开 <文件名> in a new tab”）后面加一个按钮
  function decorate() {
    for (const b of document.querySelectorAll('button[aria-label]')) {
      const m = /^(?:打开|Open)\s+(\S+\.(?:mp4|mov|webm|gif|mkv))/i.exec(b.getAttribute('aria-label') || '');
      if (!m) continue;
      const row = b.parentElement;
      if (!row || row.querySelector('.kv-reveal')) continue;
      row.append($('button', { type: 'button', class: 'kv-reveal', title: `在${FINDER}里显示（文件在工程的 renders 文件夹）`,
        onclick: (e) => { e.stopPropagation(); reveal(m[1]).catch(err => note([err.message])); }, html: '<svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.4"><path d="M1.5 4.5a1 1 0 0 1 1-1h3.6l1.4 1.5h6a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1z"/></svg>' }));
    }
  }
  poll();
  setInterval(() => { if (!document.hidden) poll(); }, 3000);
  setInterval(decorate, 1000);
  return { reveal };
})();
KV.renders = Renders;
