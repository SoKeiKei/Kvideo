/* cn-knowledge 知识科普口播默认风格包 · 动效组件（HyperFrames / GSAP 3）
 *
 * 全部是“往一条暂停的 GSAP 时间线上加动画”的函数：CNK.xxx(tl, 元素, 时间, 参数)。
 * 时间是这条时间线自己的秒数（场景内时间）。不用 Date.now、不用定时器，手绘线条的抖动都带种子，
 * 任何一帧单独 seek 出来都一样。参数和用法见 elements/README.md。
 *
 * 加载：在 index.html 的 <head> 里，GSAP 之后：
 *   <link rel="stylesheet" href="assets/cn-knowledge/cn-knowledge.css">
 *   <script src="assets/cn-knowledge/cn-knowledge.js"></script>
 *
 * 动作气质（和 cn-promo 的区别）：不弹跳、不砸。入场用 expo/power3 的 S 形减速，像“写上去、贴上去、画出来”；
 * 回弹最多 back.out(1.4)。强调靠红笔圈画、荧光笔刷、数字滚动，不靠放大和震屏。
 *
 * 约定：逐字/逐个错开出场的东西，在 0 秒先设 opacity:0（fromTo 加了 immediateRender:false，
 * 不先设的话，轮到它之前会以 CSS 原样露出来一下）。
 */
