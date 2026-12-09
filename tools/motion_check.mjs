// 动作体检：在浏览器里把片子跑起来，读出每一个 GSAP 动画，按“底座”要求逐条查。
// 由 tools/check_draft.py 调用（它负责起预览服务）。也可单独用：
//   node tools/motion_check.mjs <预览页地址> [--bpm 120 --offset 0] [--beats beats.json]
// 输出 JSON：{ failures:[], warnings:[], stats:{} }。只读，不改工程。
import { createRequire } from 'module';
import fs from 'fs';
import path from 'path';

const args = process.argv.slice(2);
const url = args[0];
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const hfDir = process.env.KV_HF_DIR;
const req = createRequire(path.join(hfDir, 'package.json'));
const ppPath = req.resolve('puppeteer-core');
const puppeteer = (await import(ppPath)).default;

let beatTimes = null;
if (opt('--beats')) {
  try {
    const b = JSON.parse(fs.readFileSync(opt('--beats'), 'utf8'));
    beatTimes = b.filmBeats || b.beats || null;
  } catch { beatTimes = null; }
} else if (opt('--bpm')) {
  const bpm = +opt('--bpm'), off = +(opt('--offset', '0'));
  beatTimes = []; for (let t = off; t < 600; t += 60 / bpm) beatTimes.push(+t.toFixed(4));
}

const browser = await puppeteer.launch({ executablePath: process.env.KV_CHROME, headless: true, args: ['--no-sandbox', '--autoplay-policy=no-user-gesture-required'] });
const page = await browser.newPage();
await page.setViewport({ width: 1920, height: 1080 });
await page.goto(url, { waitUntil: 'networkidle2', timeout: 90000 });
await page.waitForFunction(() => window.__timelines && window.__timelines.main && window.__player, { timeout: 60000 });
await new Promise(r => setTimeout(r, 1500));
// 窗口按片子画幅开（竖屏 1080×1920 等），否则画面下半截在窗口外，量不到
const frame = await page.evaluate(() => { const r = document.querySelector('[data-composition-id="main"]'); return { w: +(r && r.getAttribute('data-width')) || 1920, h: +(r && r.getAttribute('data-height')) || 1080 }; });
await page.setViewport({ width: frame.w, height: frame.h });
await new Promise(r => setTimeout(r, 1500));

