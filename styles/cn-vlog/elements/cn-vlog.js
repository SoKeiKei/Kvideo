/* cn-vlog 探店种草 / 生活 Vlog 默认风格包 · 动效组件（HyperFrames / GSAP 3）
 *
 * 全部是“往一条暂停的 GSAP 时间线上加动画”的函数：CNV.xxx(tl, 元素, 时间, 参数)。
 * 时间是这条时间线自己的秒数（场景内时间）。不用 Date.now、不用定时器、随机数都带种子，
 * 任何一帧单独 seek 出来都一样。参数和用法见 elements/README.md。
 *
 * 动作气质：纸片“放下、贴上、写上、盖上”。落地用 back.out(1.2–1.8) 的轻回弹，
 * 不用 cn-promo 那种 2.4 以上的砸落和大震屏。
 *
 * 加载：在 index.html 的 <head> 里，GSAP 之后：
 *   <link rel="stylesheet" href="assets/cn-vlog/cn-vlog.css">
 *   <script src="assets/cn-vlog/cn-vlog.js"></script>
 */
(function (root) {
  'use strict';
  var NR = { immediateRender: false };
  function q(el, scope) { return typeof el === 'string' ? (scope || document).querySelector(el) : el; }
  function qa(sel, scope) { return Array.prototype.slice.call((scope || document).querySelectorAll(sel)); }
  function ex(a, b) { var o = {}, k; for (k in a) o[k] = a[k]; for (k in b || {}) o[k] = b[k]; return o; }
  function from(tl, el, a, b, t) { return tl.fromTo(el, a, ex(b, NR), t); }
  /* 组件出场前保持隐藏：时间线 0 秒处设透明，t 时刻显现。 */
  function hideUntil(tl, el, t) { tl.set(el, { opacity: 0 }, 0); tl.set(el, { opacity: 1 }, t); }

  /* 带种子的随机数（mulberry32） */
  function rand(seed) {
    var s = (seed >>> 0) || 1;
    return function () { s += 0x6D2B79F5; var t = s; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }

  /* 把元素里的文字拆成一字一个 <span class="cnv-ch">，保留 <em>/<b> 等包裹。 */
  function splitChars(el) {
    if (el.getAttribute('data-cnv-split')) return qa('.cnv-ch', el);
    function walk(node) {
      Array.prototype.slice.call(node.childNodes).forEach(function (n) {
        if (n.nodeType === 3) {
          var frag = document.createDocumentFragment();
          Array.from(n.textContent).forEach(function (c) {
            if (c === '\n') return;
            var s = document.createElement('span'); s.className = 'cnv-ch'; s.textContent = c === ' ' ? ' ' : c; frag.appendChild(s);
          });
          node.replaceChild(frag, n);
        } else if (n.nodeType === 1 && !n.classList.contains('cnv-ch') && n.tagName !== 'I' && n.tagName !== 'svg' && n.tagName !== 'SVG') walk(n);
      });
    }
    walk(el); el.setAttribute('data-cnv-split', '1');
    return qa('.cnv-ch', el);
  }

  /* ---------- 基础动作 ---------- */

  /** 手写出字：一字一字“写”出来（轻微歪斜、小回弹），返回写完的时间。 */
  function write(tl, el, t, o) {
    el = q(el); o = ex({ stagger: 0.045, dur: 0.2, seed: 5 }, o);
    var r = rand(o.seed), chs = splitChars(el);
    chs.forEach(function (c, i) {
      from(tl, c, { opacity: 0, y: 18, scale: 0.7, rotation: (r() * 2 - 1) * 8 },
        { opacity: 1, y: 0, scale: 1, rotation: (r() * 2 - 1) * 2.5, duration: o.dur, ease: 'back.out(1.6)' }, t + i * o.stagger);
    });
    return t + Math.max(0, chs.length - 1) * o.stagger + o.dur;
  }

  /** 画线：SVG path/ellipse 按笔顺画出来（自动设 pathLength=1）。返回画完的时间。 */
  function draw(tl, els, t, o) {
    o = ex({ dur: 0.4, stagger: 0.12, ease: 'power2.inOut' }, o);
    var list = typeof els === 'string' ? qa(els) : (els.length != null ? Array.prototype.slice.call(els) : [els]);
    var k = t;
    list.forEach(function (p, i) {
      p.setAttribute('pathLength', '1');
      p.style.strokeDasharray = '1 2';
      p.style.strokeDashoffset = '1.02';
      var d = p.getAttribute('data-dur') ? parseFloat(p.getAttribute('data-dur')) : o.dur;
      from(tl, p, { strokeDashoffset: 1.02 }, { strokeDashoffset: 0, duration: d, ease: o.ease }, k);
      k += i < list.length - 1 ? Math.min(d, o.stagger + d * 0.5) : d;
    });
    return k;
  }

  /** 轻震（盖章、照片落桌）：幅度小，0.18 秒衰减。全用相对位移，震完回到原来的位置（不会冲掉别的动画设的 x/y）。 */
  function shake(tl, el, t, o) {
    o = ex({ dur: 0.18, amp: 6, rot: 0.5, steps: 4, seed: 7 }, o);
    var r = rand(o.seed), dt = o.dur / o.steps, i, k, px = 0, py = 0, pr = 0;
    for (i = 0; i < o.steps; i++) {
      k = 1 - i / o.steps;
      var nx = (r() * 2 - 1) * o.amp * k, ny = (r() * 2 - 1) * o.amp * k, nr = (r() * 2 - 1) * o.rot * k;
      tl.to(el, { x: '+=' + (nx - px), y: '+=' + (ny - py), rotation: '+=' + (nr - pr), duration: dt, ease: 'none' }, t + i * dt);
      px = nx; py = ny; pr = nr;
    }
    tl.to(el, { x: '+=' + (-px), y: '+=' + (-py), rotation: '+=' + (-pr), duration: dt, ease: 'power2.out' }, t + o.dur);
  }

  /* ---------- 镜头运动 ---------- */

  /** 慢推：静物、菜品、空镜在 t0–t1 间从 from 倍推到 to 倍（3–7%），可带一点平移。 */
  function kenburns(tl, el, t0, t1, o) {
    o = ex({ from: 1, to: 1.06, x: 0, y: 0, origin: '50% 50%' }, o);
    tl.set(el, { transformOrigin: o.origin }, t0);
    // 只在给了平移时才动 x/y，避免和同一层上的转场（翻页推、照片展开）抢 x/y
    var a = { scale: o.from }, b = { scale: o.to, duration: t1 - t0, ease: 'none' };
    if (o.x || o.y) { a.x = 0; a.y = 0; b.x = o.x; b.y = o.y; }
    from(tl, el, a, b, t0);
  }

  /** 手持感：t0–t1 之间缓慢漂移，给照片和 AI 画面“拿手机拍”的感觉。 */
  function handheld(tl, el, t0, t1, o) {
    o = ex({ amp: 5, rot: 0.25, period: 0.7, seed: 3 }, o);
    var r = rand(o.seed), t = t0;
    while (t < t1 - 0.01) {
      var d = Math.min(o.period * (0.75 + r() * 0.5), t1 - t);
      tl.to(el, { x: (r() * 2 - 1) * o.amp, y: (r() * 2 - 1) * o.amp, rotation: (r() * 2 - 1) * o.rot, duration: d, ease: 'sine.inOut' }, t);
      t += d;
    }
  }

  /** 轻摆：照片、便签在 t0–t1 间左右轻摆（结尾用，保证最后一帧在动）。 */
  function sway(tl, el, t0, t1, o) {
    o = ex({ rot: 1.4, base: 0, period: 0.9, y: 6 }, o);
    var t = t0, s = 1;
    while (t < t1 - 0.01) {
      var d = Math.min(o.period, t1 - t);
      tl.to(el, { rotation: o.base + s * o.rot, y: s * o.y, duration: d, ease: 'sine.inOut' }, t);
      t += d; s = -s;
    }
  }

  /* ---------- 主字幕 ---------- */

  /**
   * 逐句主字幕。cues = [{text, start, end, keywords?:[词], note?:'括号小字'}]。
   * 关键词被荧光笔从左往右划过（墨色字 + 黄底）；note 是下面一行手写小字（画外音、吐槽）。
   */
  function captions(tl, container, cues, o) {
    container = q(container);
    o = ex({ top: null, maxWidth: 960, size: 70, minSize: 50, idPrefix: 'cnv-cap' }, o);
    cues.forEach(function (c, i) {
      var cap = document.createElement('div'); cap.className = 'cnv-cap'; cap.id = o.idPrefix + i;
      var top = c.top != null ? c.top : o.top;
      if (top != null) cap.style.top = top + 'px';
      var line = document.createElement('span'); line.className = 'cnv-cap-line';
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
      var nChars = 0, nKw = 0;
      parts.forEach(function (p) {
        var node;
        if (p.kw) { node = document.createElement('span'); node.className = 'cnv-kw'; node.appendChild(document.createElement('i')); node.appendChild(document.createTextNode(p.s)); nKw++; }
        else node = document.createTextNode(p.s);
        nChars += Array.from(p.s).length; line.appendChild(node);
      });
      var size = Math.max(o.minSize, Math.min(o.size, Math.floor(o.maxWidth / (nChars * 1.02 + nKw * 0.4))));
      line.style.fontSize = size + 'px';
      cap.appendChild(line);
      var note = null;
      if (c.note) {
        note = document.createElement('span'); note.className = 'cnv-cap-note';
        note.textContent = /^[（(]/.test(c.note) ? c.note : '（' + c.note + '）';
        cap.appendChild(note);
      }
      container.appendChild(cap);
      var a = c.start, b = c.end;
      from(tl, cap, { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.18, ease: 'power2.out' }, a);
      qa('.cnv-kw > i', cap).forEach(function (k, j) {
        from(tl, k, { scaleX: 0, rotation: -1.5 }, { scaleX: 1, rotation: -1.5, duration: 0.24, ease: 'power2.inOut' }, a + 0.12 + j * 0.1);
      });
      if (note) from(tl, note, { opacity: 0, y: 12, rotation: -6 }, { opacity: 1, y: 0, rotation: -2, duration: 0.24, ease: 'back.out(1.6)' }, a + (c.noteAt != null ? c.noteAt : 0.32));
      tl.to(cap, { opacity: 0, duration: 0.08, ease: 'power1.in' }, b - 0.08);
      tl.set(cap, { visibility: 'hidden' }, b);
    });
  }

  /* ---------- 手写标题 ---------- */

  /** 开场 / 段落标题：一行一行手写出来，em 里的字是荧光黄；.cnv-uline 里的线随后画出。hold 秒后上飘消失。 */
  function title(tl, el, t, o) {
    el = q(el); o = ex({ hold: null, stagger: 0.05, lineGap: 0.08, seed: 9 }, o);
    hideUntil(tl, el, t);
    var k = t;
    qa('.cnv-htitle-line', el).forEach(function (ln, i) { k = write(tl, ln, k, { stagger: o.stagger, seed: o.seed + i }) + o.lineGap - 0.15; });
    var ul = qa('.cnv-uline path', el);
    if (ul.length) k = draw(tl, ul, k, { dur: 0.32 });
    if (o.hold != null) {
      tl.to(el, { opacity: 0, y: -40, duration: 0.25, ease: 'power2.in' }, t + o.hold);
    }
    return k;
  }

  /* ---------- 地点定位标签 ---------- */

  /** 定位针落下 → 标签纸从左拉开 → 店名手写 → 地址、人均小胶囊依次出现。hold 秒后向左收走。 */
  function loc(tl, el, t, o) {
    el = q(el); o = ex({ rot: -2, hold: null, seed: 13 }, o);
    var pin = q('.cnv-loc-pin', el), card = q('.cnv-loc-card', el), name = q('.cnv-loc-name', el),
        addr = q('.cnv-loc-addr', el), chips = qa('.cnv-loc-meta > *', el);
    tl.set(el, { rotation: o.rot }, 0);
    hideUntil(tl, el, t);
    if (pin) {
      from(tl, pin, { y: -240, opacity: 0, scaleY: 1.15 }, { y: 0, opacity: 1, scaleY: 1, duration: 0.34, ease: 'power3.in' }, t);
      tl.to(pin, { scaleY: 0.8, scaleX: 1.12, duration: 0.07, ease: 'power2.out' }, t + 0.34);
      tl.to(pin, { scaleY: 1, scaleX: 1, duration: 0.3, ease: 'back.out(3)' }, t + 0.41);
    }
    if (card) from(tl, card, { clipPath: 'inset(0% 100% 0% 0% round 28px)' }, { clipPath: 'inset(0% 0% 0% 0% round 28px)', duration: 0.42, ease: 'power3.out' }, t + 0.3);
    var k = t + 0.42;
    if (name) k = write(tl, name, k, { stagger: 0.05, seed: o.seed });
    if (addr) from(tl, addr, { opacity: 0, x: -16 }, { opacity: 1, x: 0, duration: 0.25, ease: 'power2.out' }, k - 0.1);
    chips.forEach(function (c, i) { from(tl, c, { scale: 0, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.26, ease: 'back.out(2.2)' }, k + 0.1 + i * 0.12); });
    if (o.hold != null) tl.to(el, { x: -1000, rotation: o.rot - 6, duration: 0.34, ease: 'power3.in' }, t + o.hold);
    return k + 0.1 + chips.length * 0.12 + 0.26;
  }

  /* ---------- 时间 / 路线小条 ---------- */

  /** 顶部小条：节点一个个点亮，虚线一段段走出来。 */
  function route(tl, el, t, o) {
    el = q(el); o = ex({ step: 0.32, hold: null }, o);
    var nodes = qa('.cnv-rt-node', el), segs = qa('.cnv-rt-seg', el);
    tl.set(el, { xPercent: -50 }, 0);
    hideUntil(tl, el, t);
    from(tl, el, { y: -50, opacity: 0, scale: 0.92 }, { y: 0, opacity: 1, scale: 1, duration: 0.3, ease: 'back.out(1.6)' }, t);
    var k = t + 0.12;
    nodes.forEach(function (n, i) {
      from(tl, n, { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.2, ease: 'power2.out' }, k);
      var dot = q('i', n);
      if (dot) from(tl, dot, { scale: 0 }, { scale: 1, duration: 0.24, ease: 'back.out(3)' }, k);
      if (segs[i]) {
        from(tl, segs[i], { scaleX: 0 }, { scaleX: 1, duration: o.step * 0.8, ease: 'power1.inOut' }, k + 0.12);
      }
      k += o.step;
    });
    if (o.hold != null) tl.to(el, { opacity: 0, y: -30, duration: 0.24, ease: 'power2.in' }, t + o.hold);
    return k;
  }

  /* ---------- 菜单 / 价格小票 ---------- */

  /** 小票从下面“放到桌上” → 菜一行行写出 → 点了的打勾 → 合计被荧光笔划出。hold 秒后滑走。 */
  function menu(tl, el, t, o) {
    el = q(el); o = ex({ rot: -3, hold: null, rowGap: 0.16 }, o);
    var rows = qa('.cnv-menu-row', el), total = q('.cnv-menu-total', el), note = q('.cnv-menu-note', el), head = q('.cnv-menu-head', el);
    tl.set(el, { rotation: o.rot }, 0);
    hideUntil(tl, el, t);
    from(tl, el, { y: 560, rotation: o.rot + 10 }, { y: 0, rotation: o.rot, duration: 0.5, ease: 'back.out(1.2)' }, t);
    if (head) from(tl, head, { opacity: 0 }, { opacity: 1, duration: 0.2 }, t + 0.25);
    var k = t + 0.38;
    rows.forEach(function (r, i) {
      from(tl, r, { opacity: 0, x: -24 }, { opacity: 1, x: 0, duration: 0.2, ease: 'power2.out' }, k);
      var tick = qa('svg.tick path', r);
      if (tick.length) draw(tl, tick, k + 0.14, { dur: 0.2, stagger: 0.08 });
      k += o.rowGap;
    });
    if (total) {
      from(tl, total, { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.22, ease: 'power2.out' }, k + 0.06);
      var mk = q('b > i', total);
      if (mk) from(tl, mk, { scaleX: 0 }, { scaleX: 1, duration: 0.26, ease: 'power2.inOut' }, k + 0.22);
    }
    if (note) from(tl, note, { opacity: 0 }, { opacity: 1, duration: 0.2 }, k + 0.3);
    if (o.hold != null) {
      tl.to(el, { y: 1700, rotation: o.rot - 8, duration: 0.34, ease: 'power3.in' }, t + o.hold);
      tl.set(el, { opacity: 0 }, t + o.hold + 0.35);
    }
    return k + 0.48;
  }

  /* ---------- 墨章 ---------- */

  /** 盖章：从 1.9 倍压下来，落地溅一圈墨；shakeEl 给了就让它（照片、卡片）跟着轻震。返回落地时间。 */
  function stamp(tl, el, t, o) {
    el = q(el); o = ex({ rot: -12, shakeEl: null, hold: null }, o);
    var ring = q('.cnv-stamp-ring', el);
    tl.set(el, { rotation: o.rot }, 0);
    hideUntil(tl, el, t);
    from(tl, el, { scale: 1.9, opacity: 0, rotation: o.rot - 16 }, { scale: 0.93, opacity: 1, rotation: o.rot, duration: 0.13, ease: 'power4.in' }, t);
    tl.to(el, { scale: 1, duration: 0.14, ease: 'power2.out' }, t + 0.13);
    if (ring) from(tl, ring, { opacity: 0.7, scale: 0.92 }, { opacity: 0, scale: 1.35, duration: 0.36, ease: 'power2.out' }, t + 0.13);
    if (o.shakeEl) shake(tl, q(o.shakeEl), t + 0.13, { amp: 5, rot: 0.4 });
    if (o.hold != null) tl.to(el, { opacity: 0, duration: 0.18 }, t + o.hold);
    return t + 0.13;
  }

  /* ---------- 评分星 ---------- */
  var STAR = 'M35 4 L44 25 L67 26 L49 41 L56 64 L35 51 L14 64 L21 41 L3 26 L26 25 Z';
  /** 评分条：五颗手绘星一颗颗点亮（支持半颗），分数手写出来。el 里只写 <span class="cnv-score">4.5</span>，星星自动生成。 */
  function stars(tl, el, t, o) {
    el = q(el); o = ex({ score: 4.5, max: 5, hold: null }, o);
    var score = q('.cnv-score', el);
    if (!el.getAttribute('data-cnv-built')) {
      for (var i = 0; i < o.max; i++) {
        var f = Math.max(0, Math.min(1, o.score - i));
        var svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); svg.setAttribute('viewBox', '0 0 70 70');
        var pf = document.createElementNS(svg.namespaceURI, 'path'); pf.setAttribute('d', STAR); pf.setAttribute('class', 'cnv-star-fill');
        pf.style.clipPath = 'inset(0 ' + Math.round((1 - f) * 100) + '% 0 0)';
        var pl = document.createElementNS(svg.namespaceURI, 'path'); pl.setAttribute('d', STAR); pl.setAttribute('class', 'cnv-star-line');
        svg.appendChild(pf); svg.appendChild(pl);
        el.insertBefore(svg, score);
      }
      el.setAttribute('data-cnv-built', '1');
    }
    hideUntil(tl, el, t);
    from(tl, el, { scale: 0.6, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.24, ease: 'back.out(2)' }, t);
    qa('svg', el).forEach(function (s, i) {
      from(tl, s, { scale: 0, rotation: -40, transformOrigin: '50% 50%' }, { scale: 1, rotation: 0, duration: 0.26, ease: 'back.out(3)' }, t + 0.12 + i * 0.09);
    });
    var k = t + 0.12 + o.max * 0.09;
    if (score) write(tl, score, k, { stagger: 0.06 });
    if (o.hold != null) tl.to(el, { opacity: 0, scale: 0.9, duration: 0.2 }, t + o.hold);
    return k + 0.3;
  }

  /* ---------- 手写批注 ---------- */

  /** 批注：svg 里的线按顺序画出（箭头、圈、波浪线），.cnv-scrib-note 的字随后手写出来。 */
  function scribble(tl, el, t, o) {
    el = q(el); o = ex({ dur: 0.36, noteAt: null, hold: null, seed: 17 }, o);
    var paths = qa('svg path, svg ellipse', el), note = q('.cnv-scrib-note', el);
    hideUntil(tl, el, t);
    var k = paths.length ? draw(tl, paths, t, { dur: o.dur, stagger: 0.1 }) : t;
    if (note) write(tl, note, o.noteAt != null ? o.noteAt : Math.max(t + 0.15, k - 0.15), { stagger: 0.05, seed: o.seed });
    if (o.hold != null) tl.to(el, { opacity: 0, duration: 0.2 }, t + o.hold);
    return k;
  }

  /* ---------- 拍立得照片卡 ---------- */

  /** 照片从上方甩下来落到桌上 → 显影 → 胶带贴上 → 底下手写说明。返回落地时间。 */
  function polaroid(tl, el, t, o) {
    el = q(el); o = ex({ rot: -4, fromX: 0, fromY: -900, spin: -20, dur: 0.55, develop: 0.9, hold: null, seed: 19 }, o);
    var dev = q('.cnv-pol-dev', el), tapes = qa('.cnv-tape', el), cap = q('.cnv-pol-cap', el);
    tl.set(el, { rotation: o.rot }, 0);
    tapes.forEach(function (tp) { tl.set(tp, { rotation: parseFloat(tp.getAttribute('data-rot') || '-6') }, 0); });
    hideUntil(tl, el, t);
    from(tl, el, { x: o.fromX, y: o.fromY, rotation: o.rot + o.spin }, { x: 0, y: 0, rotation: o.rot, duration: o.dur, ease: 'back.out(1.25)' }, t);
    if (dev && o.develop) from(tl, dev, { opacity: 1 }, { opacity: 0, duration: o.develop, ease: 'power1.in' }, t + 0.1);
    var land = t + o.dur * 0.75;
    tapes.forEach(function (tp, i) { from(tl, tp, { scaleX: 0.2, opacity: 0 }, { scaleX: 1, opacity: 1, duration: 0.14, ease: 'power2.out' }, land + 0.05 + i * 0.08); });
    if (cap) write(tl, cap, land + 0.15, { stagger: 0.05, seed: o.seed });
    if (o.hold != null) tl.to(el, { opacity: 0, y: '-=60', duration: 0.24, ease: 'power2.in' }, t + o.hold);
    return land;
  }

  /** 定格成照片（招牌镜头）：全屏镜头层（里面有 .cnv-pframe）缩小、歪一点，露出拍立得白边，底下手写一句。 */
  function freeze(tl, cam, t, o) {
    cam = q(cam); o = ex({ scale: 0.56, rot: -4, x: 0, y: -90, dur: 0.62, capAt: null }, o);
    var cap = q('.cnv-pframe-cap', cam), tapes = qa('.cnv-tape', cam);
    tapes.forEach(function (tp) { tl.set(tp, { rotation: parseFloat(tp.getAttribute('data-rot') || '-6'), opacity: 0 }, 0); });
    from(tl, cam, { scale: 1, rotation: 0, x: 0, y: 0 }, { scale: o.scale, rotation: o.rot, x: o.x, y: o.y, duration: o.dur, ease: 'expo.inOut' }, t);
    var land = t + o.dur;
    tapes.forEach(function (tp, i) { from(tl, tp, { scaleX: 0.2, opacity: 0 }, { scaleX: 1, opacity: 1, duration: 0.14, ease: 'power2.out' }, land + 0.02 + i * 0.09); });
    if (cap) write(tl, cap, o.capAt != null ? o.capAt : land - 0.05, { stagger: 0.06 });
    return land;
  }

  /* ---------- 结尾 ---------- */

  /** 结尾：大字手写 → 收藏按钮弹出 → 箭头画向右侧收藏键并一直轻点到片尾（最后一帧在动）。 */
  function outro(tl, el, t, o) {
    el = q(el); o = ex({ end: t + 2.5, saveAt: null, seed: 23 }, o);
    var ttl = q('.cnv-outro-title', el), save = q('.cnv-save', el), arrow = q('.cnv-outro-arrow', el);
    hideUntil(tl, el, t);
    var k = ttl ? write(tl, ttl, t, { stagger: 0.07, seed: o.seed }) : t;
    var st = o.saveAt != null ? o.saveAt : k + 0.1;
    if (save) {
      tl.set(save, { rotation: -3 }, 0);
      from(tl, save, { scale: 0, opacity: 0, rotation: -14 }, { scale: 1, opacity: 1, rotation: -3, duration: 0.3, ease: 'back.out(2.2)' }, st);
      var b = st + 0.5, up = true;
      while (b < o.end - 0.05) { tl.to(save, { scale: up ? 1.05 : 1, duration: 0.3, ease: 'sine.inOut' }, b); b += 0.3; up = !up; }
    }
    if (arrow) {
      var ak = scribble(tl, arrow, st + 0.2, { dur: 0.32 });
      var a2 = ak, dir = 1;
      while (a2 < o.end - 0.05) { tl.to(arrow, { x: dir * 14, y: dir * 10, duration: 0.25, ease: 'sine.inOut' }, a2); a2 += 0.25; dir = -dir; }
    }
    return st;
  }

  /* ---------- 转场（作用在镜头包裹层 .cam 上；t = 新镜头开始的时间） ---------- */
  var tr = {
    /** 快门：上下两片黑闸 0.09 秒合上、0.16 秒打开，中间一下白闪（拍照打卡、定格成照片前）。 */
    shutter: function (tl, shutterEl, t, o) {
      o = ex({ flash: null, close: 0.09, open: 0.16 }, o);
      var b = qa('i', q(shutterEl));
      if (b[0]) { tl.set(b[0], { y: 0 }, 0); from(tl, b[0], { y: 0 }, { y: 980, duration: o.close, ease: 'power3.in' }, t - o.close); tl.to(b[0], { y: 0, duration: o.open, ease: 'power2.out' }, t + 0.03); }
      if (b[1]) { tl.set(b[1], { y: 0 }, 0); from(tl, b[1], { y: 0 }, { y: -980, duration: o.close, ease: 'power3.in' }, t - o.close); tl.to(b[1], { y: 0, duration: o.open, ease: 'power2.out' }, t + 0.03); }
      if (o.flash) {
        from(tl, q(o.flash), { opacity: 0 }, { opacity: 0.9, duration: 0.04, ease: 'none' }, t + 0.02);
        tl.to(q(o.flash), { opacity: 0, duration: 0.3, ease: 'power2.out' }, t + 0.06);
      }
    },
    /** 撕纸：一整张手账纸从下往上扫过，t 时刻盖满全屏（大段落切换：路上 → 店里、正片 → 结尾）。 */
    tear: function (tl, tearEl, t, o) {
      o = ex({ dur: 0.7 }, o);
      var el = q(tearEl), h = o.dur / 2;
      // 纸的 CSS 顶边在 1980（画面下方）；y=-2270 时顶边到 -290，整张纸盖满画面
      from(tl, el, { y: 0 }, { y: -2270, duration: h, ease: 'power2.in' }, t - h);
      tl.to(el, { y: -4600, duration: h, ease: 'power2.out' }, t);
    },
    /** 圆形展开：新镜头从某一点（如定位针）圆形扩开（从地图/标签进到实拍）。 */
    iris: function (tl, inEl, t, o) {
      o = ex({ x: 540, y: 960, dur: 0.55 }, o);
      var c0 = 'circle(0px at ' + o.x + 'px ' + o.y + 'px)', c1 = 'circle(2300px at ' + o.x + 'px ' + o.y + 'px)';
      from(tl, inEl, { clipPath: c0 }, { clipPath: c1, duration: o.dur, ease: 'power2.in' }, t);
      tl.set(inEl, { clipPath: 'none' }, t + o.dur + 0.01);
    },
    /** 照片飞入展开：新镜头先变成一张小拍立得飞进来落定，停一下，再放大成全屏（“看下一道”）。
     *  inEl 里要有 .cnv-pframe。返回全屏落定的时间；旧镜头要保留到这个时间。 */
    polaroidIn: function (tl, inEl, t, o) {
      o = ex({ scale: 0.36, rot: 8, x: 230, y: 380, fly: 0.38, pause: 0.25, grow: 0.5 }, o);
      from(tl, inEl, { scale: o.scale * 0.8, rotation: o.rot + 18, x: o.x + 700, y: o.y + 600 },
        { scale: o.scale, rotation: o.rot, x: o.x, y: o.y, duration: o.fly, ease: 'back.out(1.3)' }, t);
      tl.to(inEl, { scale: 1, rotation: 0, x: 0, y: 0, duration: o.grow, ease: 'expo.inOut' }, t + o.fly + o.pause);
      return t + o.fly + o.pause + o.grow;
    },
    /** 翻页推：旧画面带一点旋转被推出去，新画面从另一侧推进来（同一段里一道菜接一道菜）。旧镜头保留到 t+dur。 */
    page: function (tl, outEl, inEl, t, o) {
      o = ex({ dur: 0.5, dir: -1 }, o);
      if (outEl) {
        from(tl, outEl, { x: 0, rotation: 0 }, { x: o.dir * 1180, rotation: o.dir * 6, duration: o.dur, ease: 'power3.inOut' }, t);
        tl.set(outEl, { x: 0, rotation: 0 }, t + o.dur + 0.01);
      }
      from(tl, inEl, { x: -o.dir * 1180, rotation: -o.dir * 5 }, { x: 0, rotation: 0, duration: o.dur, ease: 'power3.inOut' }, t);
    },
    /** 叠化：新镜头 0.4 秒淡入（时间流逝、换个地方、慢节奏氛围段）。 */
    dissolve: function (tl, inEl, t, o) {
      o = ex({ dur: 0.4 }, o);
      from(tl, inEl, { opacity: 0 }, { opacity: 1, duration: o.dur, ease: 'none' }, t);
    }
  };

  root.CNV = { rand: rand, hideUntil: hideUntil, splitChars: splitChars, write: write, draw: draw, shake: shake,
    kenburns: kenburns, handheld: handheld, sway: sway, captions: captions, title: title, loc: loc, route: route,
    menu: menu, stamp: stamp, stars: stars, scribble: scribble, polaroid: polaroid, freeze: freeze, outro: outro,
    tr: tr, version: '0.1.0' };
})(window);
