/* kv-motion：Kvideo 动作库（底座）。和风格无关：只管“怎么动”，颜色字体由风格包或配方决定。
 *
 * 用法（在场景脚本里，GSAP 之后加载；index.html 的 <head> 里 <script src="assets/kv-motion.js">）：
 *   const tl = gsap.timeline({ paused: true });
 *   const M = KV.motion(tl, { bpm: 120, offset: 0, root });      // root = 场景根元素（取宽高、帧率）
 *   M.enter('#title', M.beat(1), 'settle');                       // 第 1 拍落定
 *   M.enter(M.chars('#line'), M.beat(2), 'rise');                 // 逐字从下升起，自动错峰
 *   const cam = M.camera('#stage');  cam.frame(M.beat(4), [x, y, w, h]);   // 推近到区域
 *   M.cross('#sceneA', '#sceneB', M.beat(8), 'iris', { at: [960, 540] });  // 两层之间转场
 *   window.__timelines['<id>'] = tl;
 *
 * 规矩都做在里面（见 docs/创作原则.md 第 2 节、HyperFrames motion.md）：
 *   - 起始状态一律先 gsap.set、动画 immediateRender:false：后出场的东西不会在第一帧露出来；
 *   - 缓动按角色：到达用长尾 expo/power4.out，镜头两头缓 power2/3.inOut，离开加速 power3.in；没有匀速起停；
 *   - 离开比进来短 40–50%；多个元素自动错峰（字 1–2 帧、词 0.08 秒、条目 0.06 秒）；
 *   - 故意匀速的（慢漂、播放头）标 data:'constant'，草稿体检认得。
 * 不想用的地方直接写 GSAP 也行，草稿体检对两种写法一视同仁。
 */