// ---- 1. 读出所有动画（全片时间）----
// 引擎按需装载场景：播放头走到哪段，才把那段放进页面、注册它的时间线。所以从头到尾每 0.5 秒跳一次，逐段读。
// 元素用“场景名:在场景里的序号”标识，场景被卸下再装回也能找回来。
await page.evaluate(() => {
  window.__kvLocate = (sid) => {
    const [k, idx] = sid.split(':');
    const roots = document.querySelectorAll(`[data-composition-id="${k}"]`);
    const root = roots[roots.length - 1]; if (!root) return null;
    return root.querySelectorAll('*')[+idx] || null;
  };
  // 跳两次：第一次跳进还没装载的段时，段刚装上、它的时间线还没走到这个时间点，读到的是元素的默认样子
  window.__kvSeek = async (t) => {
    for (let i = 0; i < 2; i++) {
      await window.__player.seek(t);
      if (window.__hfWaitForSeekCompletion) { try { await window.__hfWaitForSeekCompletion(); } catch {} }
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
    }
  };
});
const meta = await page.evaluate(() => {
  const rootEl = document.querySelector('[data-composition-id="main"]');
  const dur = (window.__timelines.main && window.__timelines.main.duration()) || +(rootEl && rootEl.getAttribute('data-duration')) || 0;
  const hosts = [...document.querySelectorAll('[data-composition-src], [data-composition-id][data-start]')].filter(h => h.getAttribute('data-composition-id') !== 'main').map(h => ({ k: h.getAttribute('data-composition-id'), start: +h.getAttribute('data-start') || 0, dur: +h.getAttribute('data-duration') || 0 }));
  return { dur: Math.max(dur, +(rootEl && rootEl.getAttribute('data-duration')) || 0), hosts };
});
const seen = new Set(), tweens = [], mediaAll = [], hostTimes = {};
for (let t = 0.05; t < meta.dur; t += 0.5) {
  const got = await page.evaluate(async (t, seenArr) => {
    await window.__kvSeek(t);
    const main = window.__timelines.main;
    const absStart = (a) => { let s = a.startTime(), p = a.parent; while (p && p !== main && p.parent) { s += p.startTime(); p = p.parent; } return s; };
    const easeName = (e) => e == null ? 'power1.out' : (typeof e === 'string' ? e : (e.name || 'custom'));
    const out = { tweens: [], media: [], hosts: {} };
    Object.keys(window.__timelines).filter(k => k !== 'main' && !seenArr.includes(k)).forEach(k => {
      const tl = window.__timelines[k];
      const roots = document.querySelectorAll(`[data-composition-id="${k}"]`); const root = roots[roots.length - 1];
      if (!root) return;
      const all = [...root.querySelectorAll('*')];
      const sid = (el) => { const i = all.indexOf(el); return i >= 0 ? k + ':' + i : null; };
      const desc = (el) => {
        const id = el.id ? '#' + el.id : '';
        const cls = typeof el.className === 'string' && el.className ? '.' + el.className.trim().split(/\s+/)[0] : '';
        const txt = (el.textContent || '').trim();
        const fs = parseFloat(getComputedStyle(el).fontSize) || 0;
        const isText = txt.length > 0 && txt.length < 60 && el.querySelectorAll('img,video,canvas').length === 0 && fs >= 28;
        const W = +root.getAttribute('data-width') || innerWidth, H = +root.getAttribute('data-height') || innerHeight;
        return { label: (el.tagName || '').toLowerCase() + id + cls + (txt ? ' “' + txt.slice(0, 12) + '”' : ''), text: isText, fs, area: (el.offsetWidth * el.offsetHeight) / (W * H) };
      };
      out.hosts[k] = { start: absStart(tl), end: absStart(tl) + tl.duration() };
      const localStart = (a, top) => { let s = a.startTime(), p = a.parent; while (p && p !== top) { s += p.startTime(); p = p.parent; } return s; };   // 段内时间，段的起点后面按页面上的 data-start 加
      tl.getChildren(true, true, false).forEach(tw => {
        const v = tw.vars || {};
        const keys = Object.keys(v).filter(x => !['duration', 'ease', 'immediateRender', 'parent', 'startAt', 'overwrite', 'delay', 'stagger', 'data', 'id', 'callbackScope', 'onComplete', 'onStart', 'onUpdate', 'lazy', 'runBackwards', 'svgOrigin', 'transformOrigin'].includes(x));
        const targets = tw.targets();
        const st = v.stagger ? (typeof v.stagger === 'number' ? v.stagger : (v.stagger.each || 0)) : 0;
        targets.forEach((el, i) => {
          if (!el || !el.nodeType) return;
          const id = sid(el); if (!id) return;
          out.tweens.push({ scene: k, el: id, ...desc(el), start: +(localStart(tw, tl) + i * st).toFixed(3), dur: +tw.duration().toFixed(3), ease: easeName(v.ease), props: keys,
            from: v.startAt ? Object.keys(v.startAt).filter(x => !['duration', 'repeat', 'overwrite', 'delay', 'ease', 'immediateRender'].includes(x)).reduce((o, x) => (o[x] = v.startAt[x], o), {}) : null,
            to: keys.reduce((o, x) => (o[x] = typeof v[x] === 'number' || typeof v[x] === 'string' ? v[x] : null, o), {}),
            constant: v.data === 'constant', staggered: st > 0, n: targets.length });
        });
      });
      root.querySelectorAll('video, img').forEach(m => {
        const W = +root.getAttribute('data-width') || innerWidth, H = +root.getAttribute('data-height') || innerHeight;
        const big = (m.offsetWidth * m.offsetHeight) >= W * H * 0.15 || (m.tagName === 'VIDEO' || m.tagName === 'IMG') && m.clientWidth >= W * 0.5;
        if (!big) return;
        const chain = []; let n = m; for (let j = 0; j < 7 && n && n !== root.parentElement; j++) { const id = sid(n); if (id) chain.push(id); n = n.parentElement; }
        const css = getComputedStyle(m).animationName;
        out.media.push({ scene: k, chain, css: !!(css && css !== 'none'), label: (m.tagName.toLowerCase() + ' ' + (m.getAttribute('src') || '').split('/').pop()).slice(0, 60) });
      });
    });
    return out;
  }, t, [...seen]);
  Object.keys(got.hosts).forEach(k => { seen.add(k); hostTimes[k] = got.hosts[k]; });
  tweens.push(...got.tweens); mediaAll.push(...got.media);
}
const hm = new Map();
Object.keys(hostTimes).forEach(k => hm.set(k, { k, ...hostTimes[k] }));
// 段的起点以页面上写的 data-start 为准（引擎按需装载的段，读到的时间线起点会偏）
meta.hosts.forEach(h => { const o = hm.get(h.k); const d = h.dur || (o ? o.end - o.start : 0); hm.set(h.k, { k: h.k, start: h.start, end: h.start + d }); });
const hosts = [...hm.values()];
const hostOf = Object.fromEntries(hosts.map(h => [h.k, h.start]));
tweens.forEach(t => { t.start = +(t.start + (hostOf[t.scene] || 0)).toFixed(3); });
// 面积在段真正显示时再量一次：刚装载、还没轮到它的段，元素量出来是 0
for (const h of hosts) {
  const els = [...new Set(tweens.filter(t => t.scene === h.k).map(t => t.el))];
  if (!els.length) continue;
  const areas = await page.evaluate(async (els, t) => {
    await window.__kvSeek(t);
    return els.map(sid => { const el = window.__kvLocate(sid); if (!el) return null;
      const root = el.closest('[data-composition-id]'); const W = +(root && root.getAttribute('data-width')) || innerWidth, H = +(root && root.getAttribute('data-height')) || innerHeight;
      return (el.offsetWidth * el.offsetHeight) / (W * H); });
  }, els, Math.min(meta.dur - 0.05, h.start + Math.min(0.5, (h.end - h.start) / 2)));
  const am = Object.fromEntries(els.map((e, i) => [e, areas[i]]));
  tweens.forEach(t => { if (t.scene === h.k && am[t.el] != null && am[t.el] > t.area) t.area = am[t.el]; });
}
const data = { tweens, hosts, duration: meta.dur, media: mediaAll };

