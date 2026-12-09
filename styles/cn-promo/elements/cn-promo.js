/* cn-promo 带货营销口播默认风格包 · 动效组件（HyperFrames / GSAP 3）
 *
 * 全部是“往一条暂停的 GSAP 时间线上加动画”的函数：CNP.xxx(tl, 元素, 时间, 参数)。
 * 时间是这条时间线自己的秒数（场景内时间）。不用 Date.now、不用定时器、随机数都带种子，
 * 任何一帧单独 seek 出来都一样。参数和用法见 elements/README.md。
 *
 * 加载：在 index.html 的 <head> 里，GSAP 之后：
 *   <link rel="stylesheet" href="assets/cn-promo/cn-promo.css">
 *   <script src="assets/cn-promo/cn-promo.js"></script>
 */
(function (root) {
  'use strict';
  var NR = { immediateRender: false };
  function q(el, scope) { return typeof el === 'string' ? (scope || document).querySelector(el) : el; }
  function qa(sel, scope) { return Array.prototype.slice.call((scope || document).querySelectorAll(sel)); }
  function ex(a, b) { var o = {}, k; for (k in a) o[k] = a[k]; for (k in b || {}) o[k] = b[k]; return o; }
  function from(tl, el, a, b, t) { return tl.fromTo(el, a, ex(b, NR), t); }
  /* 组件出场前保持隐藏：时间线 0 秒处设透明，t 时刻显现。所有组件的根元素都这样处理，HTML 里不用写初始隐藏。 */
  function hideUntil(tl, el, t) { tl.set(el, { opacity: 0 }, 0); tl.set(el, { opacity: 1 }, t); }

  /* 带种子的随机数（mulberry32） */
  function rand(seed) {
    var s = (seed >>> 0) || 1;
    return function () { s += 0x6D2B79F5; var t = s; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }

  /* 把元素里的文字拆成一字一个 <span class="cnp-ch">，保留 <em> 等包裹（em 里的字也拆，并带上 em 的样式）。 */
  function splitChars(el) {
    if (el.getAttribute('data-cnp-split')) return qa('.cnp-ch', el);
    function walk(node) {
      Array.prototype.slice.call(node.childNodes).forEach(function (n) {
        if (n.nodeType === 3) {
          var frag = document.createDocumentFragment();
          Array.from(n.textContent).forEach(function (c) {
            if (c === '\n') return;
            var s = document.createElement('span'); s.className = 'cnp-ch'; s.textContent = c === ' ' ? ' ' : c; frag.appendChild(s);
          });
          node.replaceChild(frag, n);
        } else if (n.nodeType === 1 && !n.classList.contains('cnp-ch') && n.tagName !== 'I') walk(n);
      });
    }
    walk(el); el.setAttribute('data-cnp-split', '1');
    return qa('.cnp-ch', el);
  }

  /* ---------- 镜头运动 ---------- */

  /** 震屏：t 时刻起 dur 秒内衰减抖动，结束回到 0。amp 像素，rot 度。 */
  function shake(tl, el, t, o) {
    o = ex({ dur: 0.22, amp: 14, rot: 0.8, steps: 6, seed: 7 }, o);
    var r = rand(o.seed), dt = o.dur / o.steps, i, k;
    for (i = 0; i < o.steps; i++) {
      k = 1 - i / o.steps;
      tl.to(el, { x: (r() * 2 - 1) * o.amp * k, y: (r() * 2 - 1) * o.amp * k, rotation: (r() * 2 - 1) * o.rot * k, duration: dt, ease: 'none' }, t + i * dt);
    }
    tl.to(el, { x: 0, y: 0, rotation: 0, duration: dt, ease: 'power2.out' }, t + o.dur);
  }

  /** 手持感：t0–t1 之间缓慢漂移（位移 amp 像素、旋转 rot 度），给静止素材和 AI 画面加“人拿着拍”的感觉。 */
  function handheld(tl, el, t0, t1, o) {
    o = ex({ amp: 5, rot: 0.3, period: 0.55, seed: 3 }, o);
    var r = rand(o.seed), t = t0;
    while (t < t1 - 0.01) {
      var d = Math.min(o.period * (0.75 + r() * 0.5), t1 - t);
      tl.to(el, { x: (r() * 2 - 1) * o.amp, y: (r() * 2 - 1) * o.amp, rotation: (r() * 2 - 1) * o.rot, duration: d, ease: 'sine.inOut' }, t);
      t += d;
    }
  }

  /** 舞台底：条纹斜向漂移、放射线慢转、身后空心大字走马灯。持续到 t1，最后一帧也在动。 */
  function stage(tl, el, t0, t1, o) {
    el = q(el); o = ex({ stripeSpeed: 120, raySpeed: 12, wordSpeed: 160 }, o);
    var d = t1 - t0, s = q('.cnp-stripes', el), r = q('.cnp-rays', el);
    if (s) from(tl, s, { x: 0, y: 0 }, { x: o.stripeSpeed * d * 0.8, y: o.stripeSpeed * d * 0.57, duration: d, ease: 'none' }, t0);
    if (r) from(tl, r, { rotation: 0 }, { rotation: o.raySpeed * d, duration: d, ease: 'none' }, t0);
    qa('.cnp-backword', el).forEach(function (w, i) {
      var dir = i % 2 ? 1 : -1;
      from(tl, w, { x: dir > 0 ? -600 : 0 }, { x: (dir > 0 ? -600 : 0) + dir * o.wordSpeed * d, duration: d, ease: 'none' }, t0);
    });
  }

  /* ---------- 主字幕 ---------- */

  /**
   * 逐句主字幕。cues = [{text, start, end, keywords?:[词]}]（tools/episode_tracks.py 生成的 subs.js 就是这个格式）。
   * 每句一行，关键词做成色块或变色并“盖章”弹入；整句 0.14 秒弹出，不抢戏。
   */
  function captions(tl, container, cues, o) {
    container = q(container);
    o = ex({ kwStyle: 'block', top: null, maxWidth: 960, size: 80, minSize: 52, idPrefix: 'cnp-cap' }, o);
    cues.forEach(function (c, i) {
      var cap = document.createElement('div'); cap.className = 'cnp-cap'; cap.id = o.idPrefix + i;
      var top = c.top != null ? c.top : o.top;
      if (top != null) cap.style.top = top + 'px';
      var line = document.createElement('span'); line.className = 'cnp-cap-line';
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
        if (p.kw) { node = document.createElement('span'); node.className = 'cnp-kw ' + o.kwStyle; node.textContent = p.s; nKw++; }
        else node = document.createTextNode(p.s);
        nChars += Array.from(p.s).length; line.appendChild(node);
      });
      var size = Math.max(o.minSize, Math.min(o.size, Math.floor(o.maxWidth / (nChars * 1.02 + nKw * 0.75))));
      line.style.fontSize = size + 'px';
      cap.appendChild(line); container.appendChild(cap);
      var a = c.start, b = c.end;
      from(tl, cap, { opacity: 0, scale: 0.72, y: 20 }, { opacity: 1, scale: 1, y: 0, duration: 0.14, ease: 'back.out(2.2)' }, a);
      qa('.cnp-kw', cap).forEach(function (k, j) {
        from(tl, k, { scale: 1.8, rotation: -14 }, { scale: 1, rotation: o.kwStyle === 'block' ? -3 : 0, duration: 0.22, ease: 'back.out(3)' }, a + 0.08 + j * 0.06);
      });
      tl.to(cap, { opacity: 0, duration: 0.06, ease: 'power2.in' }, b - 0.06);
      tl.set(cap, { visibility: 'hidden' }, b);
    });
  }

  /* ---------- 花字 ---------- */

  /**
   * 爆点大字：一字一字从大砸下（带随机歪斜），落地后整块震一下，爆炸线弹出；停 hold 秒后放大消失。
   * 元素：<div class="cnp-burst [alarm|white]" style="top:..px"><div class="cnp-burst-in">字<div class="cnp-zap"><i></i><i></i><i></i></div></div></div>
   */
  function burst(tl, el, t, o) {
    el = q(el); o = ex({ hold: 1.1, tilt: -6, shake: true, seed: 11, stagger: 0.05 }, o);
    var inner = q('.cnp-burst-in', el), zap = q('.cnp-zap', el), r = rand(o.seed);
    var chs = splitChars(inner).filter(function (c) { return !c.closest('.cnp-zap'); });
    hideUntil(tl, el, t);
    from(tl, inner, { rotation: o.tilt }, { rotation: o.tilt, duration: 0.01 }, t);
    chs.forEach(function (c, i) {
      from(tl, c, { scale: 2.6, y: -90, opacity: 0, rotation: (r() * 2 - 1) * 16 }, { scale: 1, y: 0, opacity: 1, rotation: (r() * 2 - 1) * 4, duration: 0.24, ease: 'back.out(2.4)' }, t + i * o.stagger);
    });
    var land = t + (chs.length - 1) * o.stagger + 0.2;
    if (o.shake) shake(tl, inner, land, { amp: 12, rot: 2, dur: 0.24, seed: o.seed + 1 });
    if (zap) from(tl, zap, { scale: 0, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.18, ease: 'back.out(3)' }, land);
    if (o.hold != null) {
      tl.to(inner, { scale: 1.3, opacity: 0, duration: 0.14, ease: 'power2.in' }, t + o.hold);
      tl.set(el, { opacity: 0 }, t + o.hold + 0.15);
    }
    return land;
  }

  /* ---------- 贴纸、印章、叉号 ---------- */

  /** 贴纸/印章弹入：从 0 放大到 1.18 再回 1，带旋转；hold 后缩回消失（不给 hold 就一直留着）。 */
  function sticker(tl, el, t, o) {
    el = q(el); o = ex({ rot: -8, from: -40, hold: null, dur: 0.3 }, o);
    hideUntil(tl, el, t);
    from(tl, el, { scale: 0, rotation: o.rot + o.from }, { scale: 1, rotation: o.rot, duration: o.dur, ease: 'back.out(2.8)' }, t);
    if (o.hold != null) tl.to(el, { scale: 0, rotation: o.rot + 20, duration: 0.14, ease: 'power3.in' }, t + o.hold);
    return t + o.dur;
  }

  /** 红叉：两笔依次划出。 */
  function cross(tl, el, t, o) {
    el = q(el); o = ex({ hold: null }, o);
    var bars = qa('i', el);
    hideUntil(tl, el, t);
    bars.forEach(function (b, i) { from(tl, b, { scaleX: 0 }, { scaleX: 1, duration: 0.12, ease: 'power3.out' }, t + i * 0.1); });
    if (o.hold != null) tl.to(el, { opacity: 0, scale: 1.2, duration: 0.12 }, t + o.hold);
  }

  /* ---------- 标题条 ---------- */

  /** 顶部钩子标题：小标签掉下来，主标题框横向弹开，字逐个跳出。compactAt 给时间就在那一刻缩小上移，让出画面。 */
  function title(tl, el, t, o) {
    el = q(el); o = ex({ compactAt: null, compactScale: 0.6, compactY: -40 }, o);
    var tag = q('.cnp-title-tag', el), main = q('.cnp-title-main', el), chs = splitChars(main);
    if (t > 0) hideUntil(tl, el, t);
    if (tag) from(tl, tag, { y: -160, rotation: -16, opacity: 0 }, { y: 0, rotation: -3, opacity: 1, duration: 0.3, ease: 'back.out(2)' }, t);
    from(tl, main, { scaleX: 0.15, scaleY: 0.5, opacity: 0 }, { scaleX: 1, scaleY: 1, opacity: 1, duration: 0.24, ease: 'back.out(1.8)' }, t + 0.04);
    chs.forEach(function (c, i) { from(tl, c, { y: 50, opacity: 0, scale: 0.6 }, { y: 0, opacity: 1, scale: 1, duration: 0.18, ease: 'back.out(3)' }, t + 0.1 + i * 0.03); });
    if (o.compactAt != null) tl.to(el, { scale: o.compactScale, y: o.compactY, duration: 0.3, ease: 'power3.inOut' }, o.compactAt);
    return t + 0.1 + chs.length * 0.03 + 0.18;
  }

  /* ---------- 卖点砸卡 ---------- */

  /**
   * 一个卖点一“砸”：画框（产品画面）旋转弹入 → 大字从 3 倍砸下 → 整卡震 → 角标转进来。
   * 画框里放正在播放的产品视频，卡片落地后画框慢推，所以不是静态卡片。
   * 元素：<div class="cnp-card"><div class="cnp-card-word"><span>单手</span><span class="hi">秒开</span></div>
   *        <div class="cnp-card-frame">(video)</div><div class="cnp-stamp cnp-card-badge"><span>卖点<small>01</small></span></div></div>
   */
  function slam(tl, el, t, o) {
    el = q(el); o = ex({ dur: 1.7, tilt: -2.5, seed: 21 }, o);
    var frame = q('.cnp-card-frame', el), words = qa('.cnp-card-word span', el), badge = q('.cnp-card-badge', el);
    hideUntil(tl, frame, t);
    from(tl, frame, { scale: 0.55, rotation: o.tilt - 12, y: 260, opacity: 0 }, { scale: 1, rotation: o.tilt, y: 0, opacity: 1, duration: 0.3, ease: 'back.out(1.5)' }, t);
    var wt = t + 0.1;
    words.forEach(function (w, i) {
      hideUntil(tl, w, wt + i * 0.08);
      from(tl, w, { scale: 3.2, opacity: 0, rotation: i % 2 ? 6 : -6 }, { scale: 1, opacity: 1, rotation: i % 2 ? 2 : -2, duration: 0.16, ease: 'power4.in' }, wt + i * 0.08);
    });
    var land = wt + (words.length - 1) * 0.08 + 0.16;
    shake(tl, el, land, { amp: 16, rot: 0.8, dur: 0.24, seed: o.seed });
    if (badge) sticker(tl, badge, land + 0.06, { rot: -12, from: -150, dur: 0.34 });
    from(tl, frame, { scale: 1 }, { scale: 1.045, duration: Math.max(0.3, o.dur - 0.4), ease: 'none' }, t + 0.32);
    return land;
  }

  /* ---------- 价格牌 ---------- */

  /** 吊牌从上方掉下来摆两下停住，原价被划掉，现价从 from 跳到 to（配收银音）。 */
  function price(tl, el, t, o) {
    el = q(el); o = ex({ from: 159, to: 89, countDur: 0.45, decimals: 0 }, o);
    var num = q('.cnp-price-num b', el), strike = q('.cnp-price-old i', el), stamp = q('.cnp-stamp', el);
    hideUntil(tl, el, t);
    from(tl, el, { y: -720, rotation: -24 }, { y: 0, rotation: 0, duration: 0.9, ease: 'elastic.out(1, 0.42)' }, t);
    if (strike) from(tl, strike, { scaleX: 0 }, { scaleX: 1, duration: 0.14, ease: 'power3.out' }, t + 0.3);
    if (num) {
      var p = { v: o.from }; num.textContent = String(o.from);
      tl.fromTo(p, { v: o.from }, { v: o.to, duration: o.countDur, ease: 'power2.out', immediateRender: false,
        onUpdate: function () { num.textContent = o.decimals ? p.v.toFixed(o.decimals) : String(Math.round(p.v)); } }, t + 0.35);
      tl.set(p, { v: o.to, onComplete: null }, t + 0.35 + o.countDur);
      from(tl, num, { scale: 1 }, { scale: 1.18, duration: 0.08, ease: 'power2.out', yoyo: true, repeat: 1 }, t + 0.35 + o.countDur);
    }
    if (stamp) sticker(tl, stamp, t + 0.5, { rot: 14, from: 120, dur: 0.3 });
    return t + 0.35 + o.countDur;
  }

  /* ---------- 结尾提问 / 行动号召 ---------- */

  /** 问句逐字弹出 → 评论气泡弹出 → 箭头一直往下点（到最后一帧都在动）。end = 片尾时间。 */
  function cta(tl, el, t, o) {
    el = q(el); o = ex({ end: t + 1.5, bubbleAt: null, seed: 31 }, o);
    var qEl = q('.cnp-cta-q', el), bubble = q('.cnp-cta-bubble', el), arrows = qa('.cnp-cta-arrow', el), r = rand(o.seed);
    var chs = qEl ? splitChars(qEl) : [];
    hideUntil(tl, el, t);
    chs.forEach(function (c, i) {
      from(tl, c, { scale: 0, y: 60, rotation: (r() * 2 - 1) * 20 }, { scale: 1, y: 0, rotation: (r() * 2 - 1) * 5, duration: 0.22, ease: 'back.out(3)' }, t + i * 0.07);
    });
    var bt = o.bubbleAt != null ? o.bubbleAt : t + chs.length * 0.07 + 0.1;
    if (bubble) sticker(tl, bubble, bt, { rot: -3, from: -20, dur: 0.28 });
    arrows.forEach(function (a, i) {
      from(tl, a, { scale: 0 }, { scale: 1, duration: 0.2, ease: 'back.out(3)' }, bt + 0.12 + i * 0.05);
      var k = bt + 0.32 + i * 0.05;
      while (k < o.end - 0.05) {
        tl.to(a, { y: 34, duration: 0.17, ease: 'power2.in' }, k);
        tl.to(a, { y: 0, duration: 0.17, ease: 'power2.out' }, k + 0.17);
        k += 0.34;
      }
    });
    // 问句最后一个字一直轻跳，最后一帧也在动
    if (chs.length) {
      var last = chs[chs.length - 1], k2 = t + chs.length * 0.07 + 0.3, up = true;
      while (k2 < o.end - 0.05) { tl.to(last, { y: up ? -26 : 0, rotation: up ? 8 : -4, duration: 0.2, ease: 'sine.inOut' }, k2); k2 += 0.2; up = !up; }
    }
    return bt;
  }

  /* ---------- 转场（作用在“镜头”包裹层上：包着 <video> 的 div，不是 video 本身） ---------- */
  var tr = {
    /** 缩放 punch：切到下一镜时从 from 倍快速回到 1（同一人物跳切、强调句）。 */
    punch: function (tl, inEl, t, o) {
      o = ex({ from: 1.22, dur: 0.22 }, o);
      from(tl, inEl, { scale: o.from }, { scale: 1, duration: o.dur, ease: 'power3.out' }, t);
    },
    /** 推近不回：t 时刻硬切到 scale 倍（强调词那一刻），until 时刻再硬切回 1。 */
    punchIn: function (tl, el, t, o) {
      o = ex({ scale: 1.18, until: null }, o);
      tl.set(el, { scale: o.scale }, t);
      if (o.until != null) tl.set(el, { scale: 1 }, o.until);
    },
    /** 闪白：切点前 2 帧白起来，切点后 0.2 秒退掉，新镜头同时从 1.08 回到 1（反转、揭晓）。 */
    flash: function (tl, flashEl, t, o) {
      o = ex({ inEl: null, peak: 1 }, o);
      from(tl, flashEl, { opacity: 0 }, { opacity: o.peak, duration: 0.066, ease: 'none' }, t - 0.066);
      tl.to(flashEl, { opacity: 0, duration: 0.22, ease: 'power2.out' }, t + 0.033);
      if (o.inEl) from(tl, o.inEl, { scale: 1.08 }, { scale: 1, duration: 0.3, ease: 'power3.out' }, t);
    },
    /** 甩镜：旧镜头加速甩出、新镜头减速甩入，带斜切拉伸（换话题、换场景）。根元素开 data-motion-blur="on" 会自动加运动模糊。 */
    whip: function (tl, outEl, inEl, t, o) {
      o = ex({ dir: -1, dist: 900, dur: 0.24 }, o);
      var h = o.dur / 2;
      if (outEl) tl.fromTo(outEl, { x: 0, skewX: 0 }, { x: o.dir * o.dist, skewX: o.dir * -14, duration: h, ease: 'power3.in', immediateRender: false }, t - h);
      if (outEl) tl.set(outEl, { x: 0, skewX: 0 }, t + 0.01);
      from(tl, inEl, { x: -o.dir * o.dist, skewX: o.dir * -14 }, { x: 0, skewX: 0, duration: h * 1.3, ease: 'power3.out' }, t);
    },
    /** 错位滑入：新画面带一条强调色边从右侧推进来，旧画面同时被挤向左边（卖点接卖点、B-roll 推入）。
     *  需要旧镜头的片段比切点多留 dur 秒。band = 新画面左边那条色带元素（放在 inEl 里，left:-80px）。 */
    slide: function (tl, outEl, inEl, t, o) {
      o = ex({ dur: 0.34, push: 360 }, o);
      from(tl, inEl, { x: 1180, rotation: 3 }, { x: 0, rotation: 0, duration: o.dur, ease: 'power4.out' }, t);
      if (outEl) from(tl, outEl, { x: 0, scale: 1 }, { x: -o.push, scale: 0.92, duration: o.dur, ease: 'power3.out' }, t);
    },
    /** 遮罩擦除：强调色、黑、主色三条斜带从右往左扫过，主色带盖满屏的那一刻（t）切镜头（大段落切换：痛点→解决）。
     *  wipeEl = <div class="cnp-wipe"><i></i><i></i><i></i></div>，放在所有镜头上面。 */
    wipe: function (tl, wipeEl, t, o) {
      o = ex({ dur: 0.56 }, o);
      var bars = qa('i', q(wipeEl));
      // 三条带从左到右：强调色(360) → 黑(360) → 主色(1900)，彼此错开 300px，整组从右往左扫。
      // 斜 18° 后上下各偏约 312px，所以主色带要 1900 宽、t 时刻停在 x=-410 才能盖满 0–1080。
      var offs = [0, 300, 600], X0 = 1650, XM = -1010, X1 = -2850;
      bars.forEach(function (b, i) {
        tl.set(b, { x: X0 + offs[i] }, 0);
        from(tl, b, { x: X0 + offs[i] }, { x: XM + offs[i], duration: o.dur / 2, ease: 'none' }, t - o.dur / 2);
        tl.to(b, { x: X1 + offs[i], duration: o.dur / 2, ease: 'none' }, t);
      });
    },
    /** 缩放穿越：旧镜头朝某一点放大冲过去，新镜头接着从 1.4 倍收回落位（同一方向的推进感）（推进产品细节，进入下一镜）。
     *  origin 是旧镜头上的放大中心（如 "50% 55%"，产品所在的位置）。 */
    zoomThrough: function (tl, outEl, inEl, t, o) {
      o = ex({ origin: '50% 50%', dur: 0.24, to: 2.8 }, o);
      if (outEl) {
        tl.set(outEl, { transformOrigin: o.origin }, t - o.dur);
        tl.fromTo(outEl, { scale: 1 }, { scale: o.to, duration: o.dur, ease: 'power3.in', immediateRender: false }, t - o.dur);
        tl.set(outEl, { scale: 1, transformOrigin: '50% 50%' }, t + 0.01);
      }
      from(tl, inEl, { scale: 1.4 }, { scale: 1, duration: 0.3, ease: 'power3.out' }, t);
    }
  };

  root.CNP = { rand: rand, hideUntil: hideUntil, splitChars: splitChars, shake: shake, handheld: handheld, stage: stage, captions: captions, burst: burst,
    sticker: sticker, cross: cross, title: title, slam: slam, price: price, cta: cta, tr: tr, version: '0.1.0' };
})(window);
