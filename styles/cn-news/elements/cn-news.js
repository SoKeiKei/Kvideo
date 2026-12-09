/* cn-news 热点资讯解读默认风格包 · 动效组件（HyperFrames / GSAP 3）
 *
 * 全部是“往一条暂停的 GSAP 时间线上加动画”的函数：CNW.xxx(tl, 元素, 时间, 参数)。
 * 时间是这条时间线自己的秒数（场景内时间）。不用 Date.now、不用定时器、随机数都带种子，
 * 任何一帧单独 seek 出来都一样。参数和用法见 elements/README.md。
 *
 * 动作气质：快进、准停、不回弹（expo/power 曲线，不用 back/elastic）；“揭开”靠色块盖住再抽走，不靠缩放蹦出来。
 */
(function (root) {
  'use strict';
  var NR = { immediateRender: false };
  function q(el, scope) { return typeof el === 'string' ? (scope || document).querySelector(el) : el; }
  function qa(sel, scope) { return Array.prototype.slice.call((scope || document).querySelectorAll(sel)); }
  function ex(a, b) { var o = {}, k; for (k in a) o[k] = a[k]; for (k in b || {}) o[k] = b[k]; return o; }
  /* 入场动画：0 秒先摆到起始姿态（否则父元素已显示、子元素还没轮到时会提前露出来），t 时刻再动。 */
  function from(tl, el, a, b, t) { tl.set(el, a, 0); return tl.fromTo(el, a, ex(b, NR), t); }
  /* 出场前隐藏：0 秒设透明，t 时刻显现。HTML 里不用写初始隐藏，也不要写 transform。 */
  function hideUntil(tl, el, t) { tl.set(el, { opacity: 0 }, 0); tl.set(el, { opacity: 1 }, t); }
  function rand(seed) {
    var s = (seed >>> 0) || 1;
    return function () { s += 0x6D2B79F5; var t = s; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }
  /* 版式常量（1080×1920）：人物镜头里名条放在下巴下 nameGap，字幕再在名条下面；没有人脸时名条 nameTop、字幕 capTop。
   * platformTop 是平台底部文案区的大致起点——只是发布前要看一眼的提醒，不是硬限制，不能为它把头或脸裁掉。 */
  var SAFE = { nameTop: 1110, nameGap: 30, nameH: 90, capTop: 1236, capH: 92, capEnH: 52, platformTop: 1330 };
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  /* 闪烁：t0–t1 之间每 period 秒亮灭一次（直播点、光标）。 */
  function blink(tl, el, t0, t1, period, low) {
    var k = t0, on = false;
    while (k < t1 - 0.01) { tl.set(el, { opacity: on ? 1 : (low == null ? 0.15 : low) }, k); on = !on; k += period / 2; }
    tl.set(el, { opacity: 1 }, Math.max(t0, t1 - 0.01));
  }

  /* 色块揭字：一块色块从左盖满（0.16s）→ 字出现、色块从右抽走（0.22s）。line 里要有一个 <span>（字）。
   * 返回字完全露出的时间。新闻包装最常见的“揭开”，比弹出克制、比淡入有力。 */
  function coverReveal(tl, line, t, o) {
    o = ex({ inDur: 0.16, outDur: 0.22 }, o);
    var cover = q('.cnw-cover', line);
    if (!cover) { cover = document.createElement('i'); cover.className = 'cnw-cover'; line.appendChild(cover); }
    var txt = line.firstElementChild && line.firstElementChild !== cover ? line.firstElementChild : null;
    if (txt) { tl.set(txt, { opacity: 0 }, 0); tl.set(txt, { opacity: 1 }, t + o.inDur); }
    tl.set(cover, { transformOrigin: '0% 50%', scaleX: 0 }, 0);
    tl.to(cover, { scaleX: 1, duration: o.inDur, ease: 'power3.in' }, t);
    tl.set(cover, { transformOrigin: '100% 50%' }, t + o.inDur);
    tl.to(cover, { scaleX: 0, duration: o.outDur, ease: 'expo.out' }, t + o.inDur);
    return t + o.inDur + o.outDur;
  }

  /* ---------- 镜头运动 ---------- */

  /** 慢推 / 慢移（Ken Burns）：t0–t1 从 from 推到 to 倍，可带位移。静止图、B-roll、截图都用它，保证画面一直在动。 */
  function drift(tl, el, t0, t1, o) {
    o = ex({ from: 1.0, to: 1.08, x: 0, y: 0, origin: '50% 50%' }, o);
    tl.set(el, { transformOrigin: o.origin }, t0);
    from(tl, el, { scale: o.from, x: 0, y: 0 }, { scale: o.to, x: o.x, y: o.y, duration: t1 - t0, ease: 'none' }, t0);
  }
  /** 轻震：数据落地、结论砸下时用，幅度比营销口播小（默认 6px）。 */
  function shake(tl, el, t, o) {
    o = ex({ dur: 0.18, amp: 6, steps: 5, seed: 7 }, o);
    var r = rand(o.seed), dt = o.dur / o.steps, i, k;
    for (i = 0; i < o.steps; i++) { k = 1 - i / o.steps; tl.to(el, { x: (r() * 2 - 1) * o.amp * k, y: (r() * 2 - 1) * o.amp * k, duration: dt, ease: 'none' }, t + i * dt); }
    tl.to(el, { x: 0, y: 0, duration: dt, ease: 'power2.out' }, t + o.dur);
  }
  /** 编辑部底一直在动：网格缓慢上移、扫光从上往下扫（每 period 秒一次）。 */
  function desk(tl, el, t0, t1, o) {
    el = q(el); o = ex({ gridSpeed: 24, sweepPeriod: 2.4 }, o);
    var g = q('.cnw-grid', el), s = q('.cnw-sweep', el), d = t1 - t0;
    if (g) from(tl, g, { y: 0 }, { y: -o.gridSpeed * d, duration: d, ease: 'none' }, t0);
    if (s) { var k = t0; while (k < t1 - 0.05) { var dd = Math.min(o.sweepPeriod, t1 - k); from(tl, s, { y: -300 }, { y: 1920, duration: dd, ease: 'none' }, k); k += o.sweepPeriod; } }
  }

  /* ---------- 顶部频道条 ---------- */

  /** 频道条：红标签切入、时钟逐秒走、快讯文字一直向左滚、直播点闪。t1 = 片尾（最后一帧也在动）。
   *  时钟：opts.clock = [时, 分, 秒] 起点，片中每过 1 秒走 1 秒。 */
  function band(tl, el, t0, t1, o) {
    el = q(el); o = ex({ clock: null, speed: 120, blink: 1.0 }, o);
    var tag = q('.cnw-tag', el), clk = q('.cnw-clock', el), box = q('.cnw-crawl-box', el), crawl = q('.cnw-crawl', el), dot = q('.cnw-dot', el);
    if (tag) from(tl, tag, { x: -320 }, { x: 0, duration: 0.3, ease: 'expo.out' }, t0);
    if (clk) from(tl, clk, { clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)', duration: 0.28, ease: 'expo.out' }, t0 + 0.12);
    if (box) from(tl, box, { clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)', duration: 0.4, ease: 'expo.out' }, t0 + 0.2);
    if (crawl) from(tl, crawl, { x: 40 }, { x: 40 - o.speed * (t1 - t0), duration: t1 - t0, ease: 'none' }, t0);
    if (dot) blink(tl, dot, t0 + 0.3, t1, o.blink, 0.2);
    if (clk && o.clock) {
      var c = o.clock, p = { v: 0 }, base = c[0] * 3600 + c[1] * 60 + c[2];
      var fmt = function (s) { s = Math.floor(base + s); return pad(Math.floor(s / 3600) % 24) + ':' + pad(Math.floor(s / 60) % 60) + ':' + pad(s % 60); };
      clk.textContent = fmt(0);
      tl.fromTo(p, { v: 0 }, { v: t1 - t0, duration: t1 - t0, ease: 'none', immediateRender: false, onUpdate: function () { clk.textContent = fmt(p.v); } }, t0);
    }
  }

  /* ---------- 热点标题条 ---------- */

  /** 热点标题：引语（kicker）滑出 → 每行色块揭字（行间 0.12s）→ compactAt 时缩小停靠到频道条下方，全片常驻。
   *  plate = 标题底板 .cnw-head-plate（放在频道条和标题下面），停靠时一起淡入，挡住从下面推上来的内容。 */
  function headline(tl, el, t, o) {
    el = q(el); o = ex({ compactAt: null, compactScale: 0.5, compactY: -70, gap: 0.12, plate: null }, o);
    var kick = q('.cnw-kicker', el), lines = qa('.cnw-head-line', el), end = t;
    if (t > 0) hideUntil(tl, el, t);
    if (kick) from(tl, kick, { x: -60, opacity: 0 }, { x: 0, opacity: 1, duration: 0.3, ease: 'expo.out' }, t);
    lines.forEach(function (ln, i) { end = coverReveal(tl, ln, t + 0.1 + i * o.gap); });
    if (o.compactAt != null) {
      tl.to(el, { scale: o.compactScale, y: o.compactY, duration: 0.42, ease: 'expo.inOut' }, o.compactAt);
      if (kick) tl.to(kick, { opacity: 0, duration: 0.2 }, o.compactAt);   // 缩小后引语只剩 19px，读不清，收掉
      if (o.plate) from(tl, o.plate, { opacity: 0 }, { opacity: 1, duration: 0.3, ease: 'power2.out' }, o.compactAt);
    }
    return end;
  }

  /* ---------- 大数字 ---------- */

  /** 大数字：横线先画出 → 数字从 from 跑到 to（0.7s，快起慢停）→ 箭头切入 → 说明字滑出。返回数字停住的时间（放“咚”）。 */
  function big(tl, el, t, o) {
    el = q(el); o = ex({ from: 0, to: 100, dur: 0.7, decimals: 0, prefix: '' }, o);
    var num = q('.cnw-big-num', el), rule = q('.cnw-big-rule', el), arrow = q('.cnw-arrow', el), cap = q('.cnw-big-cap', el), unit = q('.cnw-big-unit', el);
    hideUntil(tl, el, t);
    if (rule) from(tl, rule, { scaleX: 0 }, { scaleX: 1, duration: 0.4, ease: 'expo.out' }, t);
    if (num) {
      var p = { v: o.from }, f = function (v) { return o.prefix + (o.decimals ? v.toFixed(o.decimals) : String(Math.round(v))); };
      num.textContent = f(o.from);
      from(tl, num, { y: 60, opacity: 0 }, { y: 0, opacity: 1, duration: 0.24, ease: 'expo.out' }, t + 0.04);
      tl.fromTo(p, { v: o.from }, { v: o.to, duration: o.dur, ease: 'expo.out', immediateRender: false, onUpdate: function () { num.textContent = f(p.v); } }, t + 0.04);
      tl.set(p, { v: o.to }, t + 0.04 + o.dur);
    }
    if (unit) from(tl, unit, { opacity: 0, x: -20 }, { opacity: 1, x: 0, duration: 0.2, ease: 'expo.out' }, t + 0.14);
    var land = t + 0.04 + o.dur * 0.55;
    if (arrow) from(tl, arrow, { y: 50, opacity: 0 }, { y: 0, opacity: 1, duration: 0.22, ease: 'expo.out' }, land);
    if (cap) from(tl, cap, { y: 24, opacity: 0 }, { y: 0, opacity: 1, duration: 0.3, ease: 'expo.out' }, land + 0.06);
    return land;
  }

  /* ---------- 画面窗 ---------- */

  /** 取景框：四个角从外向里收拢（0.3s），标签切入。示意画面、主播画面、截图都可以装进来。 */
  function frame(tl, el, t, o) {
    el = q(el); o = ex({ spread: 40 }, o);
    var cs = qa(':scope > i', el), tag = q('.cnw-frame-tag', el), media = q('.cnw-frame-media', el), s = o.spread;
    var d = [[-s, -s], [s, -s], [-s, s], [s, s]];
    hideUntil(tl, el, t);
    if (media) from(tl, media, { clipPath: 'inset(50% 0 50% 0)' }, { clipPath: 'inset(0% 0 0% 0)', duration: 0.36, ease: 'expo.out' }, t);
    cs.forEach(function (c, i) { from(tl, c, { x: d[i][0], y: d[i][1], opacity: 0 }, { x: 0, y: 0, opacity: 1, duration: 0.3, ease: 'expo.out' }, t + 0.06); });
    if (tag) from(tl, tag, { clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)', duration: 0.3, ease: 'expo.out' }, t + 0.2);
  }

  /** 主播小窗：取景框入场；out 给了就在那一刻收成一条线退场。卡片台镜头里挂在下半屏，主播一直在场。 */
  function pip(tl, el, t, o) {
    el = q(el); o = ex({ out: null }, o);
    frame(tl, el, t);
    if (o.out != null) { var m = q('.cnw-frame-media', el); tl.to(el, { opacity: 0, duration: 0.2 }, o.out); if (m) tl.to(m, { clipPath: 'inset(50% 0 50% 0)', duration: 0.2, ease: 'power3.in' }, o.out); }
  }

  /* ---------- 来源引用卡 ---------- */

  /** 来源卡：纸面从下方带倾斜立起来（0.45s）→ 报头、标题、正文依次出现 → hlAt 时荧光笔扫过 <mark>（或画出 .cnw-src-hl 框）→ 来源条切入。
   *  返回高亮扫完的时间。 */
  function source(tl, el, t, o) {
    el = q(el); o = ex({ hlAt: null, hlDur: 0.5, citeAt: null }, o);
    var paper = q('.cnw-src-paper', el) || q('.cnw-src-shot', el), parts = qa('.cnw-src-mast, .cnw-src-title, .cnw-src-body p', el);
    var marks = qa('mark', el), boxes = qa('.cnw-src-hl', el), cite = q('.cnw-src-cite', el), mk = q(':scope > .cnw-mark', el);
    hideUntil(tl, el, t);
    if (paper) from(tl, paper, { y: 160, rotationX: 24, opacity: 0 }, { y: 0, rotationX: 0, opacity: 1, duration: 0.5, ease: 'expo.out' }, t);
    parts.forEach(function (p, i) { from(tl, p, { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.24, ease: 'power3.out' }, t + 0.16 + i * 0.06); });
    var ha = o.hlAt != null ? o.hlAt : t + 0.9, per = o.hlDur / Math.max(1, marks.length + boxes.length), k = ha;
    marks.forEach(function (m) { from(tl, m, { backgroundSize: '0% 72%' }, { backgroundSize: '100% 72%', duration: per, ease: 'power1.inOut' }, k); k += per; });
    boxes.forEach(function (b) { hideUntil(tl, b, k); from(tl, b, { scaleX: 0 }, { scaleX: 1, duration: per, ease: 'expo.out' }, k); k += per; });
    var ct = o.citeAt != null ? o.citeAt : t + 0.45;
    if (cite) from(tl, cite, { clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)', duration: 0.34, ease: 'expo.out' }, ct);
    if (mk) from(tl, mk, { opacity: 0 }, { opacity: 1, duration: 0.2 }, ct + 0.1);
    return ha + o.hlDur;
  }

  /* ---------- 数据对比条 + 折线 ---------- */

  /** 柱状对比：按 data-v / data-label 生成柱子，依次长高（间隔 stagger）、数字跟着跑；
   *  有 <svg class="cnw-line"> 就在柱顶画折线；最后 .cnw-chart-note 切入。返回最后一根柱停住的时间。 */
  function chart(tl, el, t, o) {
    el = q(el); o = ex({ stagger: 0.14, dur: 0.6, max: null, decimals: 0 }, o);
    var hd = q('.cnw-chart-hd', el), plot = q('.cnw-chart-plot', el), bars = qa('.cnw-bar', el), svg = q('svg.cnw-line', el), note = q('.cnw-chart-note', el);
    var vals = bars.map(function (b) { return parseFloat(b.getAttribute('data-v')) || 0; });
    var max = o.max || Math.max.apply(null, vals) * 1.45, H = plot ? plot.clientHeight || 540 : 540;
    hideUntil(tl, el, t);
    if (hd) from(tl, hd, { x: -50, opacity: 0 }, { x: 0, opacity: 1, duration: 0.3, ease: 'expo.out' }, t);
    if (plot) from(tl, plot, { opacity: 0 }, { opacity: 1, duration: 0.3, ease: 'power2.out' }, t + 0.05);
    var pts = [], last = t;
    bars.forEach(function (b, i) {
      var v = vals[i], h = Math.round(H * v / max);
      var fill = q('.cnw-bar-fill', b) || b.appendChild(Object.assign(document.createElement('div'), { className: 'cnw-bar-fill' }));
      var val = q('.cnw-bar-val', b) || b.appendChild(Object.assign(document.createElement('div'), { className: 'cnw-bar-val' }));
      var lab = q('.cnw-bar-lab', b) || b.appendChild(Object.assign(document.createElement('div'), { className: 'cnw-bar-lab', textContent: b.getAttribute('data-label') || '' }));
      fill.style.height = h + 'px'; val.style.bottom = (h + 16) + 'px';
      var bt = t + 0.25 + i * o.stagger, p = { v: 0 }, dec = o.decimals;
      val.textContent = dec ? (0).toFixed(dec) : '0';
      from(tl, fill, { scaleY: 0 }, { scaleY: 1, duration: o.dur, ease: 'expo.out' }, bt);
      from(tl, val, { y: h, opacity: 0 }, { y: 0, opacity: 1, duration: o.dur, ease: 'expo.out' }, bt);
      tl.fromTo(p, { v: 0 }, { v: v, duration: o.dur, ease: 'expo.out', immediateRender: false, onUpdate: function () { val.textContent = dec ? p.v.toFixed(dec) : String(Math.round(p.v)); } }, bt);
      from(tl, lab, { opacity: 0 }, { opacity: 1, duration: 0.2 }, bt);
      pts.push([b.offsetLeft + b.offsetWidth / 2, H - h]);
      last = bt + o.dur;
    });
    if (svg && pts.length > 1) {
      var path = q('path', svg) || svg.appendChild(document.createElementNS('http://www.w3.org/2000/svg', 'path'));
      var d = pts.map(function (p, i) { return (i ? 'L' : 'M') + p[0] + ' ' + (p[1] - 130); }).join(' ');
      path.setAttribute('d', d);
      var len = 0; for (var i = 1; i < pts.length; i++) len += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
      len = Math.ceil(len) + 10;
      tl.set(path, { strokeDasharray: len, strokeDashoffset: len }, 0);
      // 折线跟着柱子走：每根柱子开始长 0.2s 后，线画到它的顶点
      var ls = t + 0.45, ld = (pts.length - 1) * o.stagger + 0.2;
      tl.to(path, { strokeDashoffset: 0, duration: ld, ease: 'none' }, ls);
      pts.forEach(function (p, i) {
        var c = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        c.setAttribute('cx', p[0]); c.setAttribute('cy', p[1] - 130); c.setAttribute('r', 12); svg.appendChild(c);
        tl.set(c, { opacity: 0 }, 0); tl.set(c, { opacity: 1 }, ls + ld * (i / (pts.length - 1)));
      });
    }
    if (note) from(tl, note, { clipPath: 'inset(0 0 0 100%)' }, { clipPath: 'inset(0 0 0 0%)', duration: 0.34, ease: 'expo.out' }, last - 0.1);
    return last;
  }

  /* ---------- 时间线 ---------- */

  /** 时间线：红色进度沿竖线往下走，走到哪个节点哪个节点亮（点亮 → 日期滑出 → 色块揭字）；
   *  最后一个 .now 节点外圈一直扩散到 end（不给就 2 秒）。返回最后一个节点揭完的时间。 */
  function timeline(tl, el, t, o) {
    el = q(el); o = ex({ gap: 0.5, end: null }, o);
    var hd = q('.cnw-tl-hd', el), spine = q('.cnw-tl-spine', el), fill = spine ? q('i', spine) : null, items = qa('.cnw-tl-item', el);
    hideUntil(tl, el, t);
    if (hd) from(tl, hd, { x: -50, opacity: 0 }, { x: 0, opacity: 1, duration: 0.3, ease: 'expo.out' }, t);
    if (spine) from(tl, spine, { scaleY: 0 }, { scaleY: 1, duration: 0.5, ease: 'expo.out' }, t + 0.05);
    var t0 = t + 0.2, endT = t0, n = items.length;
    if (fill) from(tl, fill, { scaleY: 0 }, { scaleY: 1, duration: o.gap * Math.max(1, n - 1) + 0.2, ease: 'none' }, t0);
    items.forEach(function (it, i) {
      var k = t0 + i * o.gap, node = q('.cnw-tl-node', it), date = q('.cnw-tl-date', it), txt = q('.cnw-tl-text', it), ring = q('.cnw-tl-ring', it);
      if (!node) { node = document.createElement('i'); node.className = 'cnw-tl-node'; it.insertBefore(node, it.firstChild); }
      from(tl, node, { scale: 0 }, { scale: 1, duration: 0.22, ease: 'expo.out' }, k);
      if (date) from(tl, date, { x: -40, opacity: 0 }, { x: 0, opacity: 1, duration: 0.26, ease: 'expo.out' }, k + 0.04);
      if (txt) endT = coverReveal(tl, txt, k + 0.1, { inDur: 0.12, outDur: 0.2 });
      if (ring) {
        var e = o.end != null ? o.end : k + 2, r = k + 0.3;
        while (r < e - 0.1) { from(tl, ring, { scale: 0.6, opacity: 0.9 }, { scale: 1.7, opacity: 0, duration: 0.8, ease: 'power2.out' }, r); r += 0.9; }
      }
    });
    return endT;
  }

  /* ---------- 人物 / 机构名条 ---------- */

  /** 名条（默认在胸口 y=1110，一行排，在字幕上面）：名字块从左切入（clip 揭开）→ 头衔红条错后 0.12s 切入；hold 秒后整条向左收回。 */
  function nameplate(tl, el, t, o) {
    el = q(el); o = ex({ hold: null, chin: null }, o);
    var k = q('.cnw-name-k', el), v = q('.cnw-name-v', el);
    // 避脸：给了 chin（这一镜下巴的 y）就把名条放到下巴下 nameGap 处（胸口）
    if (o.chin != null) el.style.top = (o.chin + SAFE.nameGap) + 'px';
    hideUntil(tl, el, t);
    if (k) from(tl, k, { clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)', duration: 0.36, ease: 'expo.out' }, t);
    if (v) from(tl, v, { clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)', duration: 0.32, ease: 'expo.out' }, t + 0.12);
    if (o.hold != null) {
      if (v) tl.to(v, { clipPath: 'inset(0 100% 0 0)', duration: 0.2, ease: 'power3.in' }, t + o.hold);
      if (k) tl.to(k, { clipPath: 'inset(0 100% 0 0)', duration: 0.22, ease: 'power3.in' }, t + o.hold + 0.06);
    }
  }

  /* ---------- 观点结论卡 ---------- */

  /** 我的看法：红标签落下 → 纸面从一条线展开（0.4s）→ 引号或主播头像窗切入 → 每行色块揭字 → em 下的荧光条画出 → 小结淡入。返回结论揭完的时间（放“咚”）。 */
  function take(tl, el, t, o) {
    el = q(el); o = ex({ gap: 0.16 }, o);
    var card = q('.cnw-take-card', el), tag = q('.cnw-take-tag', el), qm = q('.cnw-take-q', el), av = q('.cnw-take-avatar', el), lines = qa('.cnw-take-line', el), sub = q('.cnw-take-sub', el);
    hideUntil(tl, el, t);
    if (card) from(tl, card, { scaleY: 0.02, opacity: 0.6 }, { scaleY: 1, opacity: 1, duration: 0.4, ease: 'expo.out' }, t);
    if (tag) from(tl, tag, { y: -40, opacity: 0 }, { y: 0, opacity: 1, duration: 0.26, ease: 'expo.out' }, t + 0.12);
    if (qm) from(tl, qm, { x: 60, opacity: 0 }, { x: 0, opacity: 0.9, duration: 0.3, ease: 'expo.out' }, t + 0.2);
    if (av) from(tl, av, { scale: 0.3, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.34, ease: 'expo.out' }, t + 0.18);
    var end = t + 0.3;
    lines.forEach(function (ln, i) { end = coverReveal(tl, ln, t + 0.3 + i * o.gap); });
    qa('.cnw-take-line em', el).forEach(function (u) { from(tl, u, { backgroundSize: '0% 14px' }, { backgroundSize: '100% 14px', duration: 0.3, ease: 'expo.out' }, end - 0.05); });
    if (sub) from(tl, sub, { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.3, ease: 'power3.out' }, end - 0.15);
    return end;
  }

  /* ---------- 结尾 ---------- */

  /** 结尾：问句色块揭字 → 两个选项从下切入 → 评论框滑上来、光标一直闪 → 关注条亮起、直播点一直闪。end = 片尾（最后一帧还在动）。 */
  function ending(tl, el, t, o) {
    el = q(el); o = ex({ end: t + 2 }, o);
    var lines = qa('.cnw-end-line', el), opts = qa('.cnw-end-opt', el), input = q('.cnw-end-input', el), caret = q('.cnw-caret', el), fol = q('.cnw-end-follow', el);
    hideUntil(tl, el, t);
    var e = t;
    lines.forEach(function (ln, i) { e = coverReveal(tl, ln, t + i * 0.14); });
    opts.forEach(function (op, i) { from(tl, op, { y: 60, opacity: 0 }, { y: 0, opacity: 1, duration: 0.3, ease: 'expo.out' }, e - 0.1 + i * 0.08); });
    var it = e + 0.12;
    if (input) from(tl, input, { y: 80, opacity: 0 }, { y: 0, opacity: 1, duration: 0.34, ease: 'expo.out' }, it);
    if (caret) blink(tl, caret, it + 0.3, o.end, 0.6, 0);
    if (fol) {
      from(tl, fol, { clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)', duration: 0.34, ease: 'expo.out' }, it + 0.2);
      var dot = q('.cnw-dot', fol); if (dot) blink(tl, dot, it + 0.4, o.end, 0.8, 0.2);
    }
    return e;
  }

  /* ---------- 主字幕 ---------- */

  /**
   * 逐句主字幕。cues = [{text, start, end, keywords?:[词], kwStyle?:'marker'|'signal'}]（tools/episode_tracks.py 生成的 subs.js 就是这个格式）。
   * 整句 0.16s 从下 16px 滑入；关键词变荧光黄，0.1s 后下划线从左画出。不弹、不歪。
   * cue.en 给了就在中文下面加一行英文（双语字幕）；opts.faces = [{start,end,chin,name?}] 让有人脸时段的字幕落到下巴和名条下面。
   */
  function captions(tl, container, cues, o) {
    container = q(container);
    o = ex({ top: null, maxWidth: 980, size: 74, minSize: 50, idPrefix: 'cnw-cap', kwStyle: 'marker', faces: [] }, o);
    cues.forEach(function (c, i) {
      var cap = document.createElement('div'); cap.className = 'cnw-cap'; cap.id = o.idPrefix + i;
      var top = c.top != null ? c.top : o.top;
      // 避脸：这句和某段人脸镜头重叠时，字幕挪到下巴下面（有名条时再让出名条的位置）
      o.faces.forEach(function (f) {
        if (c.start < f.end && c.end > f.start) {
          var need = f.chin + SAFE.nameGap + (f.name === false ? 0 : SAFE.nameH + 24), cur = top != null ? top : SAFE.capTop;
          if (cur < need) top = need;
        }
      });
      if (top != null) cap.style.top = top + 'px';
      var line = document.createElement('span'); line.className = 'cnw-cap-line';
      var text = c.text.replace(/[，。、！？；：,.!?;:]/g, ' ').replace(/\s+/g, ' ').trim();
      var kws = (c.keywords || []).filter(function (k) { return text.indexOf(k) >= 0; });
      var parts = [{ s: text, kw: false }];
      kws.forEach(function (k) {
        var next = [];
        parts.forEach(function (p) {
          if (p.kw) { next.push(p); return; }
          var segs = p.s.split(k);
          segs.forEach(function (sg, j) { if (sg) next.push({ s: sg, kw: false }); if (j < segs.length - 1) next.push({ s: k, kw: true }); });
        });
        parts = next;
      });
      var n = 0, st = c.kwStyle || o.kwStyle;
      parts.forEach(function (p) {
        var node;
        if (p.kw) { node = document.createElement('span'); node.className = 'cnw-kw ' + st; node.textContent = p.s; node.appendChild(document.createElement('i')); }
        else node = document.createTextNode(p.s);
        n += Array.from(p.s).length; line.appendChild(node);
      });
      line.style.fontSize = Math.max(o.minSize, Math.min(o.size, Math.floor(o.maxWidth / (n * 1.04 + 0.4)))) + 'px';
      cap.appendChild(line);
      if (c.en) { var en = document.createElement('span'); en.className = 'cnw-cap-en'; en.textContent = c.en; cap.appendChild(en); }
      container.appendChild(cap);
      from(tl, cap, { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.16, ease: 'power3.out' }, c.start);
      qa('.cnw-kw i', cap).forEach(function (u, j) { from(tl, u, { scaleX: 0 }, { scaleX: 1, duration: 0.24, ease: 'expo.out' }, c.start + 0.1 + j * 0.08); });
      tl.to(cap, { opacity: 0, duration: 0.06, ease: 'power2.in' }, c.end - 0.06);
      tl.set(cap, { visibility: 'hidden' }, c.end);
    });
  }

  /* ---------- 转场（作用在镜头包裹层 .cam / .layer 上，不是 video 本身） ---------- */
  var tr = {
    /** 条带切换：4 条横带（红/黑/灰/红）错开 0.04s 从左扫进，t 时刻盖满、底下硬切，再错开扫出。换话题、进新段落。 */
    bars: function (tl, barsEl, t, o) {
      o = ex({ dur: 0.5 }, o);
      var bs = qa('i', q(barsEl)), h = o.dur / 2, st = 0.04;
      bs.forEach(function (b, i) {
        tl.set(b, { x: -1200 }, 0);
        from(tl, b, { x: -1200 }, { x: 0, duration: h - st * (bs.length - 1), ease: 'power3.in' }, t - h + i * st);
        tl.to(b, { x: 1200, duration: h - st * (bs.length - 1), ease: 'power3.out' }, t + i * st);
      });
    },
    /** 扫描切入：一条红色扫描线从上往下走，线走过的地方露出新画面（新层 clip-path 跟着线）。旧画面要保留到 t+dur。进数据、进图表。 */
    scan: function (tl, inEl, lineEl, t, o) {
      o = ex({ dur: 0.45 }, o);
      from(tl, inEl, { clipPath: 'inset(0% 0% 100% 0%)' }, { clipPath: 'inset(0% 0% 0% 0%)', duration: o.dur, ease: 'power2.inOut' }, t);
      if (lineEl) {
        tl.set(lineEl, { opacity: 1, y: 0 }, t);
        tl.to(lineEl, { y: 1912, duration: o.dur, ease: 'power2.inOut' }, t);
        tl.set(lineEl, { opacity: 0 }, t + o.dur);
      }
    },
    /** 开合：屏幕中线先亮一条红线（0.12s），新画面从中线上下拉开（0.36s）。进入主播分屏、进入“我的看法”。旧画面保留到 t+dur。 */
    open: function (tl, inEl, slitEl, t, o) {
      o = ex({ dur: 0.36 }, o);
      if (slitEl) {
        tl.set(slitEl, { opacity: 1 }, t - 0.12);
        from(tl, slitEl, { scaleX: 0 }, { scaleX: 1, duration: 0.12, ease: 'power3.out' }, t - 0.12);
        tl.to(slitEl, { opacity: 0, duration: 0.2 }, t + 0.1);
      }
      from(tl, inEl, { clipPath: 'inset(50% 0% 50% 0%)' }, { clipPath: 'inset(0% 0% 0% 0%)', duration: o.dur, ease: 'expo.out' }, t);
    },
    /** 上推：新画面从下往上推进来，旧画面上移变暗（像信息流刷到下一条）。并列的事件、下一条。旧画面保留到 t+dur。 */
    push: function (tl, outEl, inEl, t, o) {
      o = ex({ dur: 0.42 }, o);
      from(tl, inEl, { y: 1920 }, { y: 0, duration: o.dur, ease: 'expo.inOut' }, t);
      if (outEl) {
        from(tl, outEl, { y: 0, opacity: 1 }, { y: -520, opacity: 0.3, duration: o.dur, ease: 'expo.inOut' }, t);
        tl.set(outEl, { y: 0, opacity: 1 }, t + o.dur + 0.01);
      }
    },
    /** 信号干扰：切点前后各 3 帧，横向色条乱闪、新画面横向抖。只给“反转 / 但是 / 真相”这一类，全片最多 1–2 次。 */
    glitch: function (tl, glitchEl, inEl, t, o) {
      o = ex({ seed: 5, frames: 6 }, o);
      var r = rand(o.seed), ss = qa('i', q(glitchEl)), f = 1 / 30, i;
      for (i = 0; i < o.frames; i++) {
        var k = t - f * (o.frames / 2) + i * f;
        ss.forEach(function (s) { tl.set(s, { opacity: r() < 0.55 ? 0.9 : 0, y: Math.floor(r() * 1880), height: 12 + Math.floor(r() * 90), x: (r() * 2 - 1) * 120 }, k); });
        if (inEl && k >= t) tl.set(inEl, { x: (r() * 2 - 1) * 40 }, k);
      }
      ss.forEach(function (s) { tl.set(s, { opacity: 0 }, t + f * (o.frames / 2)); });
      if (inEl) tl.set(inEl, { x: 0 }, t + f * (o.frames / 2));
    },
    /** 压暗切：0.15s 压到底色、切、0.2s 亮起。大段落之间、进结尾。 */
    dip: function (tl, dipEl, t, o) {
      o = ex({ inDur: 0.15, outDur: 0.2 }, o);
      from(tl, dipEl, { opacity: 0 }, { opacity: 1, duration: o.inDur, ease: 'power2.in' }, t - o.inDur);
      tl.to(dipEl, { opacity: 0, duration: o.outDur, ease: 'power2.out' }, t);
    },
    /** 推到某一点：镜头朝 origin（如 '50% 60%'，要看的那句话）推近到 scale 倍。看原文、看截图细节。 */
    zoomTo: function (tl, el, t, o) {
      o = ex({ origin: '50% 50%', scale: 1.6, dur: 0.5, ease: 'expo.inOut' }, o);
      tl.set(el, { transformOrigin: o.origin }, t);
      tl.to(el, { scale: o.scale, duration: o.dur, ease: o.ease }, t);
    },
    /** 推近不回：强调词那一刻硬切放大（主播镜头 1.12–1.18），until 时刻切回。 */
    punchIn: function (tl, el, t, o) {
      o = ex({ scale: 1.15, until: null, origin: '50% 35%' }, o);
      tl.set(el, { transformOrigin: o.origin, scale: o.scale }, t);
      if (o.until != null) tl.set(el, { scale: 1 }, o.until);
    }
  };

  root.CNW = { rand: rand, hideUntil: hideUntil, blink: blink, coverReveal: coverReveal, drift: drift, shake: shake, desk: desk, band: band,
    SAFE: SAFE, headline: headline, big: big, frame: frame, pip: pip, source: source, chart: chart, timeline: timeline, nameplate: nameplate, take: take, ending: ending,
    captions: captions, tr: tr, version: '0.1.0' };
})(window);