const failures = [], warnings = [];
// tl.set(起始态) + tl.to(终态) 和 fromTo 是同一回事：把前面 set 的值补成这个动画的起点，不然入场一个都认不出来
const sets = data.tweens.filter(t => t.dur === 0);
data.tweens.forEach(t => {
  if (t.dur <= 0 || t.from) return;
  const from = {};
  sets.filter(s => s.el === t.el && s.start <= t.start + 1e-3).sort((a, b) => a.start - b.start)
    .forEach(s => t.props.forEach(p => { if (p in s.to) from[p] = s.to[p]; }));
  data.tweens.filter(o => o !== t && o.dur > 0 && o.el === t.el && o.start + o.dur <= t.start + 1e-3)
    .forEach(o => t.props.forEach(p => { if (p in o.to) delete from[p]; }));   // 中间已经被别的动画改过的属性，不算起点
  if (Object.keys(from).length) t.from = from;
});
const T = data.tweens.filter(t => t.dur > 0);
const mmss = (t) => { const m = Math.floor(t / 60), s = t - m * 60; return `${m}:${s.toFixed(1).padStart(4, '0')}`; };
const LINEAR = new Set(['none', 'linear', 'power0', 'power0.none', 'Linear.easeNone', 'none.none']);
const MOVE = ['x', 'y', 'xPercent', 'yPercent', 'scale', 'scaleX', 'scaleY', 'left', 'top', 'width', 'height'];

