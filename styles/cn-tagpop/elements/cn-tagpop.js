/* cn-tagpop 吊牌派 · 动效函数库  window.TP
   约定：TP.xxx(tl, 元素或选择器, 时间, 参数)；时间是这条时间线自己的秒数（子合成里 = 场景内时间）。
   全部用 fromTo + immediateRender:false，按时间可任意 seek；没有 Date.now、定时器、无种子随机。
   组件元素写在 HTML 里（CSS 默认 opacity:0），函数只负责让它出场、动、退场。 */
(function () {
  const IR = { immediateRender: false };
  const TP = {};
  const ft = (tl, el, from, to, t) => tl.fromTo(el, from, Object.assign({}, to, IR), Math.max(0, t));
  TP.ft = ft;

  // ---------------- SVG 小零件（生成字符串，放进 HTML 或 innerHTML） ----------------
  const BAR = [3,1,2,1,1,3,1,2,2,1,1,1,3,2,1,1,2,3,1,1,2,1,3,1,1,2,1,1,3,1,2,2];
  TP.barcode = (h = 52, unit = 3, color = "#111114") => {
    let x = 0, r = "";
    BAR.forEach((w, i) => { if (i % 2 === 0) r += `<rect x="${x}" y="0" width="${w * unit}" height="${h}" fill="${color}"/>`; x += w * unit; });
    return `<svg width="${x}" height="${h}" viewBox="0 0 ${x} ${h}">${r}</svg>`;
  };
  TP.starburst = (r1, r2, n, fill, stroke = "#111114", sw = 8) => {
    const p = [];
    for (let i = 0; i < n * 2; i++) {
      const r = i % 2 ? r2 : r1, a = Math.PI * i / n - Math.PI / 2;
      p.push(`${(r1 + r * Math.cos(a)).toFixed(1)},${(r1 + r * Math.sin(a)).toFixed(1)}`);
    }
    return `<svg width="${2 * r1}" height="${2 * r1}" viewBox="-8 -8 ${2 * r1 + 16} ${2 * r1 + 16}"><polygon points="${p.join(" ")}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" stroke-linejoin="round"/></svg>`;
  };
  // 双层描边线（黑底 + 彩芯），用于箭头、直角、勾
  TP.stroke = (d, color = "#D9FF3B", w = 24) =>
    `<path d="${d}" stroke="#111114" stroke-width="${w}" fill="none" stroke-linecap="round" stroke-linejoin="round"/>` +
    `<path d="${d}" stroke="${color}" stroke-width="${w / 2}" fill="none" stroke-linecap="round" stroke-linejoin="round"/>`;
  TP.rays = (n = 28, color = "#D9FF3B") => {
    let s = "";
    for (let i = 0; i < n; i++) {
      const a0 = 2 * Math.PI * i / n, a1 = a0 + Math.PI / n * 0.55;
      s += `<polygon points="1000,1000 ${(1000 + 1400 * Math.cos(a0)).toFixed(0)},${(1000 + 1400 * Math.sin(a0)).toFixed(0)} ${(1000 + 1400 * Math.cos(a1)).toFixed(0)},${(1000 + 1400 * Math.sin(a1)).toFixed(0)}" fill="${color}"/>`;
    }
    return `<svg viewBox="0 0 2000 2000" width="2000" height="2000">${s}</svg>`;
  };
  // 软尺刻度：往 .tp-tape 元素里填
  TP.buildTape = (el, width = 780) => {
    el = typeof el === "string" ? document.querySelector(el) : el;
    let s = "";
    for (let i = 0; 14 + i * 13 < width - 20; i++) {
      s += `<i class="tk" style="left:${14 + i * 13}px;height:${i % 5 ? 16 : 30}px"></i>`;
      if (i % 10 === 0 && i) s += `<span class="num" style="left:${2 + i * 13}px">${i}</span>`;
    }
    el.style.width = width + "px";
    el.innerHTML = `<div class="band">${s}</div><i class="hook"></i>`;
  };

  // ---------------- 入场 ----------------
  TP.show = (tl, el, t) => tl.set(el, { opacity: 1 }, t);
  TP.slam = (tl, el, t, o = {}) =>          // 从大砸下（招牌动作）
    ft(tl, el, { opacity: 0, scale: o.from || 2.2, rotation: (o.rot || 0) - (o.spin ?? 10), transformOrigin: "50% 60%" },
       { opacity: 1, scale: 1, rotation: o.rot || 0, duration: o.dur || .2, ease: "back.out(1.8)" }, t);
  TP.slideIn = (tl, el, t, o = {}) => {     // 侧面撞入，再回弹一下
    const d = (o.dir === "left" ? -1 : 1) * (o.dist || 700);
    ft(tl, el, { opacity: 0, x: d, rotation: (o.rot || 0) + (d > 0 ? 13 : -13) }, { opacity: 1, x: 0, rotation: o.rot || 0, duration: .2, ease: "power4.out" }, t);
    ft(tl, el, { x: 0 }, { x: d > 0 ? -18 : 18, duration: .08, ease: "sine.out", yoyo: true, repeat: 1 }, t + .2);
  };
  TP.pop = (tl, el, t, o = {}) =>           // 弹出（贴纸、标签、勾）
    ft(tl, el, { opacity: 0, scale: .2, rotation: (o.rot || 0) - 25 }, { opacity: 1, scale: 1, rotation: o.rot || 0, duration: .24, ease: "back.out(2.6)" }, t);
  TP.stamp = (tl, el, t, o = {}) => {       // 盖章：从大压下，被盖的元素可跟着一震
    ft(tl, el, { opacity: 0, scale: 2.3, rotation: (o.rot ?? -14) - 36 }, { opacity: 1, scale: 1, rotation: o.rot ?? -14, duration: .17, ease: "power4.in" }, t);
    if (o.hit) { ft(tl, o.hit, { y: 0 }, { y: 10, duration: .06, ease: "none" }, t + .17); tl.to(o.hit, { y: 0, duration: .18, ease: "back.out(3)" }, t + .23); }
  };
  TP.seq = (tl, els, times, o = {}) => {    // 一组字按时间逐个砸下（巨/尴/尬、3/-5/年）
    els = typeof els === "string" ? document.querySelectorAll(els) : els;
    times.forEach((t, i) => els[i] && ft(tl, els[i], { opacity: 0, scale: o.from || 2.4, y: -70, rotation: (i - 1) * 12 },
      { opacity: 1, scale: 1, y: 0, rotation: (i - 1) * -(o.tilt ?? 4), duration: .15, ease: "back.out(2)" }, t));
  };
  // 挂件甩入（吊牌、工牌、洗涤标、版型卡）：从侧边/上方甩进，绕挂点摆几下停住。transform-origin 在 CSS 里设成挂点。
  TP.swing = (tl, el, t, o = {}) => {
    const from = o.from || "left", rot = o.rot || 0;
    const f = from === "left" ? { x: -560, rotation: -38 } : from === "right" ? { x: 560, rotation: 38 } : { y: -800, rotation: -20 };
    ft(tl, el, Object.assign({ opacity: 1 }, f), { opacity: 1, x: 0, y: 0, rotation: rot, duration: .38, ease: "power3.out" }, t);
    if (o.settle !== false) {
      const s = from === "right" ? 1 : -1;
      ft(tl, el, { rotation: rot }, { rotation: rot + 7 * s, duration: .22, ease: "sine.out" }, t + .38);
      tl.to(el, { rotation: rot - 4 * s, duration: .3, ease: "sine.inOut" }, t + .6);
      tl.to(el, { rotation: rot + 1.5 * s, duration: .3, ease: "sine.inOut" }, t + .9);
      tl.to(el, { rotation: rot, duration: .3, ease: "sine.inOut" }, t + 1.2);
    }
  };
  TP.wobble = (tl, el, t, o = {}) => ft(tl, el, { rotation: o.base || 0 }, { rotation: (o.base || 0) + (o.amp || 4), duration: o.period || .3, ease: "sine.inOut", yoyo: true, repeat: (o.n || 3) * 2 - 1 }, t);
  TP.shakeEl = (tl, el, t, o = {}) => ft(tl, el, { x: 0 }, { x: o.amp || 8, duration: .04, ease: "none", yoyo: true, repeat: (o.n || 5) * 2 - 1 }, t);

  // ---------------- 退场 ----------------
  TP.out = (tl, el, t, o = {}) => {
    const m = o.mode || "fade";
    if (m === "whip") { ft(tl, el, { x: 0, skewX: 0 }, { x: (o.dir === "right" ? 1 : -1) * 1250, skewX: o.dir === "right" ? -16 : 16, duration: .15, ease: "power3.in" }, t); tl.set(el, { opacity: 0 }, t + .16); }
    else if (m === "yank") { ft(tl, el, { y: 0 }, { y: -900, rotation: -20, duration: .26, ease: "power3.in" }, t); tl.set(el, { opacity: 0 }, t + .27); }
    else if (m === "drop") ft(tl, el, { y: 0, opacity: 1 }, { y: 420, opacity: 0, rotation: 8, duration: .16, ease: "power3.in" }, t);
    else if (m === "shrink") ft(tl, el, { opacity: 1, scale: 1 }, { opacity: 0, scale: .3, duration: .12, ease: "power2.in" }, t);
    else ft(tl, el, { opacity: 1 }, Object.assign({ opacity: 0, duration: .14, ease: "power2.in" }, o.to || {}), t);
  };

  // ---------------- 常驻吊牌标题 ----------------
  // el: .tp-hang；o.end = 摆到几秒；o.bumps = 段落切换时弹一下的时间点
  TP.hangTag = (tl, el, o = {}) => {
    el = typeof el === "string" ? document.querySelector(el) : el;
    const t0 = o.start || 0, end = o.end || 30, p = o.period || 1.15;
    tl.set(el, { opacity: 1, rotation: -7 }, t0);
    tl.to(el, { rotation: 4, duration: p, ease: "sine.inOut", yoyo: true, repeat: Math.max(0, Math.floor((end - t0) / p) - 1) }, t0);
    el = typeof el === "string" ? document.querySelector(el) : el;
    const parts = el.querySelectorAll(".bd,.sh");
    (o.bumps || []).forEach(t => ft(tl, parts, { y: -10 }, { y: 0, duration: .35, ease: "back.out(3)" }, t));
  };

  // ---------------- 织唛字幕 ----------------
  // cues: [{text,start,end,keywords?}]；每句第一个关键词做荧光块。花字已经写出的句子不要放进来。
  TP.captions = (tl, box, cues, o = {}) => {
    box = typeof box === "string" ? document.querySelector(box) : box;
    const top = o.top ?? 1196, strip = s => s.replace(/[，。、！？；：,.!?;:]/g, " ").replace(/\s+/g, " ").trim();
    cues.forEach((c, i) => {
      const text = strip(c.text), k = (c.keywords || [])[0];
      let inner;
      if (k && text.includes(k)) {
        const [a, b] = [text.slice(0, text.indexOf(k)), text.slice(text.indexOf(k) + k.length)];
        inner = (a ? `<span class="tx">${a}</span>` : "") + `<span class="kw">${k}</span>` + (b ? `<span class="tx">${b}</span>` : "");
      } else inner = `<span class="tx">${text}</span>`;
      const d = document.createElement("div");
      d.className = "tp-cap"; d.id = (box.id || "cap") + "-" + i; d.style.top = (c.top ?? top) + "px";
      d.innerHTML = `<div class="lb">${inner}</div>`;
      box.appendChild(d);
      tl.set(d, { opacity: 1 }, c.start);
      tl.set(d, { opacity: 0 }, c.end);
      ft(tl, d.firstChild, { scaleX: .6, scaleY: .85, opacity: 0 }, { scaleX: 1, scaleY: 1, opacity: 1, duration: .12, ease: "back.out(2.2)" }, c.start);
      const kw = d.querySelector(".kw");
      if (kw) ft(tl, kw, { scale: 1.5 }, { scale: 1, duration: .16, ease: "back.out(3)" }, c.start + .08);
    });
  };

  // ---------------- 小件 ----------------
  TP.checks = (tl, els, times) => {         // 清单打勾，els 是 .ck 列表
    els = typeof els === "string" ? document.querySelectorAll(els) : els;
    times.forEach((t, i) => els[i] && ft(tl, els[i], { opacity: 0, scale: 2.4 }, { opacity: 1, scale: 1, duration: .16, ease: "back.out(2.5)" }, t));
  };
  TP.meter = (tl, el, t, o = {}) => {       // 指数条：出现 → 一路涨满 → MAX
    el = typeof el === "string" ? document.querySelector(el) : el;
    ft(tl, el, { opacity: 0, y: 40 }, { opacity: 1, y: 0, duration: .16, ease: "back.out(2)" }, t);
    ft(tl, el.querySelector(".fill"), { scaleX: 0 }, { scaleX: 1, duration: o.fill || .3, ease: "power2.in" }, t + .06);
    ft(tl, el.querySelector(".max"), { opacity: 0, scale: 2 }, { opacity: 1, scale: 1, duration: .12, ease: "back.out(3)" }, t + .06 + (o.fill || .3));
  };
  TP.tape = (tl, el, t, o = {}) => {        // 软尺拉出
    tl.set(el, { opacity: 1, rotation: o.rot ?? -2 }, t - .02);
    ft(tl, el, { clipPath: "inset(-20px 100% -20px 0px)" }, { clipPath: "inset(-20px 0% -20px 0px)", duration: o.dur || .5, ease: "power2.inOut" }, t);
  };
  TP.draw = (tl, paths, t, o = {}) =>       // 线条描出（直角、勾）
    ft(tl, paths, { strokeDasharray: o.len || 400, strokeDashoffset: o.len || 400 }, { strokeDashoffset: 0, duration: o.dur || .28, ease: "power2.out" }, t);
  TP.arrows = (tl, a, b, t, o = {}) => {    // 一对箭头：out=往外扯（弹力），in=往里收（显瘦）
    const s = o.mode === "in" ? -1 : 1, d = o.dist || 120;
    ft(tl, a, { x: d * s }, { x: -40 * s, duration: .3, ease: "back.out(2.2)" }, t);
    ft(tl, b, { x: -d * s }, { x: 40 * s, duration: .3, ease: "back.out(2.2)" }, t);
    ft(tl, a, { x: -40 * s }, { x: 0, duration: .3, ease: "sine.inOut", yoyo: true, repeat: (o.n || 2) * 2 - 1 }, t + .3);
    ft(tl, b, { x: 40 * s }, { x: 0, duration: .3, ease: "sine.inOut", yoyo: true, repeat: (o.n || 2) * 2 - 1 }, t + .3);
  };
  TP.rayBurst = (tl, el, t, o = {}) => {    // 放射线：闪一下并转
    tl.set(el, { transformOrigin: "1000px 1000px" }, 0);
    ft(tl, el, { opacity: 0, rotation: 0 }, { opacity: o.peak || .55, rotation: 6, duration: .08, ease: "none" }, t);
    if (o.hold) tl.to(el, { rotation: 6 + 20 * o.hold, duration: o.hold, ease: "none" }, t + .08);
    else tl.to(el, { opacity: 0, rotation: 18, duration: .7, ease: "power2.out" }, t + .08);
  };
  TP.ring = (tl, el, t) => ft(tl, el, { opacity: 1, scale: .2 }, { opacity: 0, scale: 2.6, duration: .55, ease: "power3.out" }, t);
  TP.flash = (tl, el, t, o = {}) => ft(tl, el, { opacity: o.peak || .92 }, { opacity: 0, duration: .2, ease: "power2.out" }, t);
  TP.viewfinder = (tl, el, t, o = {}) => {  // 取景框收紧 + 对焦呼吸
    ft(tl, el, { opacity: 1, scale: 1.45 }, { opacity: 1, scale: 1, duration: .26, ease: "power4.out" }, t);
    if (o.breathe !== false) ft(tl, el, { scale: 1 }, { scale: 1.03, duration: .5, ease: "sine.inOut", yoyo: true, repeat: (o.n || 2) * 2 - 1 }, t + .3);
  };
  TP.blink = (tl, el, t, n = 8) => ft(tl, el, { opacity: 1 }, { opacity: .15, duration: .28, ease: "none", yoyo: true, repeat: n * 2 - 1 }, t);
  TP.pulse = (tl, el, t, o = {}) => ft(tl, el, { scale: 1 }, { scale: o.to || 1.06, duration: o.period || .19, ease: "sine.inOut", yoyo: true, repeat: (o.n || 3) * 2 - 1 }, t);

  // ---------------- 螺纹擦除转场 ----------------
  // el: 全屏 .tp-rib 容器（宿主 z-index 要最高）。竖条从中间往两边织满，再从下收走，全程约 0.65 秒，t+0.25 时全满。
  TP.ribWipe = (tl, el, t, o = {}) => {
    el = typeof el === "string" ? document.querySelector(el) : el;
    const n = o.n || 14, c = o.colors || ["#2B45FF", "#D9FF3B"], w = 1080 / n, mid = (n - 1) / 2;
    let h = "";
    for (let i = 0; i < n; i++) h += `<div class="r" style="left:${(i * w).toFixed(2)}px;width:${(w + 1).toFixed(2)}px;background:${c[i % c.length]}"><i></i></div>`;
    el.innerHTML = h;
    el.querySelectorAll(".r").forEach((r, i) => {
      const d = Math.abs(i - mid);
      ft(tl, r, { scaleY: 0, transformOrigin: "50% 0%" }, { scaleY: 1, duration: .2, ease: "power3.out" }, t + .02 + d * .018);
      ft(tl, r, { scaleY: 1, transformOrigin: "50% 100%" }, { scaleY: 0, duration: .2, ease: "power3.in" }, t + .4 + (mid - d) * .016);
    });
  };

  // ---------------- 放大镜 / 布样 ----------------
  // el: .tp-loupe（里面 .m > .in > <video class="clip">，视频 data-start/data-media-start 和原片同一时刻）
  // o.k 倍数；o.r 半径（方形=半边长）；o.track = [[t,x,y],...] 目标点（1080×1920 画布坐标，跟踪脚本 tools/track.py 生成）或 o.point=[x,y] 固定点
  TP.loupe = (tl, el, t0, t1, o = {}) => {
    el = typeof el === "string" ? document.querySelector(el) : el;
    const inn = el.querySelector(".in"), k = o.k || 1.8, r = o.r || 240;
    const pts = o.track || [[t0, o.point[0], o.point[1]], [t1, o.point[0], o.point[1]]];
    const X = x => r - k * x, Y = y => r - k * Math.min(y, o.maxY || 1700);
    tl.set(inn, { transformOrigin: "0 0", x: X(pts[0][1]), y: Y(pts[0][2]), scale: k }, 0);
    for (let i = 0; i + 1 < pts.length; i++) {
      const [ta, xa, ya] = pts[i], [tb, xb, yb] = pts[i + 1];
      ft(tl, inn, { x: X(xa), y: Y(ya) }, { x: X(xb), y: Y(yb), duration: Math.max(.001, tb - ta), ease: "none" }, ta);
    }
    ft(tl, el, { opacity: 0, scale: .2, rotation: -25 }, { opacity: 1, scale: 1, rotation: 0, duration: .26, ease: "back.out(1.9)" }, t0);
    ft(tl, el, { opacity: 1, scale: 1, rotation: 0 }, { opacity: 0, scale: .3, rotation: 20, duration: .14, ease: "power2.in" }, t1 - .16);
  };
  // 手柄放在背离目标的一侧（ang 弧度，可不给）
  TP.loupeHandle = (el, tx, ty, ang) => {
    el = typeof el === "string" ? document.querySelector(el) : el;
    const r = parseFloat(el.style.width) / 2, cx = parseFloat(el.style.left) + r, cy = parseFloat(el.style.top) + r;  // 位置尺寸写在 style 上
    const a = ang ?? Math.atan2(cy - ty, cx - tx);
    const h = document.createElement("i"); h.className = "hd";
    h.style.left = (r + (r + 56) * Math.cos(a) - 20).toFixed(0) + "px";
    h.style.top = (r + (r + 56) * Math.sin(a) - 75).toFixed(0) + "px";
    h.style.transform = `rotate(${(a * 180 / Math.PI - 90).toFixed(0)}deg)`;
    el.insertBefore(h, el.firstChild);
  };

  // ---------------- 镜头运动（根时间线上的原片包层，不要直接动 <video class="clip">） ----------------
  TP.cam = (tl, sel, o = {}) => {
    tl.set(sel, { transformOrigin: o.origin || "50% 38%", scale: 1, x: 0, y: 0, rotation: 0 }, 0);
    return {
      reset: (t, v = {}) => tl.set(sel, Object.assign({ scale: 1, x: 0, y: 0, rotation: 0 }, v), t),
      push: (t, d, s0 = 1, s1 = 1.05) => ft(tl, sel, { scale: s0 }, { scale: s1, duration: d, ease: "sine.inOut" }, t),
      punch: (t, s = 1.14, back = 1.04, d = 1) => { tl.set(sel, { scale: s }, t); tl.to(sel, { scale: back, duration: d, ease: "power2.out" }, t + .04); },
      shove: (t, v = { x: -90, s: 1.1 }) => { tl.set(sel, { scale: v.s || 1.1, x: v.x || 0, y: v.y || 0 }, t); tl.to(sel, { scale: 1, x: 0, y: 0, duration: .32, ease: "power3.out" }, t); },
      whip: (t, dir = 1) => { tl.set(sel, { x: 160 * dir, rotation: 2 * dir, scale: 1.06 }, t); tl.to(sel, { x: 0, rotation: 0, scale: 1, duration: .28, ease: "power3.out" }, t); },
      shake: (t, v = {}) => { tl.set(sel, { scale: v.s || 1.14 }, t); tl.to(sel, { x: v.amp || 16, rotation: .6, duration: .04, ease: "none", yoyo: true, repeat: (v.n || 5) * 2 - 1 }, t); tl.set(sel, { x: 0, rotation: 0 }, t + (v.n || 5) * .08); },
    };
  };

  window.TP = TP;
})();