(function (root) {
  'use strict';
  const g = () => root.gsap;
  const arr = (t) => (typeof t === 'string' ? Array.from(document.querySelectorAll(t)) : Array.isArray(t) ? t : (t && t.length !== undefined && !t.nodeType ? Array.from(t) : [t])).filter(Boolean);

  // 入场：起始状态、终点、时长、缓动、默认错峰。数值取自实测的官方 launch 片。
  const ENTER = {
    settle: { from: { scale: 1.1, filter: 'blur(10px)', opacity: 0 }, to: { scale: 1, filter: 'blur(0px)', opacity: 1 }, dur: 0.24, ease: 'expo.out', each: 0.05 },
    rise:   { from: { yPercent: 108 }, to: { yPercent: 0 }, dur: 0.36, ease: 'expo.out', each: 0.04 },
    blur:   { from: { filter: 'blur(8px)', opacity: 0 }, to: { filter: 'blur(0px)', opacity: 1 }, dur: 0.16, ease: 'power2.out', each: 0.035 },
    slam:   { from: { scale: 1.45, opacity: 0 }, to: { scale: 1, opacity: 1 }, dur: 0.18, ease: 'power4.out', each: 0.06 },
    wipe:   { from: { clipPath: 'inset(0% 100% 0% 0%)' }, to: { clipPath: 'inset(0% 0% 0% 0%)' }, dur: 0.5, ease: 'power3.out', each: 0.08 },
    pop:    { from: { scale: 0.6, opacity: 0 }, to: { scale: 1, opacity: 1 }, dur: 0.32, ease: 'back.out(1.6)', each: 0.06 },
    slide:  { from: { y: 36, opacity: 0 }, to: { y: 0, opacity: 1 }, dur: 0.42, ease: 'expo.out', each: 0.06 },
    fade:   { from: { opacity: 0 }, to: { opacity: 1 }, dur: 0.3, ease: 'power2.out', each: 0.06 },
  };
  const EXIT = {
    blur:  { to: { filter: 'blur(10px)', opacity: 0 }, dur: 0.16, ease: 'power2.in' },
    fly:   { to: { x: -260, filter: 'blur(14px)', opacity: 0 }, dur: 0.3, ease: 'power3.in' },
    drop:  { to: { yPercent: 108 }, dur: 0.24, ease: 'power3.in' },
    wipe:  { to: { clipPath: 'inset(0% 0% 0% 100%)' }, dur: 0.3, ease: 'power3.in' },
    fade:  { to: { opacity: 0 }, dur: 0.2, ease: 'power2.in' },
    scale: { to: { scale: 0.9, opacity: 0 }, dur: 0.2, ease: 'power3.in' },
  };

  function motion(tl, o = {}) {
    const rootEl = typeof o.root === 'string' ? document.querySelector(o.root) : o.root;
    const W = o.width || +(rootEl && rootEl.getAttribute('data-width')) || 1920;
    const H = o.height || +(rootEl && rootEl.getAttribute('data-height')) || 1080;
    const fps = o.fps || +(document.querySelector('[data-fps]') || { getAttribute: () => 30 }).getAttribute('data-fps') || 30;
    const spb = 60 / (o.bpm || 120), off = o.offset || 0;
    const G = g();
    const setFrom = (els, from) => G.set(els, from);
    const M = { W, H, fps, tl };

    // ───────── 节拍 ─────────
    M.beat = (n) => off + n * spb;                       // 第 n 拍（可以是小数）在场景里的秒数
    M.bar = (n, perBar = 4) => M.beat(n * perBar);
    M.snap = (t) => off + Math.round((t - off) / spb) * spb;   // 吸到最近的拍
    M.hit = (t, lead = 2) => t - lead / fps;             // 动作要“落”在拍上：提前 1–2 帧起步
    /** 一句话至少停多久：0.5 秒 + 每个词 0.3 秒（中文约 2 字一词）；片尾最后一句至少 2 秒。 */
    M.hold = (text, last = false) => { const s = String(text || ''); const zh = (s.match(/[一-鿿]/g) || []).length; const en = (s.replace(/[一-鿿]/g, ' ').match(/\S+/g) || []).length; const h = 0.5 + 0.3 * (zh / 2 + en); return last ? Math.max(2, h) : h; };

    // ───────── 文字拆分 ─────────
    /** 拆成一个个字（返回字的 span）。mask:true 时每个字外面包一层裁切，配合 'rise' 从下面升起。 */
    M.chars = (sel, { mask = false } = {}) => {
      const out = [];
      arr(sel).forEach((el) => {
        const txt = el.textContent; el.textContent = '';
        for (const c of txt) {
          const s = document.createElement('span'); s.textContent = c; s.style.display = 'inline-block'; if (c === ' ') s.style.whiteSpace = 'pre';
          if (mask) { const m = document.createElement('span'); m.style.cssText = 'display:inline-block;overflow:hidden;vertical-align:top;padding:.08em 0 .04em;margin:-.08em 0 -.04em'; m.appendChild(s); el.appendChild(m); }
          else el.appendChild(s);
          out.push(s);
        }
      });
      return out;
    };
    M.words = (sel) => {
      const out = [];
      arr(sel).forEach((el) => {
        const parts = el.textContent.split(/(\s+)/); el.textContent = '';
        parts.forEach((p) => { if (!p) return; const s = document.createElement('span'); s.textContent = p; s.style.display = 'inline-block'; if (/^\s+$/.test(p)) s.style.whiteSpace = 'pre'; el.appendChild(s); if (!/^\s+$/.test(p)) out.push(s); });
      });
      return out;
    };

    // ───────── 入场 / 出场 ─────────
    /** 入场：t 秒开始；kind 见 ENTER。多个元素自动错峰（opts.each 改间隔，0 = 一起，但不建议）。 */
    M.enter = (sel, t, kind = 'settle', opts = {}) => {
      const els = arr(sel); if (!els.length) return M;
      const k = ENTER[kind] || ENTER.settle;
      const from = Object.assign({}, k.from, opts.from), to = Object.assign({}, k.to, opts.to);
      setFrom(els, from);
      const each = opts.each !== undefined ? opts.each : (els.length > 1 ? k.each : 0);
      tl.fromTo(els, from, Object.assign({}, to, { duration: opts.dur || k.dur, ease: opts.ease || k.ease, stagger: each ? { each } : 0, immediateRender: false }), t);
      return M;
    };
    /** 出场：比入场短；kind 见 EXIT。 */
    M.exit = (sel, t, kind = 'blur', opts = {}) => {
      const els = arr(sel); if (!els.length) return M;
      const k = EXIT[kind] || EXIT.blur;
      const to = Object.assign({}, k.to, opts.to);
      tl.to(els, Object.assign({}, to, { duration: opts.dur || k.dur, ease: opts.ease || k.ease, stagger: els.length > 1 ? (opts.each || 0.03) : 0 }), t);
      return M;
    };
    /** 只在 [t0, t1) 里可见（默认隐藏，到点出现、到点消失；不做动画）。 */
    M.show = (sel, t0, t1) => { const els = arr(sel); G.set(els, { opacity: 0 }); tl.set(els, { opacity: 1 }, t0); if (t1 !== undefined) tl.set(els, { opacity: 0 }, t1); return M; };

    // ───────── 文字小动作 ─────────
    /** 打字：逐字出现，每秒 cps 个字；返回打完的时刻。 */
    M.type = (sel, t, { cps = 18 } = {}) => {
      const cs = M.chars(sel); G.set(cs, { opacity: 0 });
      cs.forEach((c, i) => tl.set(c, { opacity: 1 }, t + i / cps));
      return t + cs.length / cps;
    };
    /** 数字滚动：从 from 滚到 to（1.2–1.6 秒最好），落在 t+dur；逐帧写文字，确定性。 */
    M.count = (sel, t, dur, from, to, { decimals = 0, sep = ',', prefix = '', suffix = '', ease = 'power3.out' } = {}) => {
      const els = arr(sel); const fmt = (v) => prefix + v.toFixed(decimals).replace(/\B(?=(\d{3})+(?!\d))/g, sep) + suffix;
      const E = G.parseEase(ease);
      els.forEach((el) => { el.textContent = fmt(from); const n = Math.max(2, Math.round(dur * fps)); for (let i = 0; i <= n; i++) tl.set(el, { textContent: fmt(from + (to - from) * E(i / n)) }, t + (dur * i) / n); });
      return M;
    };
    /** 荧光笔：在文字下面刷一道色带（从左往右 0.3 秒）。color 默认取 CSS 变量 --kv-accent。 */
    M.marker = (sel, t, { color = 'var(--kv-accent, #FFD84D)', height = 0.42, dur = 0.3 } = {}) => {
      arr(sel).forEach((el) => {
        if (getComputedStyle(el).position === 'static') el.style.position = 'relative';
        const b = document.createElement('span');
        b.style.cssText = `position:absolute;left:-0.08em;right:-0.08em;bottom:0.02em;height:${height}em;background:${color};z-index:-1;transform-origin:0 50%;border-radius:0.08em`;
        el.style.isolation = 'isolate'; el.appendChild(b);
        G.set(b, { scaleX: 0 }); tl.fromTo(b, { scaleX: 0 }, { scaleX: 1, duration: dur, ease: 'power2.inOut', immediateRender: false }, t);
      });
      return M;
    };

    // ───────── 镜头 ─────────
    /** 镜头：el 是装着整个画面的一层（transform-origin 会设成左上角）。状态 {x, y, scale}。 */
    M.camera = (sel, init = { x: 0, y: 0, scale: 1 }) => {
      const el = arr(sel)[0]; el.style.transformOrigin = '0 0';
      let cur = Object.assign({}, init); G.set(el, cur);
      const cam = {
        state: () => Object.assign({}, cur),
        /** 让区域 rect=[x,y,w,h]（画面坐标，镜头不动时）填满画面，留 margin。 */
        framing: (rect, margin = 0.06) => { const [rx, ry, rw, rh] = rect; const s = Math.min(W * (1 - 2 * margin) / rw, H * (1 - 2 * margin) / rh); return { x: W / 2 - (rx + rw / 2) * s, y: H / 2 - (ry + rh / 2) * s, scale: s }; },
        /** 两头缓地移到 state（0.6–0.9 秒最好）。 */
        to: (t, state, dur = 0.75, ease = 'power3.inOut') => { tl.to(el, Object.assign({}, state, { duration: dur, ease }), t); cur = Object.assign({}, cur, state); return cam; },
        frame: (t, rect, opts = {}) => cam.to(t, cam.framing(rect, opts.margin), opts.dur || 0.75, opts.ease),
        /** 拍点上猛推：先跳到稍大，0.22 秒落定到 state（用在卡点）。 */
        punch: (t, state, overshoot = 1.05) => { const s0 = Object.assign({}, state, { scale: state.scale * overshoot, x: W / 2 - (W / 2 - state.x) * overshoot, y: H / 2 - (H / 2 - state.y) * overshoot }); tl.set(el, s0, t); tl.to(el, Object.assign({}, state, { duration: 0.22, ease: 'expo.out' }), t); cur = Object.assign({}, state); return cam; },
        /** 拉远到全景。 */
        wide: (t, dur = 0.8) => cam.to(t, { x: 0, y: 0, scale: 1 }, dur),
      };
      return cam;
    };
    /** 慢漂：背景或整层在 [t, t+dur] 匀速移动（3–10% 的量），让画面“一直在走”。用在镜头外面的一层，别和 camera 是同一个元素。 */
    M.drift = (sel, t, dur, { x = 0, y = 0, scale = 1.04 } = {}) => { const els = arr(sel); tl.fromTo(els, { x: 0, y: 0, scale: 1 }, { x, y, scale, duration: dur, ease: 'none', immediateRender: false, data: 'constant' }, t); return M; };
    /** 照片推拉：两头缓，从 from 推到 to（{scale, x, y}），时长一般 2–6 秒。 */
    M.kenburns = (sel, t, dur, from = { scale: 1 }, to = { scale: 1.08 }) => { const els = arr(sel); G.set(els, from); tl.fromTo(els, from, Object.assign({}, to, { duration: dur, ease: 'sine.inOut', immediateRender: false }), t); return M; };

    // ───────── 两层之间的转场 ─────────
    /** 从 a 层转到 b 层，t 开始，叠在一起 dur 秒（a 被 b 一点点“吃掉”，中间不出空帧）。
     *  kind: iris（从一点圆形展开，at:[x,y]）、wipe（划过，dir:'left|right|up|down'）、zoom（扎进去：a 放大模糊、b 从稍大落定）、
     *        whip（甩：横向拖影换过去）、dip（压暗 3 帧硬切）、cut（硬切）、settle（b 稍大落定盖上来）。 */
    M.cross = (a, b, t, kind = 'iris', opts = {}) => {
      const A = arr(a), B = arr(b);
      G.set(B, { opacity: 0 }); if (kind !== 'zoom') tl.set(B, { opacity: 1 }, t);
      const dur = opts.dur || ({ iris: 0.6, wipe: 0.55, zoom: 0.6, whip: 0.32, dip: 0.1, cut: 0, settle: 0.4 })[kind] || 0.5;
      if (kind === 'iris') {
        const [cx, cy] = opts.at || [W / 2, H / 2];
        const c0 = `circle(0px at ${cx}px ${cy}px)`, c1 = `circle(${Math.hypot(W, H)}px at ${cx}px ${cy}px)`;
        G.set(B, { clipPath: c0 }); tl.fromTo(B, { clipPath: c0 }, { clipPath: c1, duration: dur, ease: 'power2.inOut', immediateRender: false }, t);
      } else if (kind === 'wipe') {
        const d = opts.dir || 'left';
        const st = { left: 'inset(0% 0% 0% 100%)', right: 'inset(0% 100% 0% 0%)', up: 'inset(100% 0% 0% 0%)', down: 'inset(0% 0% 100% 0%)' }[d];
        G.set(B, { clipPath: st }); tl.fromTo(B, { clipPath: st }, { clipPath: 'inset(0% 0% 0% 0%)', duration: dur, ease: 'power3.inOut', immediateRender: false }, t);
        tl.to(A, { x: (d === 'left' ? -1 : d === 'right' ? 1 : 0) * W * 0.12, y: (d === 'up' ? -1 : d === 'down' ? 1 : 0) * H * 0.12, duration: dur, ease: 'power3.inOut' }, t);
      } else if (kind === 'zoom') {
        const [cx, cy] = opts.at || [W / 2, H / 2];
        A.forEach((e) => (e.style.transformOrigin = `${cx}px ${cy}px`));
        tl.to(A, { scale: opts.amount || 2.4, filter: 'blur(14px)', opacity: 0, duration: dur, ease: 'power3.in' }, t);
        G.set(B, { scale: 1.18, filter: 'blur(10px)' });
        tl.fromTo(B, { scale: 1.18, filter: 'blur(10px)' }, { scale: 1, filter: 'blur(0px)', duration: dur * 0.75, ease: 'expo.out', immediateRender: false }, t + dur * 0.3);
        G.set(B, { opacity: 0 }); tl.fromTo(B, { opacity: 0 }, { opacity: 1, duration: dur * 0.35, ease: 'power2.out', immediateRender: false }, t + dur * 0.3);
      } else if (kind === 'whip') {
        const sgn = opts.dir === 'right' ? 1 : -1;
        tl.to(A, { x: sgn * W * 0.5, filter: 'blur(18px)', opacity: 0, duration: dur, ease: 'power3.in' }, t);
        G.set(B, { x: -sgn * W * 0.5, filter: 'blur(18px)' });
        tl.fromTo(B, { x: -sgn * W * 0.5, filter: 'blur(18px)' }, { x: 0, filter: 'blur(0px)', duration: dur * 1.2, ease: 'expo.out', immediateRender: false }, t + dur * 0.45);
      } else if (kind === 'dip') {
        tl.to(A, { filter: 'brightness(0.6)', duration: 3 / fps, ease: 'power1.in' }, t - 3 / fps);
      } else if (kind === 'settle') {
        G.set(B, { scale: 1.06, filter: 'blur(8px)' });
        tl.fromTo(B, { scale: 1.06, filter: 'blur(8px)' }, { scale: 1, filter: 'blur(0px)', duration: dur, ease: 'expo.out', immediateRender: false }, t);
      }
      tl.set(A, { opacity: 0 }, t + Math.max(dur, 1 / fps));
      return M;
    };

    // ───────── 标注 ─────────
    /** 标注：在 container 里（和被标的东西同一层，镜头推拉时一起走）点一个点、拉一根线、出一个名签。
     *  at:[x,y] 被标的位置；to:[dx,dy] 名签相对偏移；label 文字。样式用 CSS 变量 --kv-accent / --kv-ink / --kv-paper。 */
    M.callout = (container, t, { at, to = [140, -90], label = '', size = 34 } = {}) => {
      const c = arr(container)[0]; const [x, y] = at, [dx, dy] = to;
      const len = Math.hypot(dx, dy), ang = Math.atan2(dy, dx) * 180 / Math.PI;
      const dot = document.createElement('div'); dot.style.cssText = `position:absolute;left:${x - 9}px;top:${y - 9}px;width:18px;height:18px;border-radius:50%;background:var(--kv-accent,#FF5A1F);box-shadow:0 0 0 6px rgba(255,255,255,.55)`;
      const line = document.createElement('div'); line.style.cssText = `position:absolute;left:${x}px;top:${y - 1.5}px;width:${len}px;height:3px;background:var(--kv-accent,#FF5A1F);transform-origin:0 50%;transform:rotate(${ang}deg)`;
      const tag = document.createElement('div');
      tag.style.cssText = `position:absolute;left:${x + dx}px;top:${y + dy}px;transform:translate(${dx >= 0 ? '0' : '-100%'},-50%);padding:.25em .6em;font-size:${size}px;line-height:1.2;white-space:nowrap;background:var(--kv-paper,#fff);color:var(--kv-ink,#111);border-radius:.3em;box-shadow:0 8px 24px rgba(0,0,0,.18);font-family:var(--kv-font,'KVBold'),sans-serif`;
      tag.textContent = label;
      c.appendChild(line); c.appendChild(dot); c.appendChild(tag);
      G.set(dot, { scale: 0 }); tl.fromTo(dot, { scale: 0 }, { scale: 1, duration: 0.28, ease: 'back.out(2)', immediateRender: false }, t);
      G.set(line, { scaleX: 0, rotation: ang }); tl.fromTo(line, { scaleX: 0, rotation: ang }, { scaleX: 1, rotation: ang, duration: 0.3, ease: 'power3.out', immediateRender: false }, t + 0.1);
      G.set(tag, { clipPath: dx >= 0 ? 'inset(0% 100% 0% 0%)' : 'inset(0% 0% 0% 100%)' });
      tl.fromTo(tag, { clipPath: dx >= 0 ? 'inset(0% 100% 0% 0%)' : 'inset(0% 0% 0% 100%)' }, { clipPath: 'inset(0% 0% 0% 0%)', duration: 0.36, ease: 'power3.out', immediateRender: false }, t + 0.3);
      return { dot, line, tag };
    };

    /** 建完时间线后调用：走一遍首尾，让所有起始状态生效（避免在剪辑台里往回跳时露出后面的东西）。 */
    M.done = (id) => { tl.progress(1, true).progress(0, true); if (id) root.__timelines[id] = tl; return tl; };
    return M;
  }

  root.KV = Object.assign(root.KV || {}, { motion, ENTER, EXIT, version: '0.1' });
})(typeof window !== 'undefined' ? window : globalThis);