// ---- 规则 1：移动、缩放用了匀速 ----
const linBad = T.filter(t => LINEAR.has(t.ease) && t.props.some(p => MOVE.includes(p)) && !t.constant && t.dur >= 0.12 && t.dur < 2.5);
if (linBad.length) {
  const ex = linBad.slice(0, 4).map(t => `${mmss(t.start)} ${t.label}（${t.dur}s）`).join('；');
  failures.push(`匀速移动 ${linBad.length} 处：移动、缩放要两头缓（S 曲线或 expo.out），不能匀速起停。例：${ex}。真要匀速的（整排横移、播放头）给动画加 data:'constant'`);
}

// ---- 入场：从透明、从偏移、从模糊进来的 ----
const isEntrance = (t) => t.from && (t.from.opacity === 0 || t.from.yPercent !== undefined || (typeof t.from.filter === 'string' && /blur/.test(t.from.filter)) || t.from.clipPath !== undefined || (t.from.scale !== undefined && t.to.scale === 1));
const ent = T.filter(isEntrance);

// ---- 规则 2：入场前就已经显示（先出现、消失、再入场）----
const checkList = ent.filter(t => t.from.opacity === 0 && t.start > 0.08).slice(0, 160);
const early = [];
for (const t of checkList) {
  const host = data.hosts.find(h => h.k === t.scene);
  const at = Math.max(host ? host.start + 0.02 : 0, t.start - 0.05);
  if (at >= t.start - 0.01) continue;
  const vis = await page.evaluate(async (sid, at) => {
    await window.__kvSeek(at);
    const el = window.__kvLocate(sid);
    if (!el) return 0;
    let o = 1, n = el;
    while (n && n.nodeType === 1) { const cs = getComputedStyle(n); if (cs.display === 'none' || cs.visibility === 'hidden') return 0; o *= parseFloat(cs.opacity); n = n.parentElement; }
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2 || r.right < 0 || r.bottom < 0 || r.left > innerWidth || r.top > innerHeight) return 0;
    return o;
  }, t.el, at);
  if (vis > 0.05) early.push(`${mmss(at)} ${t.label}`);
}
if (early.length) failures.push(`入场前就已经显示 ${early.length} 处（会先出现、消失、再入场）：${early.slice(0, 4).join('；')}。入场的起始状态要在建时间线时就设好（gsap.set），或元素默认隐藏`);

// ---- 规则 3：入场太快 / 太慢 ----
const tooFast = ent.filter(t => t.dur < 0.12 && !t.staggered);
const tooSlow = ent.filter(t => t.dur > 1.5 && !t.constant);
if (tooFast.length) warnings.push(`入场太快 ${tooFast.length} 处（<0.12 秒，像闪一下）：${tooFast.slice(0, 3).map(t => mmss(t.start) + ' ' + t.label).join('；')}`);
if (tooSlow.length) warnings.push(`入场太慢 ${tooSlow.length} 处（>1.5 秒，拖）：${tooSlow.slice(0, 3).map(t => mmss(t.start) + ' ' + t.label).join('；')}`);

// ---- 规则 4：一群东西同时出发、同时到达 ----
const groups = new Map();
ent.filter(t => !t.staggered).forEach(t => { const k = Math.round(t.start * 30) + '|' + Math.round(t.dur * 30) + '|' + t.ease; if (!groups.has(k)) groups.set(k, new Set()); groups.get(k).add(t.el); });
const sync = [...groups.entries()].filter(([, s]) => s.size >= 4);
if (sync.length) warnings.push(`同时出发同时到达 ${sync.length} 组（4 个以上元素一模一样地进场，显得机械）：${sync.slice(0, 3).map(([k, s]) => mmss(+k.split('|')[0] / 30) + ' ' + s.size + ' 个').join('；')}。加错峰（stagger 0.04–0.12 秒）`);

