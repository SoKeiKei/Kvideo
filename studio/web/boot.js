// Kvideo 剪辑台注入脚本：在原版 HyperFrames 剪辑台的网页最前面运行（比剪辑台自己的代码早）。
// 1. 接住剪辑台登记给助手的页面工具（navigator/document.modelContext），审片面板靠它读写播放头；
// 2. 按对照表把界面英文换成中文（对照表 zh.json，来源和许可见 NOTICE.md；zh-kv.json 是 Kvideo 自己补的，重名以它为准）；
// 3. 隐藏 HeyGen 的推广入口（桌面版、登录、云端助手）；
// 4. 载入 Kvideo 面板（审片、字幕）和外壳（左上角 logo、工程栏、布局切换）；
// 1b. 布局预设（标准 / 竖屏，默认不开“代码”页）在剪辑台读布局之前写好。
(() => {
  'use strict';
  const KV = (window.KV = window.KV || {});

  // ---------- 1. 页面工具 ----------
  const tools = (KV.tools = {});
  const mc = {
    registerTool(t) { if (t && t.name) tools[t.name] = t; },
    unregisterTool(n) { delete tools[n]; },
    provideContext() {}, clearContext() {},
  };
  try { Object.defineProperty(document, 'modelContext', { value: mc, configurable: true }); } catch (e) { /* 已有就算了 */ }
  try { if (!navigator.modelContext) Object.defineProperty(navigator, 'modelContext', { value: mc, configurable: true }); } catch (e) { /* */ }
  KV.call = async (name, input) => {
    const t = tools[name];
    if (!t) throw new Error('剪辑台还没准备好（' + name + '）');
    return t.execute(input || {});
  };
  /** 播放头（秒）。优先读播放器元素，读不到再问剪辑台。 */
  KV.playhead = async () => {
    const p = document.querySelector('hyperframes-player');
    if (p && Number.isFinite(p.currentTime)) return { t: p.currentTime, duration: Number(p.duration) || null };
    const r = await KV.call('studio_look', { detail: 'compact' });
    return { t: Number(r.playhead) || 0, duration: Number(r.duration) || null, playing: !!r.isPlaying };
  };
  KV.seek = (t) => KV.call('studio_seek', { time: Math.max(0, t) });
  // 暂停：点剪辑台自己的暂停按钮（直接调播放器 pause() 会让界面上的播放状态对不上）
  KV.pause = () => {
    const btn = [...document.querySelectorAll('button[aria-label]')].find((b) => ['Pause', '暂停'].includes(b.getAttribute('aria-label')));
    if (btn) btn.click();
  };

  // ---------- 1a. ←/→ 逐帧（Shift 一次 10 帧） ----------
  // 引擎自带这组快捷键，但焦点停在按钮上、或在预览里选中了元素（方向键变成挪元素）时不生效，
  // 用户会以为没有。这里在最前面接住：只要不是在打字，←/→ 一律逐帧（先暂停）。挪元素改用拖动。
  const frameFps = () => {
    const docs = [document];
    const p = document.querySelector('hyperframes-player');
    if (p && p.shadowRoot) docs.push(p.shadowRoot);
    for (const d of docs) for (const f of d.querySelectorAll('iframe')) {
      try { const v = Number(f.contentDocument?.querySelector('[data-fps]')?.getAttribute('data-fps')); if (v > 0) return v; } catch (e) { /* 跨域的不管 */ }
    }
    return 30;
  };
  const typing = (t) => !!(t && t.closest && t.closest('input, textarea, select, [contenteditable=""], [contenteditable="true"]'));
  let stepQ = Promise.resolve();
  const onArrow = (e) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing || typing(e.target)) return;
    if (document.querySelector('[role=dialog][aria-modal=true]')) return;
    e.preventDefault(); e.stopImmediatePropagation();
    const n = (e.key === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 10 : 1);
    stepQ = stepQ.then(async () => {
      const p = document.querySelector('hyperframes-player');
      if (p && p.paused === false) KV.pause();
      const fps = frameFps();
      const { t, duration } = await KV.playhead();
      let f = Math.round(t * fps) + n;
      if (duration) f = Math.min(f, Math.floor(duration * fps));
      const to = Math.max(0, f) / fps;
      await KV.seek(to);
      // 等播放头真的到位再处理下一下，连按才不会少走
      for (let i = 0; i < 20; i++) {
        if (Math.abs((await KV.playhead()).t - to) < 0.5 / fps) break;
        await new Promise((r) => setTimeout(r, 25));
      }
    }).catch(() => {});
  };
  window.addEventListener('keydown', onArrow, true);
  // 预览画面在 iframe 里，点过画面后按键先到 iframe，那边也接住
  const hooked = new WeakSet();
  const hookFrames = () => {
    const docs = [document];
    const p = document.querySelector('hyperframes-player');
    if (p && p.shadowRoot) docs.push(p.shadowRoot);
    for (const d of docs) for (const f of d.querySelectorAll('iframe')) {
      try { const w = f.contentWindow; if (w && !hooked.has(w)) { w.addEventListener('keydown', onArrow, true); hooked.add(w); } } catch (e) { /* */ }
    }
  };
  setInterval(hookFrames, 1000);

  // ---------- 1b. 布局 ----------
  // 剪辑台把面板布局存在 localStorage 的 hf-studio-ui-preferences:<工程id>.dockLayout，页面加载时读一次。
  // 我们在它读之前写进去：每个工程记“标准 / 竖屏”哪种布局，每种布局记用户自己拖过的样子；
  // 第一次打开按画幅选（竖的片用竖屏布局）；预设里不带“代码”页（要用从“窗口”菜单打开）。
  const ls = (() => { try { return window.localStorage; } catch (e) { return null; } })();
  const sget = (k, d) => { try { const v = ls && ls.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } };
  const sset = (k, v) => { try { ls && ls.setItem(k, JSON.stringify(v)); } catch (e) { /* 存不了就算了 */ } };
  let st = {};
  try { const x = new XMLHttpRequest(); x.open('GET', '/kv/api/state', false); x.send(); if (x.status === 200) st = JSON.parse(x.responseText); } catch (e) { /* */ }
  KV.state = st;
  const PANEL = (id, title, extra) => Object.assign({ id, contentComponent: 'panel', tabComponent: 'props.defaultTabComponent', title, renderer: 'always', minimumWidth: 200 }, extra);
  const PANELS = {
    compositions: PANEL('compositions', 'Compositions'), assets: PANEL('assets', 'Assets'), catalog: PANEL('catalog', 'Catalog'),
    preview: PANEL('preview', 'Preview', { minimumHeight: 200, minimumWidth: 360 }),
    design: PANEL('design', 'Design'), layers: PANEL('layers', 'Layers'), renders: PANEL('renders', 'Renders'),
    variables: PANEL('variables', 'Variables'), motionBlur: PANEL('motionBlur', 'Blur'),
    slideshow: PANEL('slideshow', 'Slideshow'), // 借引擎的“幻灯片”面板位当 Kvideo 的“文本”页（text.js 把内容换掉）
    timeline: PANEL('timeline', 'Timeline', { minimumHeight: 100 }),
  };
  const LEFT = ['compositions', 'assets', 'catalog', 'slideshow'];
  const RIGHT = ['design', 'layers', 'renders', 'variables', 'motionBlur'];
  const leaf = (id, views, size) => ({ type: 'leaf', data: { views, activeView: views[0], id }, size: Math.round(size) });
  const branch = (data, size) => ({ type: 'branch', data, size: Math.round(size) });
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  KV.LAYOUTS = { std: '标准布局', tall: '竖屏布局' };
  function preset(mode) {
    const W = Math.max(900, window.innerWidth - (sget('kv.open', true) ? (sget('kv.wide', false) ? 532 : 372) : 0));
    const H = Math.max(500, window.innerHeight - 40);
    const L = clamp(W * 0.22, 220, 340), R = clamp(W * 0.25, 240, 380);
    let root;
    if (mode === 'tall') {
      // 预览占右边一整列（高度拉满），左边上半是片段 / 属性，下半是时间轴
      const P = clamp(Math.round((H - 120) * 9 / 16) + 48, 380, W * 0.45);
      const th = Math.round(H * 0.46);
      const rest = W - P;
      root = branch([branch([branch([leaf('3', LEFT, rest * 0.45), leaf('4', RIGHT, rest * 0.55)], H - th), leaf('2', ['timeline'], th)], rest), leaf('1', ['preview'], P)], H);
    } else {
      const th = clamp(H * 0.4, 240, 360);
      root = branch([branch([branch([leaf('3', LEFT, L), leaf('1', ['preview'], W - L - R), leaf('4', RIGHT, R)], H - th), leaf('2', ['timeline'], th)], W)], H);
    }
    return { grid: { root, width: W, height: H, orientation: 'HORIZONTAL' }, panels: PANELS, activeGroup: '1' };
  }
  /** 存下的布局里没有“文本”页时：加到“零件库”那一组的最后。 */
  function withText(layout) {
    try {
      if (!layout || !layout.grid) return layout;
      const leaves = [];
      const walk = (n) => { if (!n) return; if (n.type === 'leaf') leaves.push(n); else (n.data || []).forEach(walk); };
      walk(layout.grid.root);
      if (leaves.some(l => (l.data.views || []).includes('slideshow'))) return layout;
      const home = leaves.find(l => (l.data.views || []).includes('catalog')) || leaves.find(l => (l.data.views || []).includes('compositions'));
      if (!home) return layout;
      home.data.views.push('slideshow');
      layout.panels = Object.assign({}, layout.panels, { slideshow: PANELS.slideshow });
      return layout;
    } catch (e) { return layout; }
  }
  const PREF = st.id ? 'hf-studio-ui-preferences:' + st.id : null;
  const dir = st.project || '';
  const docks = () => sget('kv.docks', {});
  if (PREF && dir) {
    const prefs = sget(PREF, {});
    const last = sget('kv.lastDock', null);
    let switching = false;
    try { switching = sessionStorage.getItem('kv.switching') === '1'; sessionStorage.removeItem('kv.switching'); } catch (e) { /* */ }
    // 上次打开时用户拖过的布局，记回那个工程那种布局名下
    if (!switching && last && last.dir && prefs.dockLayout) { const d = docks(); (d[last.dir] = d[last.dir] || {})[last.mode] = prefs.dockLayout; sset('kv.docks', d); }
    const modes = sget('kv.layoutMode', {});
    const mode = modes[dir] || ((st.height || 0) > (st.width || 1) ? 'tall' : 'std');
    const saved = (docks()[dir] || {})[mode];
    prefs.dockLayout = withText(saved) || preset(mode);
    sset(PREF, prefs);
    sset('kv.lastDock', { dir, mode });
    KV.layout = mode;
  }
  /** 换布局：先把现在的样子记下，再写入新布局，刷新页面。reset=true 时丢掉记下的样子，回到预设。 */
  KV.setLayout = (mode, reset) => {
    if (!PREF || !dir) return;
    const prefs = sget(PREF, {});
    const d = docks(); d[dir] = d[dir] || {};
    if (prefs.dockLayout && KV.layout) d[dir][KV.layout] = prefs.dockLayout;
    if (reset) delete d[dir][mode];
    sset('kv.docks', d);
    const modes = sget('kv.layoutMode', {}); modes[dir] = mode; sset('kv.layoutMode', modes);
    prefs.dockLayout = withText(d[dir][mode]) || preset(mode);
    sset(PREF, prefs);
    sset('kv.lastDock', { dir, mode });
    try { sessionStorage.setItem('kv.switching', '1'); } catch (e) { /* */ }
    location.reload();
  };
  // “窗口 → 恢复默认布局”：回到我们的预设（不带“代码”页），而不是引擎自己的默认
  document.addEventListener('click', (e) => {
    const item = e.target.closest && e.target.closest('[role=menuitem]');
    if (!item || !/^(恢复默认布局|Reset layout)$/.test((item.textContent || '').trim()) || !KV.layout) return;
    e.preventDefault(); e.stopPropagation();
    KV.setLayout(KV.layout, true);
  }, true);

  // ---------- 2. 汉化 ----------
  let dict = {};
  try {
    const x = new XMLHttpRequest();
    x.open('GET', '/kv/zh.json', false);
    x.send();
    if (x.status === 200) dict = JSON.parse(x.responseText);
  } catch (e) { /* 没有对照表就保持英文 */ }
  // Kvideo 自己补的译文（动画面板等），盖过 zh.json 里没有或译错的
  try {
    const x = new XMLHttpRequest();
    x.open('GET', '/kv/zh-kv.json', false);
    x.send();
    if (x.status === 200) { const kv = JSON.parse(x.responseText); delete kv._说明; Object.assign(dict, kv); }
  } catch (e) { /* */ }
  // 带变量的句子（如 "{count} clips"）变成正则
  const patterns = [];
  const NUM = /^(count|n|num|number|total|seconds|secs|ms|minutes|percent|value|index|current|added|failed|uploaded|size|width|height|frame|frames|fps|duration|time|start|end)$/i;
  for (const [k, v] of Object.entries(dict)) {
    if (!k.includes('{')) continue;
    // 去掉变量后至少要有一个 4 个字母以上的词，否则规则太宽（如 "{n}s"、"{a} {b}"）会误伤
    if (!/[A-Za-z]{4,}/.test(k.replace(/\{\w+\}/g, ''))) continue;
    const names = [];
    let src = '';
    k.split(/(\{\w+\})/).forEach(part => {
      const m = /^\{(\w+)\}$/.exec(part);
      if (m) { names.push(m[1]); src += NUM.test(m[1]) ? '([\\d.,:]+)' : '(.+?)'; }
      else src += part.replace(/[.*+?^$()|[\]\\{}]/g, '\\$&');
    });
    try { patterns.push({ re: new RegExp('^' + src + '$'), names, out: v }); } catch (e) { /* 跳过 */ }
  }
  const extra = {
    'Capture': '截取', 'Inspector': '检查器', 'Window': '窗口', 'Catalog': '零件库', 'Blur': '模糊', 'Slideshow': '文本',
    'Root': '根合成', 'Fit': '适应', 'Too loud': '太响', 'Drop media here': '把素材拖到这里',
  };
  Object.assign(dict, extra);
  const seen = new Set();
  KV.missing = seen; // 调试：没翻到的英文
  // 动画面板里那句自动生成的说明（Starting at 2s, over 0.5s, #x enters from opacity to 0% using a power3.out curve.），拆开逐段翻
  const lower = {};
  for (const [k, v] of Object.entries(dict)) if (typeof v === 'string') lower[k.toLowerCase()] = v;
  const word = (w) => lower[w.trim().toLowerCase()] || w.trim();
  const props = (list) => list.split(', ').map(x => { const m = /^(.+?) to (.+)$/.exec(x) || /^(.+?) (-?[\d.]+\S*)$/.exec(x); return m ? `${word(m[1])} ${m[2]}` : word(x); }).join('、');
  function animSentence(t) {
    let m;
    if ((m = /^Starting at ([\d.]+)s, over ([\d.]+)s, (\S+) enters from (.+) using an? (.+) curve\.$/.exec(t))) return `从 ${m[1]} 秒开始，用 ${m[2]} 秒，${m[3]} 从「${props(m[4])}」变回原样，速度曲线：${word(m[5])}。`;
    if ((m = /^Starting at ([\d.]+)s, over ([\d.]+)s, (\S+) animates from \[(.*)\] to \[(.*)\] using an? (.+) curve\.$/.exec(t))) return `从 ${m[1]} 秒开始，用 ${m[2]} 秒，${m[3]} 从「${props(m[4])}」变到「${props(m[5])}」，速度曲线：${word(m[6])}。`;
    if ((m = /^Starting at ([\d.]+)s, over ([\d.]+)s, animate (\S+)'s (.+) using an? (.+) curve\.$/.exec(t))) return `从 ${m[1]} 秒开始，用 ${m[2]} 秒，${m[3]} 变到「${props(m[4])}」，速度曲线：${word(m[5])}。`;
    if ((m = /^At ([\d.]+)s, instantly set (\S+)'s (.+)\.$/.exec(t))) return `在 ${m[1]} 秒，${m[2]} 瞬间变成「${props(m[3])}」。`;
    if ((m = /^Starting at ([\d.]+)s, over ([\d.]+)s, animate (\S+)'s (.+) through (\d+) keyframes?(.*)\.$/.exec(t))) return `从 ${m[1]} 秒开始，用 ${m[2]} 秒，${m[3]} 的${m[4].split(', ').map(word).join('、')}经过 ${m[5]} 个关键帧变化。`;
    return undefined;
  }
  function tr(text) {
    const t = text.trim();
    if (!t || !/[A-Za-z]/.test(t) || /[\u3400-\u9fff]/.test(t)) return null; // 已经有中文的不再动（避免反复套规则）
    let out = dict[t];
    if (out === undefined) out = animSentence(t);
    if (out === undefined) {
      for (const p of patterns) {
        const m = p.re.exec(t);
        if (m) { out = p.out.replace(/\{(\w+)\}/g, (_, n) => { const i = p.names.indexOf(n); return i >= 0 ? m[i + 1] : ''; }); break; }
      }
    }
    if (out === undefined) { if (t.length < 80) seen.add(t); return null; }
    return text.replace(t, out);
  }
  const SKIP = 'script,style,textarea,input,code,pre,.cm-editor,.monaco-editor,[contenteditable="true"],#kv-panel,#kv-drawer,#kv-brand,#kv-layout,[data-kv-keep]';
  const ATTRS = ['title', 'aria-label', 'placeholder'];
  function translateNode(n) {
    if (n.nodeType === 3) {
      const p = n.parentElement;
      if (!p || p.closest(SKIP)) return;
      const raw = n.nodeValue.trim();
      if (HIDE.has(raw)) { hideBox(p, raw); return; }
      const v = tr(n.nodeValue);
      if (v !== null && v !== n.nodeValue) n.nodeValue = v;
    } else if (n.nodeType === 1) {
      if (n.closest(SKIP)) return;
      for (const a of ATTRS) {
        const old = n.getAttribute(a);
        if (old) { const v = tr(old); if (v !== null && v !== old) n.setAttribute(a, v); }
      }
      const w = document.createTreeWalker(n, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
      let x;
      while ((x = w.nextNode())) {
        if (x.nodeType === 3) translateNode(x);
        else if (x.closest(SKIP)) continue;
        else for (const a of ATTRS) { const old = x.getAttribute(a); if (old) { const v = tr(old); if (v !== null && v !== old) x.setAttribute(a, v); } }
      }
    }
  }

  // ---------- 3. 隐藏推广 ----------
  const HIDE_TEXT = ['Install the desktop app', 'Describe a change to the agent', 'Record a gesture', 'Sign in', 'Upgrade', 'Get credits', 'Get the free HyperFrames desktop app'];
  const HIDE = new Set(HIDE_TEXT.concat(HIDE_TEXT.map(t => dict[t]).filter(Boolean)));
  function hidePromos(root) {
    const els = [...root.querySelectorAll('button, a')];
    if (root.matches && root.matches('button, a')) els.push(root);
    for (const b of els) {
      const t = (b.textContent || '').trim();
      if (HIDE_TEXT.some(h => t.startsWith(h)) || /desktop app|hyperframes\.studio|heygen\.com/i.test(b.getAttribute('href') || '')) b.style.display = 'none';
    }
  }

  /** 藏掉一个入口：往上找到只装着这条文字（加快捷键提示）的那一格，整格藏掉，不留空框。 */
  function hideBox(el, raw) {
    let box = el.closest('button,a,[role=button],[role=menuitem]') || el;
    for (let i = 0; i < 4 && box.parentElement && box.parentElement !== document.body; i++) {
      const up = box.parentElement;
      if ((up.textContent || '').trim().length > raw.length + 6) break;
      box = up;
    }
    box.style.display = 'none';
  }
  function sweep(root) { if (root.nodeType === 1) hidePromos(root); translateNode(root); }
  const queue = new Set();
  let scheduled = false;
  const flush = () => { scheduled = false; for (const n of queue) if (n.isConnected) sweep(n); queue.clear(); };
  const obs = new MutationObserver(list => {
    for (const m of list) {
      if (m.type === 'characterData') queue.add(m.target);
      else if (m.type === 'attributes') queue.add(m.target);
      else for (const n of m.addedNodes) queue.add(n);
    }
    if (!scheduled) { scheduled = true; requestAnimationFrame(flush); }
  });
  function start() {
    document.documentElement.lang = 'zh-CN';
    sweep(document.body);
    obs.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
    for (const src of ['/kv/shell.js', '/kv/panel.js', '/kv/text.js']) {
      const s = document.createElement('script');
      s.type = 'module';
      s.src = src;
      document.head.appendChild(s);
    }
  }
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
})();