(function (root) {
  'use strict';
  var NR = { immediateRender: false };
  var SVGNS = 'http://www.w3.org/2000/svg';
  function q(el, scope) { return typeof el === 'string' ? (scope || document).querySelector(el) : el; }
  function qa(sel, scope) { return Array.prototype.slice.call((scope || document).querySelectorAll(sel)); }
  function ex(a, b) { var o = {}, k; for (k in a) o[k] = a[k]; for (k in b || {}) if (b[k] !== undefined) o[k] = b[k]; return o; }
  function from(tl, el, a, b, t) { return tl.fromTo(el, a, ex(b, NR), t); }
  /* 组件出场前保持隐藏：0 秒设透明，t 时刻显现。HTML 里不用写初始隐藏。 */
  function hideUntil(tl, el, t) { tl.set(el, { opacity: 0 }, 0); tl.set(el, { opacity: 1 }, t); }
  function hideAfter(tl, el, t, dur) { tl.to(el, { opacity: 0, duration: dur || 0.25, ease: 'power2.in' }, t); }

  /* 带种子的随机数（mulberry32） */
  function rand(seed) {
    var s = (seed >>> 0) || 1;
    return function () { s += 0x6D2B79F5; var t = s; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }

  /* 把文字拆成一字一个 <span class="cnk-ch">，保留 em/.cnk-hl 等包裹；<i>（荧光笔色条、胶带）不拆。 */
  function splitChars(el) {
    if (el.getAttribute('data-cnk-split')) return qa('.cnk-ch', el);
    function walk(node) {
      Array.prototype.slice.call(node.childNodes).forEach(function (n) {
        if (n.nodeType === 3) {
          var frag = document.createDocumentFragment();
          Array.from(n.textContent).forEach(function (c) {
            if (c === '\n' || c === '\r') return;
            var s = document.createElement('span'); s.className = 'cnk-ch'; s.textContent = c === ' ' ? ' ' : c; frag.appendChild(s);
          });
          node.replaceChild(frag, n);
        } else if (n.nodeType === 1 && !n.classList.contains('cnk-ch') && n.tagName !== 'I' && n.tagName !== 'svg') walk(n);
      });
    }
    walk(el); el.setAttribute('data-cnk-split', '1');
    return qa('.cnk-ch', el);
  }

  /* ---------- 手绘几何：带种子的抖动，像笔画上去的 ---------- */
  function f1(n) { return Math.round(n * 10) / 10; }
  /* Catmull-Rom → 三次贝塞尔，点列连成顺滑的笔画 */
  function smooth(pts) {
    var d = 'M' + f1(pts[0][0]) + ' ' + f1(pts[0][1]), i;
    for (i = 0; i < pts.length - 1; i++) {
      var p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
      d += ' C' + f1(p1[0] + (p2[0] - p0[0]) / 6) + ' ' + f1(p1[1] + (p2[1] - p0[1]) / 6) + ' ' + f1(p2[0] - (p3[0] - p1[0]) / 6) + ' ' + f1(p2[1] - (p3[1] - p1[1]) / 6) + ' ' + f1(p2[0]) + ' ' + f1(p2[1]);
    }
    return d;
  }
  var geo = {
    /** 圈：转 1.15 圈、半径有抖动、首尾不闭合，像红笔随手一圈 */
    circle: function (w, h, r) {
      var cx = w / 2, cy = h / 2, rx = w / 2, ry = h / 2, n = 22, turns = 1.15, a0 = -2.2 + r() * 0.5, pts = [], i;
      for (i = 0; i <= n; i++) {
        var k = i / n, a = a0 + k * turns * Math.PI * 2, j = 1 + (r() * 2 - 1) * 0.035 + k * 0.05;
        pts.push([cx + Math.cos(a) * rx * j, cy + Math.sin(a) * ry * j]);
      }
      return [smooth(pts)];
    },
    /** 下划线：略弯的一笔，尾巴往上挑 */
    underline: function (w, h, r) {
      var y = h * 0.9, pts = [[-6, y + r() * 4], [w * 0.35, y + 4 + r() * 4], [w * 0.7, y + r() * 4], [w + 8, y - 10 - r() * 6]];
      return [smooth(pts)];
    },
    /** 双下划线：两笔 */
    double: function (w, h, r) { return geo.underline(w, h - 14, r).concat(geo.underline(w * 0.92, h + 6, r)); },
    /** 波浪线 */
    wave: function (w, h, r) {
      var y = h * 0.9, n = Math.max(4, Math.round(w / 46)), pts = [], i;
      for (i = 0; i <= n * 2; i++) pts.push([i * w / (n * 2), y + (i % 2 ? -11 : 11) + (r() * 2 - 1) * 2]);
      return [smooth(pts)];
    },
    /** 方框：四笔，角上出头 */
    box: function (w, h, r) {
      function j() { return (r() * 2 - 1) * 6; }
      return ['M' + f1(-14 + j()) + ' ' + f1(j()) + ' L' + f1(w + 10 + j()) + ' ' + f1(j()) + ' L' + f1(w + j()) + ' ' + f1(h + 12 + j()) + ' L' + f1(j()) + ' ' + f1(h + j()) + ' L' + f1(4 + j()) + ' ' + f1(-12 + j())];
    },
    /** 划掉：两道斜着的横线（错误说法、被推翻的旧观点） */
    strike: function (w, h, r) {
      return ['M' + f1(-10) + ' ' + f1(h * 0.56 + r() * 6) + ' L' + f1(w + 10) + ' ' + f1(h * 0.44 + r() * 6),
              'M' + f1(-4) + ' ' + f1(h * 0.66 + r() * 6) + ' L' + f1(w + 4) + ' ' + f1(h * 0.54 + r() * 6)];
    },
    /** 叉 */
    cross: function (w, h, r) {
      return ['M' + f1(w * 0.1 + r() * 6) + ' ' + f1(h * 0.1) + ' Q' + f1(w * 0.5) + ' ' + f1(h * 0.55) + ' ' + f1(w * 0.92) + ' ' + f1(h * 0.92),
              'M' + f1(w * 0.9) + ' ' + f1(h * 0.12 + r() * 6) + ' Q' + f1(w * 0.48) + ' ' + f1(h * 0.45) + ' ' + f1(w * 0.08) + ' ' + f1(h * 0.9)];
    },
    /** 勾 */
    tick: function (w, h, r) {
      return ['M' + f1(w * 0.06) + ' ' + f1(h * 0.55) + ' L' + f1(w * 0.38) + ' ' + f1(h * 0.88 + r() * 4) + ' Q' + f1(w * 0.6) + ' ' + f1(h * 0.4) + ' ' + f1(w * 0.98) + ' ' + f1(h * 0.04)];
    },
    /** 箭头：从 a 到 b 的弯线 + 两笔箭头。bend 弯曲度（正负改方向）。 */
    arrow: function (w, h, r, o) {
      var a = o.from || [0, 0], b = o.to || [w, h], bend = o.bend == null ? 0.22 : o.bend;
      var mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2, dx = b[0] - a[0], dy = b[1] - a[1];
      var cx = mx - dy * bend + (r() * 2 - 1) * 6, cy = my + dx * bend + (r() * 2 - 1) * 6;
      var ang = Math.atan2(b[1] - cy, b[0] - cx), L = o.head || 34;
      var h1 = [b[0] - Math.cos(ang - 0.5) * L, b[1] - Math.sin(ang - 0.5) * L], h2 = [b[0] - Math.cos(ang + 0.5) * L, b[1] - Math.sin(ang + 0.5) * L];
      return ['M' + f1(a[0]) + ' ' + f1(a[1]) + ' Q' + f1(cx) + ' ' + f1(cy) + ' ' + f1(b[0]) + ' ' + f1(b[1]),
              'M' + f1(h1[0]) + ' ' + f1(h1[1]) + ' L' + f1(b[0]) + ' ' + f1(b[1]) + ' L' + f1(h2[0]) + ' ' + f1(h2[1])];
    }
  };

  /** 在元素里放一个和它一样大的 SVG，画出 d 列表，返回 path 元素数组 */
  function paint(el, ds, width) {
    var svg = q('svg', el);
    if (!svg) { svg = document.createElementNS(SVGNS, 'svg'); el.appendChild(svg); }
    svg.setAttribute('width', el.offsetWidth || 10); svg.setAttribute('height', el.offsetHeight || 10);
    return ds.map(function (d) {
      var p = document.createElementNS(SVGNS, 'path'); p.setAttribute('d', d); p.setAttribute('stroke-width', width); svg.appendChild(p); return p;
    });
  }
  /** 把路径“画出来”：dashoffset 从全长到 0。多笔依次画。返回画完的时间。 */
  function drawPaths(tl, paths, t, o) {
    o = ex({ dur: 0.36, gap: 0.04, ease: 'power2.inOut' }, o);
    var k = t;
    paths.forEach(function (p, i) {
      var len = Math.ceil(p.getTotalLength()) + 2, d = i === 0 ? o.dur : Math.max(0.12, o.dur * 0.45);
      p.style.strokeDasharray = len + ' ' + len;
      tl.set(p, { strokeDashoffset: len }, 0);
      tl.fromTo(p, { strokeDashoffset: len }, { strokeDashoffset: 0, duration: d, ease: o.ease, immediateRender: false }, k);
      k += d + o.gap;
    });
    return k;
  }

  /* ---------- 镜头运动（作用在包着视频/画面的 .cam 上，不要直接动 <video>） ---------- */

  /** 慢推：t0–t1 从 s0 推到 s1（默认 1→1.06），S 形缓动。讲解时镜头一直在走，靠它。 */
  function push(tl, el, t0, t1, o) {
    o = ex({ s0: 1, s1: 1.06, x: 0, y: 0, origin: null }, o);
    if (o.origin) tl.set(el, { transformOrigin: o.origin }, t0);
    from(tl, el, { scale: o.s0, x: 0, y: 0 }, { scale: o.s1, x: o.x, y: o.y, duration: t1 - t0, ease: 'sine.inOut' }, t0);
  }
  /** 凑近：说到重点时 0.4 秒平滑推到 scale（默认 1.14），until 时平滑回来（知识片用它代替硬切 punch）。 */
  function lean(tl, el, t, o) {
    o = ex({ scale: 1.14, origin: '50% 40%', dur: 0.4, until: null }, o);
    tl.set(el, { transformOrigin: o.origin }, t);
    tl.to(el, { scale: o.scale, duration: o.dur, ease: 'power3.inOut' }, t);
    if (o.until != null) tl.to(el, { scale: 1, duration: o.dur, ease: 'power3.inOut' }, o.until);
  }
  /** 手持漂移（很轻）：AI 画面、静止素材用 */
  function handheld(tl, el, t0, t1, o) {
    o = ex({ amp: 3, rot: 0.15, period: 0.9, seed: 3 }, o);
    var r = rand(o.seed), t = t0;
    while (t < t1 - 0.01) {
      var d = Math.min(o.period * (0.75 + r() * 0.5), t1 - t);
      tl.to(el, { x: (r() * 2 - 1) * o.amp, y: (r() * 2 - 1) * o.amp, rotation: (r() * 2 - 1) * o.rot, duration: d, ease: 'sine.inOut' }, t);
      t += d;
    }
  }
  /** 笔记纸大底一直在漂：格子慢移 + 极慢放大。最后一帧也在动。 */
  function desk(tl, el, t0, t1, o) {
    el = q(el); o = ex({ dx: -14, dy: -22, zoom: 0.03 }, o);
    var g = q('.cnk-grid', el), d = t1 - t0;
    if (g) from(tl, g, { x: 0, y: 0 }, { x: o.dx * d, y: o.dy * d, duration: d, ease: 'none' }, t0);
    from(tl, el, { scale: 1 }, { scale: 1 + o.zoom, duration: d, ease: 'none' }, t0);
  }
  /** 轻震（印章盖下时纸面一震）：幅度小、两三下就停 */
  function nudge(tl, el, t, o) {
    o = ex({ amp: 6, dur: 0.18 }, o);
    tl.to(el, { y: o.amp, duration: o.dur * 0.35, ease: 'power2.out' }, t);
    tl.to(el, { y: 0, duration: o.dur * 0.65, ease: 'power2.inOut' }, t + o.dur * 0.35);
  }

  /* ---------- 文字 ---------- */

  /** 手写式逐字出现（楷体批注、结论句）：每字 speed 秒，轻微上浮。返回写完时间。 */
  function write(tl, el, t, o) {
    el = q(el); o = ex({ speed: 0.055, dur: 0.22, y: 14, hide: true }, o);
    var chs = splitChars(el);
    if (o.hide) hideUntil(tl, el, t);
    chs.forEach(function (c, i) { tl.set(c, { opacity: 0 }, 0); from(tl, c, { opacity: 0, y: o.y }, { opacity: 1, y: 0, duration: o.dur, ease: 'power2.out' }, t + i * o.speed); });
    return t + chs.length * o.speed + o.dur;
  }
  /** 荧光笔刷：el 本身（.cnk-hl）或 el 里所有 .cnk-hl 依次从左刷到右。0 秒时先设成没刷。 */
  function hl(tl, el, t, o) {
    el = q(el); o = ex({ dur: 0.28, gap: 0.12 }, o);
    var bars = el.classList.contains('cnk-hl') ? [el] : qa('.cnk-hl', el);
    bars.forEach(function (b, i) {
      tl.set(b, { '--cnk-hl': '0%' }, 0);
      from(tl, b, { '--cnk-hl': '0%' }, { '--cnk-hl': '100%', duration: o.dur, ease: 'power2.out' }, t + i * o.gap);
    });
    return t + Math.max(0, bars.length - 1) * o.gap + o.dur;
  }

  /** 滚动数字：把 el 里的数字换成一列列滚轮，从 fromStr 滚到 toStr（位数要一样，不足补 0）。返回滚完时间。 */
  function roll(tl, el, t, o) {
    el = q(el); o = ex({ from: null, to: null, dur: 0.9, spin: 1 }, o);
    var to = String(o.to != null ? o.to : el.textContent.trim()), fr = String(o.from != null ? o.from : to.replace(/\d/g, '0'));
    while (fr.length < to.length) fr = '0' + fr;
    var fs = parseFloat(getComputedStyle(el).fontSize) || 100, end = t;
    el.textContent = '';
    var digitsIdx = [], chars = Array.from(to);
    chars.forEach(function (c, i) { if (/\d/.test(c)) digitsIdx.push(i); });
    chars.forEach(function (c, i) {
      if (!/\d/.test(c)) { var s = document.createElement('span'); s.textContent = c; el.appendChild(s); return; }
      var col = document.createElement('span'); col.className = 'cnk-roll'; col.setAttribute('data-layout-ignore', '');  // 滚轮里的 0–9 是纹理，不算要读的字
      var strip = document.createElement('span'), k;
      for (k = 0; k < 30; k++) { var b = document.createElement('b'); b.textContent = String(k % 10); strip.appendChild(b); }
      col.appendChild(strip); el.appendChild(col);
      var d0 = parseInt(fr[i], 10) || 0, d1 = parseInt(c, 10), pos = digitsIdx.indexOf(i), fromRight = digitsIdx.length - 1 - pos;
      // spin=0（编号）只走最短路，不让 02 半路闪过 04；spin≥1（数据）最右一位多转一圈，像计数器
      var loops = (d0 === d1 && fromRight > 1) || o.spin === 0 ? (d1 < d0 ? 1 : 0) : Math.min(2, o.spin + (fromRight === 0 ? 1 : 0));
      var target = d1 + 10 * loops, dd = o.dur * (0.6 + 0.4 * Math.min(1, (pos + 1) / digitsIdx.length));
      tl.set(strip, { y: -d0 * fs }, 0);
      from(tl, strip, { y: -d0 * fs }, { y: -target * fs, duration: dd, ease: 'power3.out' }, t);
      end = Math.max(end, t + dd);
    });
    return end;
  }

  /* ---------- 主字幕：纸条 + 荧光笔关键词 ---------- */

  /**
   * 逐句主字幕。cues = [{text, start, end, keywords?:[词], top?, bare?}]（tools/episode_tracks.py 生成的 subs.js 就是这个格式）。
   * 每句一张纸条（白纸深字），关键词出现 0.12 秒后被荧光笔刷一道（kw:'pen' 时变红字）。整句 0.18 秒浮上来，不弹跳。
   */
  function captions(tl, container, cues, o) {
    container = q(container);
    o = ex({ kw: 'marker', top: null, maxWidth: 940, size: 64, minSize: 44, idPrefix: 'cnk-cap' }, o);
    cues.forEach(function (c, i) {
      var cap = document.createElement('div'); cap.className = 'cnk-cap' + (c.bare ? ' bare' : ''); cap.id = o.idPrefix + i;
      var top = c.top != null ? c.top : o.top;
      if (top != null) cap.style.top = top + 'px';
      var strip = document.createElement('span'); strip.className = 'cnk-cap-strip';
      var line = document.createElement('span'); line.className = 'cnk-cap-line';
      var text = c.text.replace(/[，。、！？；：,.!?;:“”"]/g, ' ').replace(/\s+/g, ' ').trim();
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
      var nChars = 0;
      parts.forEach(function (p) {
        var node;
        if (p.kw) {
          node = document.createElement('span'); node.className = 'cnk-kw cnk-hl' + (o.kw === 'pen' ? ' pen' : ''); node.textContent = p.s;
        } else node = document.createTextNode(p.s);
        nChars += Array.from(p.s).length; line.appendChild(node);
      });
      var size = Math.max(o.minSize, Math.min(o.size, Math.floor(o.maxWidth / (nChars * 1.03 + 0.6))));
      line.style.fontSize = size + 'px';
      strip.appendChild(line); cap.appendChild(strip); container.appendChild(cap);
      var a = c.start, b = c.end;
      from(tl, cap, { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.18, ease: 'power3.out' }, a);
      hl(tl, cap, a + 0.12, { dur: 0.26, gap: 0.1 });
      tl.to(cap, { opacity: 0, duration: 0.07, ease: 'power2.in' }, b - 0.07);
      tl.set(cap, { visibility: 'hidden' }, b);
    });
  }

  /* ---------- 标题（钩子问题 / 本课题目） ---------- */

  /** 纸卡落下，标题一字一字从下浮上来，<span class="cnk-hl"> 里的词随后被荧光笔刷出；compactAt 时缩小移到顶部常驻。 */
  function headline(tl, el, t, o) {
    el = q(el); o = ex({ compactAt: null, compactScale: 0.56, compactY: -90, hideAt: null }, o);
    var card = q('.cnk-head-card', el), kicker = q('.cnk-head-kicker', el), main = q('.cnk-head-main', el), chs = splitChars(main);
    if (t > 0) hideUntil(tl, el, t);
    from(tl, card, { y: -36, rotation: -2.5, opacity: 0 }, { y: 0, rotation: -1, opacity: 1, duration: 0.42, ease: 'expo.out' }, t);
    if (kicker) from(tl, kicker, { y: -30, opacity: 0 }, { y: 0, opacity: 1, duration: 0.3, ease: 'power3.out' }, t + 0.12);
    chs.forEach(function (c, i) { tl.set(c, { opacity: 0 }, 0); from(tl, c, { y: 36, opacity: 0 }, { y: 0, opacity: 1, duration: 0.3, ease: 'power3.out' }, t + 0.08 + i * 0.032); });
    var done = t + 0.08 + chs.length * 0.032 + 0.2;
    hl(tl, main, done - 0.05);
    if (o.compactAt != null) tl.to(el, { scale: o.compactScale, y: o.compactY, duration: 0.5, ease: 'power3.inOut' }, o.compactAt);
    if (o.hideAt != null) hideAfter(tl, el, o.hideAt, 0.25);
    return done + 0.3;
  }

  /* ---------- 手绘标注 ---------- */

  /**
   * 在 el（一个绝对定位、给了宽高的 <div class="cnk-mark">）里画一笔标注并“画出来”。
   * kind：circle 圈 | underline 下划线 | double 双下划线 | wave 波浪线 | box 框 | strike 划掉 | cross 叉 | tick 勾 | arrow 箭头
   * （不传 kind 就读元素的 data-kind）。颜色看类名：默认红笔，.blue 蓝笔，.ink 墨色，.chalk 大底字色，.marker 荧光笔。
   * opts：width 笔宽（默认 9）、dur、seed、hold（停留后淡出）、arrow 的 from/to/bend（相对 el 左上角的像素）。返回画完时间。
   */
  function mark(tl, el, t, o) {
    el = q(el); o = ex({ kind: null, width: 9, dur: null, seed: 5, hold: null }, o);
    var kind = o.kind || el.getAttribute('data-kind') || 'circle';
    var w = el.offsetWidth, h = el.offsetHeight, r = rand(o.seed);
    var ds = geo[kind](w, h, r, o), paths = paint(el, ds, o.width);
    var dur = o.dur != null ? o.dur : ({ circle: 0.42, arrow: 0.34, wave: 0.4, box: 0.4, tick: 0.22, cross: 0.2 })[kind] || 0.3;
    tl.set(el, { opacity: 1 }, 0);
    var end = drawPaths(tl, paths, t, { dur: dur });
    if (o.hold != null) hideAfter(tl, el, t + o.hold, 0.2);
    return end;
  }

  /* ---------- 编号要点条 ---------- */

  /**
   * el = .cnk-points（里面若干 .cnk-point）。第 i 条在 times[i] 从左边滑进来，编号数字滚到位，标题和说明逐字出现；
   * 新的一条进来时，上一条变淡并打一个红勾，当前条编号块变红（.active）。
   */
  function points(tl, el, times, o) {
    el = q(el); o = ex({ dim: 0.5, tick: true }, o);
    var rows = qa('.cnk-point', el);
    rows.forEach(function (row, i) {
      var t = times[i]; if (t == null) return;
      var num = q('.cnk-point-num', row), title = q('.cnk-point-title', row), sub = q('.cnk-point-sub', row);
      hideUntil(tl, row, t);
      from(tl, row, { x: -1000, rotation: -1.5 }, { x: 0, rotation: 0, duration: 0.5, ease: 'expo.out' }, t);
      var numTxt = num.textContent.trim();
      roll(tl, num, t + 0.1, { from: numTxt.replace(/\d/g, '0'), to: numTxt, dur: 0.55, spin: 0 });
      if (title) { var tc = splitChars(title); tc.forEach(function (c, k) { tl.set(c, { opacity: 0 }, 0); from(tl, c, { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.26, ease: 'power3.out' }, t + 0.16 + k * 0.04); }); hl(tl, title, t + 0.3 + tc.length * 0.04); }
      if (sub) write(tl, sub, t + 0.34, { speed: 0.035, hide: false });
      tl.set(row, { attr: { 'class': 'cnk-point active' } }, t);
      if (i > 0 && times[i - 1] != null) {
        var prev = rows[i - 1];
        tl.set(prev, { attr: { 'class': 'cnk-point' } }, t);
        tl.to(prev, { opacity: o.dim, duration: 0.3, ease: 'power2.out' }, t);
        var tk = q('.cnk-point-tick', prev);
        if (o.tick && tk) mark(tl, tk, t + 0.05, { kind: 'tick', width: 11, seed: 40 + i });
      }
    });
  }

  /* ---------- 卡片类：贴上来 ---------- */

  /** 通用“贴上来”：从略大、略歪、上方一点落到位（数据卡、对比卡、便利贴、图解都可以用）。 */
  function pin(tl, el, t, o) {
    el = q(el); o = ex({ rot: 0, from: 5, y: -40, dur: 0.46 }, o);
    hideUntil(tl, el, t);
    from(tl, el, { y: o.y, scale: 1.06, rotation: o.rot + o.from, opacity: 0 }, { y: 0, scale: 1, rotation: o.rot, opacity: 1, duration: o.dur, ease: 'expo.out' }, t);
    return t + o.dur;
  }

  /** 数据卡：卡片贴上 → 标签 → 数字滚到位 → 比例条长出来 → 标签和来源出现。opts：from/to（数字）、rot、bar（false 不画条）。返回数字滚完的时间。 */
  function stat(tl, el, t, o) {
    el = q(el); o = ex({ from: null, to: null, rot: -1.5, dur: 1.0 }, o);
    pin(tl, el, t, { rot: o.rot });
    var tag = q('.cnk-stat-tag', el), num = q('.cnk-stat-num b', el) || q('.cnk-stat-num', el), label = q('.cnk-stat-label', el),
        bar = q('.cnk-stat-bar > i', el), src = q('.cnk-stat-src', el);
    if (tag) from(tl, tag, { x: -30, opacity: 0 }, { x: 0, opacity: 1, duration: 0.3, ease: 'power3.out' }, t + 0.12);
    var end = roll(tl, num, t + 0.2, { from: o.from, to: o.to, dur: o.dur });
    if (bar) { tl.set(bar, { scaleX: 0 }, 0); from(tl, bar, { scaleX: 0 }, { scaleX: 1, duration: o.dur + 0.2, ease: 'power2.out' }, t + 0.3); }
    if (label) write(tl, label, t + 0.45, { speed: 0.04, hide: false });
    if (src) from(tl, src, { opacity: 0 }, { opacity: 1, duration: 0.3 }, t + 0.7);
    return end;
  }

  /** 左右对比卡：卡片贴上 → 两个表头 → 每行标签弹出、两栏的勾叉依次画出。rowTimes 不给就每 0.4 秒一行。 */
  function compare(tl, el, t, o) {
    el = q(el); o = ex({ rot: 0.8, rowTimes: null }, o);
    pin(tl, el, t, { rot: o.rot });
    var heads = qa('.cnk-cmp-head > div', el), rows = qa('.cnk-cmp-row', el);
    heads.forEach(function (hd, i) { from(tl, hd, { yPercent: -100 }, { yPercent: 0, duration: 0.36, ease: 'power3.out' }, t + 0.1 + i * 0.08); });
    rows.forEach(function (row, i) {
      var rt = o.rowTimes ? o.rowTimes[i] : t + 0.45 + i * 0.4;
      hideUntil(tl, row, rt);
      var lab = q('.cnk-cmp-label', row);
      if (lab) from(tl, lab, { scale: 0.6, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.3, ease: 'back.out(1.4)' }, rt);
      qa('.cnk-mark', row).forEach(function (m, k) { mark(tl, m, rt + 0.12 + k * 0.16, { seed: 60 + i * 7 + k, width: 12 }); });
    });
  }

  /** 画中画资料图：照片贴上来、两条胶带拍上、画面里慢慢推、图注逐字写。opts：rot、dur（推多久）、zoom、hold（停留后飞走）。 */
  function photo(tl, el, t, o) {
    el = q(el); o = ex({ rot: 3, dur: 3, zoom: 0.1, hold: null }, o);
    pin(tl, el, t, { rot: o.rot, from: -7, y: -70, dur: 0.5 });
    qa('.cnk-tape', el).forEach(function (tp, i) { tl.set(tp, { scaleX: 0 }, 0); from(tl, tp, { scaleX: 0 }, { scaleX: 1, duration: 0.14, ease: 'power3.out' }, t + 0.3 + i * 0.08); });
    var media = q('.cnk-photo-zoom', el) || q('.cnk-photo-img > img', el);  // 视频要包一层 .cnk-photo-zoom，不直接动 <video>
    if (media) from(tl, media, { scale: 1 + o.zoom }, { scale: 1, duration: o.dur, ease: 'sine.out' }, t);
    var cap = q('.cnk-photo-cap', el); if (cap) write(tl, cap, t + 0.4, { speed: 0.04, hide: false });
    if (o.hold != null) tl.to(el, { y: -60, opacity: 0, rotation: o.rot - 6, duration: 0.3, ease: 'power3.in' }, t + o.hold);
  }

  /** 提示章（冷知识 / 划重点 / 易错）：从 2 倍快速压下来，落下那一刻纸面轻震（shakeEl 给就震它）。返回落下的时间（放盖章音效）。 */
  function stamp(tl, el, t, o) {
    el = q(el); o = ex({ rot: -9, shakeEl: null, hold: null }, o);
    hideUntil(tl, el, t);
    from(tl, el, { scale: 2.1, rotation: o.rot - 8, opacity: 0 }, { scale: 1, rotation: o.rot, opacity: 0.94, duration: 0.15, ease: 'power4.in' }, t);
    tl.to(el, { scale: 0.97, duration: 0.06, ease: 'power2.out' }, t + 0.15);
    tl.to(el, { scale: 1, duration: 0.14, ease: 'power2.out' }, t + 0.21);
    if (o.shakeEl) nudge(tl, o.shakeEl, t + 0.15);
    if (o.hold != null) hideAfter(tl, el, t + o.hold, 0.2);
    return t + 0.15;
  }

  /** 便利贴：贴上来，正文逐字写出（楷体，像手写）。 */
  function sticky(tl, el, t, o) {
    el = q(el); o = ex({ rot: 4, speed: 0.045 }, o);
    pin(tl, el, t, { rot: o.rot, from: 8, y: -30 });
    return write(tl, el, t + 0.25, { speed: o.speed, hide: false });
  }

  /* ---------- 结尾：一句话结论 + 提问 ---------- */

  /** 标签 → 结论逐字写出并刷荧光 → 红笔提问逐字 → 箭头画出后一直轻点到片尾，问号一直轻晃，最后一帧在动。 */
  function outro(tl, el, t, o) {
    el = q(el); o = ex({ end: t + 2.5, askAt: null }, o);
    var tag = q('.cnk-end-tag', el), line = q('.cnk-end-line', el), ask = q('.cnk-end-ask', el), arrow = q('.cnk-end-arrow', el);
    hideUntil(tl, el, t);
    if (tag) from(tl, tag, { x: -40, opacity: 0 }, { x: 0, opacity: 1, duration: 0.3, ease: 'power3.out' }, t);
    var k = t + 0.15;
    if (line) { k = write(tl, line, k, { speed: 0.045, dur: 0.26, y: 24, hide: false }); hl(tl, line, k - 0.1); }
    var at = o.askAt != null ? o.askAt : k + 0.15, chs = [];
    if (ask) { chs = splitChars(ask); hideUntil(tl, ask, at); chs.forEach(function (c, i) { tl.set(c, { opacity: 0 }, 0); from(tl, c, { opacity: 0, y: 14 }, { opacity: 1, y: 0, duration: 0.2, ease: 'power2.out' }, at + i * 0.05); }); }
    var ae = at + chs.length * 0.05;
    if (arrow) {
      var de = mark(tl, arrow, ae, { kind: 'arrow', from: [20, 10], to: [arrow.offsetWidth * 0.6, arrow.offsetHeight - 10], bend: -0.35, width: 9, seed: 77 });
      var kk = de + 0.05, up = true;
      while (kk < o.end - 0.05) { tl.to(arrow, { y: up ? 18 : 0, duration: 0.3, ease: 'sine.inOut' }, kk); kk += 0.3; up = !up; }
    }
    if (chs.length) {
      var last = chs[chs.length - 1], k2 = ae + 0.2, flip = true;
      while (k2 < o.end - 0.05) { tl.to(last, { rotation: flip ? 12 : -6, y: flip ? -8 : 0, duration: 0.32, ease: 'sine.inOut' }, k2); k2 += 0.32; flip = !flip; }
    }
    return ae;
  }

  /* ---------- 转场（作用在镜头包裹层上；t = 新画面成为主画面的时刻） ---------- */
  var tr = {
    /** 推进细节：旧画面朝 origin（细节所在位置）放大冲进去，新画面在同一点从小长出来——“这个细节变成了下一幕”。
     *  新镜头层要从 t - lead（默认 0.2）起可见。 */
    zoomInto: function (tl, outEl, inEl, t, o) {
      o = ex({ origin: '50% 55%', dur: 0.5, to: 3.4, lead: 0.2 }, o);
      outEl = q(outEl); inEl = q(inEl);
      tl.set(outEl, { transformOrigin: o.origin }, t - o.dur);
      tl.fromTo(outEl, { scale: 1 }, { scale: o.to, duration: o.dur, ease: 'power3.in', immediateRender: false }, t - o.dur);
      tl.to(outEl, { opacity: 0, duration: 0.14, ease: 'power1.in' }, t - 0.14);
      tl.set(outEl, { scale: 1, opacity: 1, transformOrigin: '50% 50%' }, t + 0.6);
      if (!inEl.style.boxShadow) inEl.style.boxShadow = '0 20px 60px rgba(10,20,40,.45)';
      tl.set(inEl, { transformOrigin: o.origin }, t - o.lead);
      from(tl, inEl, { scale: 0.3, opacity: 0 }, { scale: 1, opacity: 1, duration: o.lead + 0.5, ease: 'expo.out' }, t - o.lead);
    },
    /** 荧光笔擦除：一支粗荧光笔“之”字刷满屏，t 时刻盖满，然后从起笔那头褪掉露出新画面（段落切换、进入要点）。
     *  wipeEl = <div class="cnk-wipe"></div>，放在所有镜头上面。 */
    marker: function (tl, wipeEl, t, o) {
      o = ex({ dur: 0.7, width: 900 }, o);
      wipeEl = q(wipeEl);
      var D = 'M-520 -160 L1600 360 L-520 860 L1600 1360 L-520 1860 L1600 2300';
      // 一道主笔 + 两道细纹（荧光笔的笔痕），一起画、一起褪
      var ps = paint(wipeEl, [D, D, D], o.width);
      ps[1].setAttribute('stroke-width', o.width * 0.1); ps[1].style.stroke = 'rgba(0,0,0,.06)'; ps[1].setAttribute('transform', 'translate(0,-' + Math.round(o.width * 0.28) + ')');
      ps[2].setAttribute('stroke-width', o.width * 0.06); ps[2].style.stroke = 'rgba(255,255,255,.22)'; ps[2].setAttribute('transform', 'translate(0,' + Math.round(o.width * 0.22) + ')');
      var svg = q('svg', wipeEl); svg.setAttribute('width', 1080); svg.setAttribute('height', 1920);
      var len = Math.ceil(ps[0].getTotalLength()) + 2, h = o.dur / 2;
      ps.forEach(function (p) {
        p.style.strokeDasharray = len + ' ' + len;
        tl.set(p, { strokeDashoffset: len }, 0);
        tl.fromTo(p, { strokeDashoffset: len }, { strokeDashoffset: 0, duration: h, ease: 'power2.in', immediateRender: false }, t - h);
        tl.to(p, { strokeDashoffset: -len, duration: h, ease: 'power2.out' }, t);
      });
    },
    /** 换一页：新的一张纸从下面推上来盖住旧的（带纸边阴影），旧的往上退一点、缩一点（同一主题的下一步、下一张资料）。 */
    paper: function (tl, outEl, inEl, t, o) {
      o = ex({ dur: 0.55 }, o);
      inEl = q(inEl);
      if (!inEl.style.boxShadow) inEl.style.boxShadow = '0 -18px 40px rgba(10,20,40,.35)';
      from(tl, inEl, { y: 1980, rotation: 2.5 }, { y: 0, rotation: 0, duration: o.dur, ease: 'power4.out' }, t - 0.12);
      if (outEl) from(tl, outEl, { y: 0, scale: 1 }, { y: -240, scale: 0.94, duration: o.dur + 0.1, ease: 'power3.out' }, t - 0.12);
    },
    /** 圈出来：红笔先在 (cx,cy) 画一个圈，新画面从这个圈里扩开（从人/画面里“圈出”下一个话题）。ringEl = <div class="cnk-ring"></div> 放在最上层。 */
    iris: function (tl, ringEl, inEl, t, o) {
      o = ex({ cx: 540, cy: 900, r: 120, dur: 0.55, draw: 0.3, seed: 9 }, o);
      ringEl = q(ringEl); inEl = q(inEl);
      var rr = rand(o.seed), ds = geo.circle(o.r * 2, o.r * 2, rr);
      var g = document.createElement('div'); g.style.cssText = 'position:absolute;left:' + (o.cx - o.r) + 'px;top:' + (o.cy - o.r) + 'px;width:' + (o.r * 2) + 'px;height:' + (o.r * 2) + 'px;';
      ringEl.appendChild(g);
      var paths = paint(g, ds, 10);
      tl.set(g, { opacity: 1 }, 0);
      drawPaths(tl, paths, t - o.draw - 0.02, { dur: o.draw });
      var c0 = 'circle(' + o.r + 'px at ' + o.cx + 'px ' + o.cy + 'px)', c1 = 'circle(2300px at ' + o.cx + 'px ' + o.cy + 'px)';
      tl.set(inEl, { clipPath: c0 }, t);
      tl.to(inEl, { clipPath: c1, duration: o.dur, ease: 'power3.in' }, t);
      tl.set(inEl, { clipPath: 'none' }, t + o.dur + 0.01);
      tl.set(g, { transformOrigin: '50% 50%' }, t);
      tl.to(g, { scale: 2300 / o.r, duration: o.dur, ease: 'power3.in' }, t);
      tl.to(g, { opacity: 0, duration: 0.2 }, t + o.dur - 0.2);
    },
    /** 笔记上滚：旧画面和新画面像一页长笔记一起往上滚（接着往下讲、进总结）。新镜头层要从 t - dur/2 起可见。 */
    scroll: function (tl, outEl, inEl, t, o) {
      o = ex({ dur: 0.6 }, o);
      var a = t - o.dur / 2;
      if (outEl) { from(tl, outEl, { y: 0 }, { y: -1920, duration: o.dur, ease: 'power3.inOut' }, a); tl.set(outEl, { y: 0 }, t + o.dur / 2 + 0.01); }
      from(tl, inEl, { y: 1920 }, { y: 0, duration: o.dur, ease: 'power3.inOut' }, a);
    }
  };

  root.CNK = { rand: rand, hideUntil: hideUntil, hideAfter: hideAfter, splitChars: splitChars, geo: geo, paint: paint, drawPaths: drawPaths,
    push: push, lean: lean, handheld: handheld, desk: desk, nudge: nudge, write: write, hl: hl, roll: roll, captions: captions,
    headline: headline, mark: mark, points: points, pin: pin, stat: stat, compare: compare, photo: photo, stamp: stamp, sticky: sticky,
    outro: outro, tr: tr, version: '0.1.0' };
})(window);