// ---- 规则 5：全片入场只用一种动法 ----
const sig = (t) => Object.keys(t.from).sort().join('+') + '/' + t.ease;
const sc = new Map(); ent.forEach(t => sc.set(sig(t), (sc.get(sig(t)) || 0) + 1));
const top = [...sc.entries()].sort((a, b) => b[1] - a[1])[0];
if (ent.length >= 8 && top && top[1] / ent.length > 0.7) warnings.push(`入场几乎都是同一种动法（${top[0]} 占 ${Math.round(top[1] / ent.length * 100)}%）：每段换一种入场（整体稍大落定、逐字升起、模糊显现、遮罩划出……）`);

// ---- 规则 6：字落定后还在飘 ----
const drift = T.filter(t => t.text && t.dur > 2 && t.props.some(p => ['x', 'y', 'scale'].includes(p)) && !t.constant);
if (drift.length) warnings.push(`字落定后还在慢慢动 ${drift.length} 处：${drift.slice(0, 3).map(t => mmss(t.start) + ' ' + t.label).join('；')}。标题落定后要静止，动的应该是镜头或背景`);

// ---- 规则 7：主要动作对不对拍 ----
let beatShare = null;
if (beatTimes && beatTimes.length) {
  const hits = ent.filter(t => t.dur <= 0.6 && !t.staggered);
  const near = (x) => beatTimes.reduce((m, b) => Math.min(m, Math.abs(b - x)), 1e9);
  // 动作提前 0–0.19 秒起步、落在拍上也算对齐
  const ok = hits.filter(t => near(t.start) <= 2 / 30 || near(t.start + Math.min(t.dur, 0.19)) <= 2 / 30);
  beatShare = hits.length ? ok.length / hits.length : null;
  if (hits.length >= 6 && beatShare < 0.5) warnings.push(`主要动作大多没落在拍上（对上 ${Math.round(beatShare * 100)}%）：入场、切换的起点放在节拍表的拍点上（提前 1–5 帧起步）`);
}

// ---- 规则 9：动作太少（素材自己在动不算；每秒平均不到 0.5 个动画就是“画面 + 一行字”的幻灯片）----
const movers = T.filter(t => !t.constant);
const perSec = movers.length / Math.max(1, data.duration);
if (perSec < 0.5) failures.push(`动作太少：${data.duration.toFixed(0)} 秒只有 ${movers.length} 个动画（每秒 ${perSec.toFixed(2)} 个）。画面变化全靠素材自己在动，看起来就是一页页幻灯片——每段要有镜头推拉、字的入场、标注、转场`);
else if (perSec < 1) warnings.push(`动作偏少：每秒 ${perSec.toFixed(2)} 个动画，节奏可能偏平`);

// ---- 规则 10：素材没参与动作（视频、图片和它外面几层都没有推拉、缩放、裁切）----
const TF = new Set(['x', 'y', 'xPercent', 'yPercent', 'scale', 'scaleX', 'scaleY', 'rotation', 'clipPath', 'left', 'top']);
// 只算“看得出来”的动：缩放变化 ≥ 4%、位移 ≥ 画面 3%、或者裁切变化（1.02→1 这种微动不算）
const num = (v) => (typeof v === 'number' ? v : parseFloat(v));
const big = (t) => {
  const f = t.from || {}, o = t.to || {};
  if ('clipPath' in f || 'clipPath' in o) return true;
  for (const k of ['scale', 'scaleX', 'scaleY']) if (k in f || k in o) { const a = num(f[k] ?? 1), b = num(o[k] ?? 1); if (Math.abs(a - b) >= 0.04) return true; }
  for (const k of ['x', 'y', 'left', 'top']) if (k in f || k in o) { const a = num(f[k] ?? 0), b = num(o[k] ?? 0); if (Math.abs(a - b) >= 0.03 * 1080) return true; }
  for (const k of ['xPercent', 'yPercent']) if (k in f || k in o) { const a = num(f[k] ?? 0), b = num(o[k] ?? 0); if (Math.abs(a - b) >= 3) return true; }
  if (t.dur >= 2.5 && t.constant) return true;
  return false;
};
const animated = new Set(T.filter(big).map(t => t.el));
const media = data.media.map(m => ({ ...m, moved: m.css || m.chain.some(id => animated.has(id)) }));
const still = media.filter(m => !m.moved);
if (media.length >= 3 && still.length / media.length > 0.6) failures.push(`素材没参与动作：${media.length} 个大画面素材里 ${still.length} 个从头到尾没有推拉、缩放、裁切（${still.slice(0, 3).map(m => m.label).join('；')}）。真实素材要参与动作：被镜头推进去、被标注、被拆开，不是铺在底下垫字`);
else if (still.length >= 2) warnings.push(`有 ${still.length} 个大画面素材一直没动：${still.slice(0, 3).map(m => m.label).join('；')}`);

// ---- 规则 11：每段同一个版式（主字位置、大小每段都一样）+ 转场全是硬切 + 落版太长 ----
const scenes = data.hosts.filter(h => h.end - h.start >= 1).sort((a, b) => a.start - b.start);
const looks = [];
for (const h of scenes) {
  const t = Math.min(h.end - 0.1, h.start + (h.end - h.start) * 0.6);
  const lk = await page.evaluate(async (t) => {
    await window.__kvSeek(t);
    let best = null;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
    while ((n = walker.nextNode())) {
      if (n.textContent.trim().length < 2) continue;
      const el = n.parentElement; let o = 1, q = el;
      while (q && q.nodeType === 1) { const cs = getComputedStyle(q); if (cs.display === 'none' || cs.visibility === 'hidden') { o = 0; break; } o *= parseFloat(cs.opacity); q = q.parentElement; }
      if (o < 0.5) continue;
      const rg = document.createRange(); rg.selectNodeContents(n); const rc = rg.getBoundingClientRect();
      if (rc.width < 2 || rc.bottom < 0 || rc.top > innerHeight) continue;
      if (rc.top < 0 || rc.bottom > innerHeight || rc.left < 0 || rc.right > innerWidth) continue;   // 还在遮罩里没升起来、半截在画外的不算
      const area = rc.width * rc.height;
      if (!best || area > best.a) best = { x: rc.left / innerWidth, y: rc.top / innerHeight, h: rc.height / innerHeight, a: area };
    }
    return best;
  }, t);
  if (lk) looks.push({ ...lk, t });
}
let run = 1, worst = 1, runEnd = 0;
for (let i = 1; i < looks.length; i++) {
  const a = looks[i - 1], b = looks[i];
  const same = Math.abs(a.x - b.x) < 0.03 && Math.abs(a.y - b.y) < 0.12 && Math.abs(a.h - b.h) / Math.max(a.h, b.h) < 0.45;   // 同一个边距、差不多的位置和字号
  run = same ? run + 1 : 1; if (run > worst) { worst = run; runEnd = b.t; }
}
if (worst >= 4) failures.push(`每段都是同一个版式：连续 ${worst} 段主字的位置、大小几乎一样（到 ${mmss(runEnd)}）。“换素材 + 同一位置一行字”就是翻页 PPT——版式要变（满屏大字、贴着产品的标注、数字放大、字和画面互动），段与段之间要有东西接过去`);
const cuts = scenes.slice(1).map(h => h.start);
if (cuts.length >= 3) {
  // 算转场的：整幅画面级别的东西（面积 ≥ 半屏）在切点前后 0.7 秒内淡入淡出、裁切、模糊、位移，或者大幅缩放
  const trans = (t) => t.area >= 0.5 && t.dur >= 0.12 && (['opacity', 'clipPath', 'filter', 'x', 'y', 'xPercent', 'yPercent'].some(p => t.props.includes(p)) || (t.props.includes('scale') && Math.abs(num((t.from || {}).scale ?? 1) - num((t.to || {}).scale ?? 1)) >= 0.15));
  const soft = cuts.filter(c => T.some(t => Math.abs(t.start - c) < 0.7 && trans(t)));
  if (soft.length / cuts.length < 0.34) warnings.push(`转场几乎全是硬切（${cuts.length} 处里只有 ${soft.length} 处有过渡动作）：硬切最多占三分之一，其余用推进、划过、扎进、甩切、上一镜的东西变成下一镜`);
}
const lastScene = scenes.length >= 3 ? scenes[scenes.length - 1] : null;
if (lastScene && (lastScene.end - lastScene.start > 5.5 || (lastScene.end - lastScene.start) / data.duration > 0.22)) warnings.push(`最后一段太长：${(lastScene.end - lastScene.start).toFixed(1)} 秒（占全片 ${Math.round((lastScene.end - lastScene.start) / data.duration * 100)}%）。落版 3–4.5 秒就够`);

// ---- 规则 8：满屏小字看不清（按实际显示大小算，含镜头缩放）----
const tail = Math.min(4, data.duration * 0.2);
const smallAt = [], tinyHits = new Map(), fontHits = new Map();
const stepN = Math.min(160, Math.ceil(data.duration / 0.5));
for (let i = 0; i < stepN; i++) {
  const t = Math.min(data.duration - 0.05, 0.25 + i * 0.5);
  const r = await page.evaluate(async (t) => {
    await window.__kvSeek(t);
    const H = innerHeight;
    let small = 0, total = 0; const tiny = [], fonts = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = walker.nextNode())) {
      const txt = n.textContent.replace(/\s+/g, '');
      if (!txt.length) continue;
      const el = n.parentElement; if (!el || el.closest('script,style')) continue;
      let o = 1, q = el;
      while (q && q.nodeType === 1) { const cs = getComputedStyle(q); if (cs.display === 'none' || cs.visibility === 'hidden') { o = 0; break; } o *= parseFloat(cs.opacity); q = q.parentElement; }
      if (o < 0.5) continue;
      const range = document.createRange(); range.selectNodeContents(n);
      const rects = [...range.getClientRects()].filter(rc => rc.width > 1 && rc.bottom > 0 && rc.top < H && rc.right > 0 && rc.left < innerWidth);
      if (!rects.length) continue;
      const fam = getComputedStyle(el).fontFamily.split(',')[0].trim().replace(/^["']|["']$/g, '');
      const kind = /[\u3400-\u9fff]/.test(txt) ? 'cn' : /[A-Za-z0-9]/.test(txt) ? 'en' : '';
      if (kind) fonts.push(fam + '|' + kind);
      if (txt.length < 2) continue;
      const hgt = Math.min(...rects.map(rc => rc.height)) / 1.25 * (1080 / H);   // 行高约 1.2–1.3 倍字号
      total += txt.length; if (hgt < 22) small += txt.length;
      const short = Math.min(...rects.map(rc => rc.height)) / 1.25 * (1080 / Math.min(innerWidth, H));   // 按短边算：竖屏手机上看的大小
      if (txt.length >= 4 && short < 30) tiny.push(txt.slice(0, 14));
    }
    return { small, total, tiny, fonts: [...new Set(fonts)] };
  }, t);
  r.tiny.forEach(x => tinyHits.set(x, (tinyHits.get(x) || 0) + 1));
  r.fonts.forEach(x => fontHits.set(x, (fontHits.get(x) || 0) + 1));
  if (t > data.duration - tail) continue;
  if (r.total >= 30 && r.small / r.total >= 0.6) smallAt.push(t);
}
// 连续 1.5 秒以上才算
const runs = []; let s0 = null, prev = null;
smallAt.forEach(t => { if (s0 === null) { s0 = t; } else if (t - prev > 0.55) { runs.push([s0, prev]); s0 = t; } prev = t; });
if (s0 !== null) runs.push([s0, prev]);
const longRuns = runs.filter(([a, b]) => b - a >= 1.5);
if (longRuns.length) failures.push(`满屏小字看不清 ${longRuns.length} 段：${longRuns.slice(0, 3).map(([a, b]) => mmss(a) + '–' + mmss(b)).join('；')}（画面上大部分字显示不到 22 像素）。界面、文档这类画面要推近到字看得清，或者少放字、放大字`);

// 个别小字：手机上看不清的说明字、联系方式（停留 1 秒以上的才算）
const tinyList = [...tinyHits].filter(([, n]) => n >= 2).map(([x]) => x);
if (tinyList.length) warnings.push(`小字看不清 ${tinyList.length} 处（手机上显示不到 30 像素，约 11 号字以下）：${tinyList.slice(0, 4).map(x => '“' + x + '”').join('、')}。要让人读的放大到 36 像素以上；只是装饰的可以不管`);

// ---- 规则 9：字体太多 / 全片只有默认字体 ----
// 配方的字体角色（KVHeavy 等）换字后叫 KVHeavy__<字体id>；按字体清单换成字体名，同一款字的不同字重算一种
const here = path.dirname(new URL(import.meta.url).pathname);
const fontName = {};
for (const f of [path.join(here, '..', 'templates', '字体', '字体清单.json'), path.join(here, '..', 'local', 'fonts', '我的字体.json')]) {
  try { const j = JSON.parse(fs.readFileSync(f, 'utf8')); (j.fonts || j).forEach(e => { if (e && e.id) fontName[e.id.replace(/[^A-Za-z0-9_]/g, '_')] = e.name || e.id; }); } catch (e) { /* 没有就按原名 */ }
}
const DEFAULT_FACE = { KVHeavy: '思源黑体', KVBold: '思源黑体', KVRegular: '思源黑体', KVSerif: '思源宋体', KVCute: '站酷庆科黄油体', KVEn: 'Anton', KVSmiley: '得意黑' };
const faceOf = (fam) => { const m = fam.match(/^(\w+?)__(\w+)$/); if (m) return fontName[m[2]] || m[2]; return DEFAULT_FACE[fam] || fam; };
const used = { cn: new Map(), en: new Map() };
for (const [k, n] of fontHits) { const [fam, kind] = k.split('|'); const f = faceOf(fam); used[kind].set(f, (used[kind].get(f) || 0) + n); }
const listOf = (m) => [...m].sort((a, b) => b[1] - a[1]).map(([f]) => f);
const cnFaces = listOf(used.cn), enFaces = listOf(used.en);
if (cnFaces.length > 3 || enFaces.length > 2) warnings.push(`字体太多：中文 ${cnFaces.length} 种（${cnFaces.join('、')}），英文和数字 ${enFaces.length} 种（${enFaces.join('、')}）。一条片中文 2–3 种、英文 1–2 种就够，多了显得乱：同一个作用（大标题、花字、小英文）全片用同一款字`);
if (cnFaces.length && cnFaces.every(f => /^思源/.test(f))) warnings.push(`中文全是默认的思源字体，画面偏“系统默认”：标题、花字换一款有性格的字（python3 tools/fonts.py list 看字体清单，fonts.py use 定全片字体）`);

await browser.close();
console.log(JSON.stringify({ failures, warnings, stats: { 动画数: T.length, 入场数: ent.length, 对拍比例: beatShare == null ? null : +beatShare.toFixed(2), 片长: +data.duration.toFixed(2), 中文字体: cnFaces, 英文字体: enFaces } }, null, 1));
