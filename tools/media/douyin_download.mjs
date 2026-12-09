#!/usr/bin/env node
/**
 * 抖音视频和图文作品下载（视频无水印，用本机 Chrome/Edge 过页面签名）。平时用统一入口 download.py，它会调用本脚本。
 * 图文作品（一组图片）：全部图片下到 <out>/<标题>-douyin-<id>/01.jpg 02.jpg …，同目录写 文案.txt；
 * 张数、宽高来自作品详情（和页面“3/12”一致），下完核对，少了会在结果里标 incomplete 并写警告。
 *
 * 用法：
 *   node tools/media/douyin_download.mjs "<链接或分享文本>" [更多链接…] --out <目录或 .mp4>
 *   node tools/media/douyin_download.mjs "<链接>" <目录或 .mp4>          （旧写法，照样能用）
 *   node tools/media/douyin_download.mjs --setup                          （首次准备：开独立窗口，你过一次验证后关掉窗口）
 *
 * 选项：
 *   --profile <目录>   独立浏览器配置目录，默认 <Kvideo>/local/browser-profile/douyin（不进 git、不随分发）
 *   --quality 1080     最高清晰度（短边像素），默认 1080
 *   --wait <秒>        遇到验证时开窗口等你处理的最长时间，默认 180
 *   --no-window        遇到验证不开窗口，直接停下报原因
 *   --headed           一开始就用有窗口模式
 *   --cookies-out <文件>  结束时把独立配置目录里的抖音 Cookie 导出成 cookies.txt（给 yt-dlp 兜底，调用方用完要删）
 *   --json             最后一行输出 KV_RESULT {...}，给 download.py 读
 *
 * 规矩：不破解验证码；不使用、不读取、不重启你日常的 Chrome 配置；不替你登录。
 * 退出码：0 全部成功；2 需要你处理（验证/登录）；3 作品本身不可下（已删除/不可见）；1 其他错误（含图文没下全）。
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chrome } from './chrome.mjs';
import { extractUrls, isDouyinUrl, idFromUrl, classifyPage, decide, pickPlayUrl, safeName, cookiesToNetscape, noteImages, noteCaption, sniffImageExt, MESSAGES } from './douyin_core.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const KV = path.resolve(HERE, '..', '..');
export const DEFAULT_PROFILE = path.join(KV, 'local', 'browser-profile', 'douyin');

class KvError extends Error { constructor(kind, msg) { super(msg || MESSAGES[kind] || kind); this.kind = kind; } }

const log = (...a) => console.error('[抖音下载]', ...a);

function parseArgs(argv) {
  const o = {inputs: [], out: '', profile: DEFAULT_PROFILE, quality: 1080, wait: 180, window: true, headed: false, json: false, cookiesOut: '', setup: false};
  const pos = [];
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--out') o.out = argv[++i];
    else if (a === '--profile') o.profile = path.resolve(argv[++i]);
    else if (a === '--quality') o.quality = parseInt(String(argv[++i]).replace(/p$/i, ''), 10) || 1080;
    else if (a === '--wait') o.wait = Math.max(0, parseInt(argv[++i], 10) || 0);
    else if (a === '--no-window') o.window = false;
    else if (a === '--headed') o.headed = true;
    else if (a === '--json') o.json = true;
    else if (a === '--cookies-out') o.cookiesOut = argv[++i];
    else if (a === '--setup') o.setup = true;
    else pos.push(a);
  }
  // 旧写法：最后一个位置参数不含链接 → 当输出路径
  if (!o.out && pos.length >= 2 && !extractUrls(pos[pos.length - 1]).length) o.out = pos.pop();
  for (const p of pos) {
    const urls = extractUrls(p);
    if (!urls.length) o.inputs.push({raw: p, url: ''});
    for (const u of urls) o.inputs.push({raw: p, url: u});
  }
  return o;
}

async function loadPlaywright() {
  try { return (await import('playwright-core')).chromium; } catch { throw new KvError('no_playwright'); }
}

/** 启动持久化的独立配置目录。目录被占用时给清楚的提示，不去动别的进程。 */
async function launch(chromium, profile, headed) {
  let exe;
  try { exe = chrome(); } catch { throw new KvError('no_browser'); }
  fs.mkdirSync(profile, {recursive: true});
  try {
    const ctx = await chromium.launchPersistentContext(profile, {
      executablePath: exe, headless: !headed, viewport: headed ? null : {width: 1280, height: 860},
      args: ['--no-first-run', '--no-default-browser-check', '--disable-blink-features=AutomationControlled', '--disk-cache-size=52428800'],
    });
    return ctx;
  } catch (e) {
    if (/ProcessSingleton|SingletonLock|profile.*in use|user data directory is already in use/i.test(String(e.message))) throw new KvError('profile_busy');
    throw e;
  }
}

/** 无头模式的 UA 里带 HeadlessChrome，很容易被当成机器人；换成同版本的普通 Chrome 标识 */
async function fixUserAgent(ctx, page) {
  try {
    const ua = await page.evaluate(() => navigator.userAgent);
    if (/HeadlessChrome/.test(ua)) {
      const cdp = await ctx.newCDPSession(page);
      await cdp.send('Network.setUserAgentOverride', {userAgent: ua.replace('HeadlessChrome', 'Chrome')});
    }
  } catch { /* 拿不到就算了 */ }
}

async function watch(ctx, url) {
  const page = ctx.pages()[0] || await ctx.newPage();
  await fixUserAgent(ctx, page);
  const seen = {detail: null, filterMsg: '', streamUrl: '', byId: {}};
  page.on('response', async res => {
    const u = res.url();
    try {
      if (u.includes('/aweme/v1/web/aweme/detail/')) {
        const j = await res.json();
        if (j?.aweme_detail) seen.detail = j.aweme_detail;
        else if (j?.filter_detail) seen.filterMsg = j.filter_detail.detail_msg || j.filter_detail.filter_reason || '作品不可见';
      } else if (u.includes('/aweme/v1/web/aweme/post/')) {
        // 图文页面不触发详情接口，但会顺带加载作者的作品列表，里面常有这一条：留着当备用来源
        const j = await res.json();
        for (const a of j?.aweme_list || []) if (a?.aweme_id) seen.byId[a.aweme_id] = a;
      } else if (!seen.streamUrl && /douyinvod\.com|\/aweme\/v1\/play\//.test(u) && (res.headers()['content-type'] || '').startsWith('video')) {
        seen.streamUrl = u;
      }
    } catch { /* 流媒体响应读不了正文，忽略 */ }
  });
  try {
    await page.goto(url, {waitUntil: 'domcontentloaded', timeout: 30000});
  } catch (e) {
    if (/ERR_NAME_NOT_RESOLVED|ERR_INTERNET_DISCONNECTED|ERR_CONNECTION|ERR_TIMED_OUT|net::/i.test(e.message)) throw new KvError('network', `${MESSAGES.network}（${e.message.split('\n')[0]}）`);
  }
  return {page, seen};
}

async function observe(page, seen) {
  const title = await page.title().catch(() => '');
  const text = await page.evaluate(() => (document.body?.innerText || '').slice(0, 4000)).catch(() => '');
  const captcha = await page.evaluate(() => Boolean(document.querySelector(
    '#captcha_container, .captcha_verify_container, #captcha-verify-image, iframe[src*="captcha"], iframe[src*="verifycenter"]'))).catch(() => false);
  return classifyPage({title, text, url: page.url(), captcha, ...seen});
}

/**
 * 图文作品的详情：先看已经收到的响应，没有就在页面里调一次详情接口。
 * 这个请求由页面自己的脚本签名（和页面发的一样），不绕过验证；被验证拦住时拿不到，回到状态机里等用户处理。
 */
async function noteDetail(page, seen, id) {
  if (seen.detail && (seen.detail.aweme_id === id || !id)) return seen.detail;
  if (id && seen.byId[id]) return seen.byId[id];
  if (!id) return null;
  const text = await page.evaluate(async awemeId => {
    try {
      const res = await fetch(`/aweme/v1/web/aweme/detail/?device_platform=webapp&aid=6383&channel=channel_pc_web&aweme_id=${awemeId}&pc_client_type=1&version_code=190500&version_name=19.5.0`, {credentials: 'include'});
      return res.ok ? await res.text() : '';
    } catch { return ''; }
  }, id).catch(() => '');
  let j = null;
  try { j = JSON.parse(text); } catch { /* 空响应或不是 JSON：当没拿到 */ }
  if (j?.aweme_detail?.aweme_id) { seen.byId[id] = j.aweme_detail; return j.aweme_detail; }
  if (j?.filter_detail) seen.filterMsg = j.filter_detail.detail_msg || j.filter_detail.filter_reason || '作品不可见';
  return null;
}

/** 打开一条链接，按状态机等结果；需要时切成有窗口模式等用户自己处理。图文作品会顺便取到详情放在 detail 里 */
async function resolveOne(state, input, o) {
  let {page, seen} = await watch(state.ctx, input.url);
  let t0 = Date.now();
  for (;;) {
    if (page.isClosed()) throw new KvError(state.headed ? 'need_verify' : 'page_changed', state.headed ? '独立窗口被关掉了，没等到验证完成。重新运行再试一次。' : undefined);
    let obs = await observe(page, seen);
    if (obs.kind === 'note') {
      const d = await noteDetail(page, seen, idFromUrl(page.url()) || idFromUrl(input.url));
      if (d) {
        const k = classifyPage({detail: d}).kind;
        if (k === 'note') return {page, seen, detail: d};
        if (k === 'ok') return {page, seen, detail: d};   // 带真视频的图集作品：按视频下
        obs = {kind: k};
      } else {
        obs = {kind: 'pending'};   // 详情还没拿到（页面没加载完或被验证挡住），交给状态机继续等
      }
    }
    const step = decide({kind: obs.kind, headed: state.headed, allowWindow: o.window && o.wait > 0, elapsedMs: Date.now() - t0, waitMs: o.wait * 1000});
    if (step.action === 'download') return {page, seen, detail: null};
    if (step.action === 'fail') {
      if (step.kind === 'page_changed' && /\/note\/\d/.test(page.url())) throw new KvError('note_no_images');
      throw new KvError(step.kind, obs.why ? `${MESSAGES[step.kind]}（${obs.why}）` : undefined);
    }
    if (step.action === 'open_window') {
      log(`${MESSAGES[step.kind]}`);
      log(`正在打开一个独立的浏览器窗口（不是你日常用的 Chrome），最多等 ${o.wait} 秒。处理完不用关窗口，脚本会自动继续。`);
      await state.ctx.close().catch(() => {});
      state.ctx = await launch(state.chromium, o.profile, true);
      state.headed = true;
      ({page, seen} = await watch(state.ctx, input.url));
      t0 = Date.now();
      continue;
    }
    await page.waitForTimeout(1500);
  }
}

async function fetchWithRetry(url, headers, file, tries = 3) {
  let last;
  for (let i = 1; i <= tries; i++) {
    try {
      const res = await fetch(url, {headers, redirect: 'follow'});
      if (res.status === 403 || res.status === 404) throw new KvError('page_changed', `视频地址被拒绝（HTTP ${res.status}），地址可能已过期，重试一次`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const part = `${file}.part`;
      const out = fs.createWriteStream(part);
      const {pipeline} = await import('node:stream/promises');
      const {Readable} = await import('node:stream');
      await pipeline(Readable.fromWeb(res.body), out);
      const size = fs.statSync(part).size;
      if (size < 10 * 1024) { fs.rmSync(part, {force: true}); throw new Error(`下到的文件太小（${size} 字节），不是视频`); }
      fs.renameSync(part, file);
      return size;
    } catch (e) {
      last = e;
      fs.rmSync(`${file}.part`, {force: true});
      if (e instanceof KvError || i === tries) break;
      log(`下载中断，${i * 2} 秒后重试（第 ${i + 1}/${tries} 次）：${e.message}`);
      await new Promise(r => setTimeout(r, i * 2000));
    }
  }
  if (last instanceof KvError) throw last;
  throw new KvError('network', `${MESSAGES.network}（${last?.message}）`);
}

function targetFile(out, name, many) {
  if (!out) return path.resolve(name);
  const isFile = out.toLowerCase().endsWith('.mp4') && !many;
  if (isFile) { fs.mkdirSync(path.dirname(path.resolve(out)), {recursive: true}); return path.resolve(out); }
  fs.mkdirSync(out, {recursive: true});
  return path.join(path.resolve(out), name);
}

const IMG_HEADERS = ua => ({'User-Agent': ua, Referer: 'https://www.douyin.com/', Accept: 'image/*,*/*'});

export async function fetchImage(urls, headers, tries = 2) {
  let last = '';
  for (const url of urls) {   // 第一个地址不行就换备用线路
    for (let i = 1; i <= tries; i++) {
      try {
        const res = await fetch(url, {headers, redirect: 'follow'});
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const buf = new Uint8Array(await res.arrayBuffer());
        const ext = sniffImageExt(buf);
        if (!ext) throw new Error('下到的不是图片');
        return {buf, ext};
      } catch (e) {
        last = e.message;
        if (i < tries) await new Promise(r => setTimeout(r, 1000 * i));
      }
    }
  }
  throw new Error(last || '没有可用的图片地址');
}

/** 图文作品：每张图一个文件 NN.jpg（优先下 jpeg 变体；只有 webp 就下 webp，由 download.py 转 jpg），再写 文案.txt */
export async function downloadNote(page, detail, input, o, finalUrl) {
  const id = detail.aweme_id || idFromUrl(finalUrl) || idFromUrl(input.url) || String(Date.now());
  const title = detail.desc || detail.preview_title || detail.item_title || '';
  const imgs = noteImages(detail);
  if (!imgs.length || imgs.every(im => !im.urls.length)) throw new KvError('note_no_images');
  const base = !o.out ? process.cwd() : o.out.toLowerCase().endsWith('.mp4') ? path.dirname(path.resolve(o.out)) : path.resolve(o.out);
  const dir = path.join(base, safeName(title, 'douyin', id, ''));
  fs.mkdirSync(dir, {recursive: true});
  const ua = (await page.evaluate(() => navigator.userAgent).catch(() => '')).replace('HeadlessChrome', 'Chrome');
  log(`图文作品：${title ? title.slice(0, 30) : '（无标题）'}  id：${id}  共 ${imgs.length} 张 → ${dir}`);
  const files = [];
  const warnings = [];
  for (const im of imgs) {
    const stem = String(im.index).padStart(2, '0');
    const have = ['jpg', 'webp', 'png', 'gif'].map(e => path.join(dir, `${stem}.${e}`)).find(f => fs.existsSync(f) && fs.statSync(f).size > 0);
    if (have) { files.push({index: im.index, file: have, width: im.width, height: im.height, skipped: true}); continue; }
    try {
      const {buf, ext} = await fetchImage(im.urls, IMG_HEADERS(ua));
      const file = path.join(dir, `${stem}.${ext}`);
      fs.writeFileSync(file, buf);
      files.push({index: im.index, file, width: im.width, height: im.height, size: buf.length});
    } catch (e) {
      warnings.push(`第 ${im.index} 张没下到（${e.message}）`);
      log(`第 ${im.index} 张失败：${e.message}`);
    }
  }
  const skipped = files.filter(f => f.skipped).length;
  if (skipped) log(`已存在，跳过 ${skipped} 张`);
  if (!files.length) throw new KvError('note_no_images', `${MESSAGES.note_no_images}（${warnings[0] || ''}）`);
  fs.writeFileSync(path.join(dir, '文案.txt'), noteCaption(detail, {url: `https://www.douyin.com/note/${id}`, count: imgs.length}), 'utf8');
  const incomplete = files.length < imgs.length;
  if (incomplete) warnings.unshift(`可能不全：作品共 ${imgs.length} 张，只下到 ${files.length} 张`);
  log(`完成：${files.length}/${imgs.length} 张`);
  return {ok: true, type: 'note', input: input.raw, url: finalUrl, id, title, dir, expected: imgs.length, images: files, caption: path.join(dir, '文案.txt'), incomplete, warnings};
}

async function downloadOne(state, input, o, many) {
  const {page, seen, detail} = await resolveOne(state, input, o);
  const finalUrl = page.url();
  if (detail && classifyPage({detail}).kind === 'note') return downloadNote(page, detail, input, o, finalUrl);
  const d = detail || seen.detail;
  const id = d?.aweme_id || idFromUrl(finalUrl) || idFromUrl(input.url) || String(Date.now());
  const title = d?.desc || d?.preview_title || '';
  let pick = d ? pickPlayUrl(d, o.quality) : {url: '', height: 0};
  if (!pick.url) pick = {url: seen.streamUrl, height: 0};
  if (!pick.url) throw new KvError('page_changed');
  const file = targetFile(o.out, safeName(title, 'douyin', id), many);
  if (fs.existsSync(file) && fs.statSync(file).size > 0) {
    log(`已存在，跳过下载：${file}`);
    return {ok: true, input: input.raw, url: finalUrl, id, title, file, size: fs.statSync(file).size, height: pick.height, skipped: true};
  }
  const cookies = (await state.ctx.cookies(pick.url).catch(() => [])).map(c => `${c.name}=${c.value}`).join('; ');
  const ua = await page.evaluate(() => navigator.userAgent).catch(() => '');
  log(`标题：${title || '（无）'}  id：${id}  清晰度：${pick.height ? pick.height + 'p' : '未知'}`);
  log(`开始下载 → ${file}`);
  const size = await fetchWithRetry(pick.url, {'User-Agent': ua.replace('HeadlessChrome', 'Chrome'), Referer: 'https://www.douyin.com/', ...(cookies ? {Cookie: cookies} : {})}, file);
  log(`完成，${(size / 1024 / 1024).toFixed(1)} MB`);
  return {ok: true, input: input.raw, url: finalUrl, id, title, file, size, height: pick.height};
}

async function setup(o) {
  const chromium = await loadPlaywright();
  log(`打开独立浏览器窗口（配置目录：${o.profile}）。`);
  log('在这个窗口里打开任意一条抖音视频，出现验证就自己滑一下；想登录也可以自己登（只存在这个独立目录里）。弄好后直接关掉窗口。');
  const ctx = await launch(chromium, o.profile, true);
  const page = ctx.pages()[0] || await ctx.newPage();
  await page.goto('https://www.douyin.com/', {waitUntil: 'domcontentloaded', timeout: 30000}).catch(() => {});
  // macOS 上关掉最后一个窗口浏览器不一定退出，所以也看“页面都关了”
  await new Promise(r => {
    ctx.on('close', r);
    const t = setInterval(() => { if (!ctx.pages().length) { clearInterval(t); r(); } }, 1000);
  });
  await ctx.close().catch(() => {});
  log('窗口已关，独立配置已保存。之后下载会自动沿用。');
}

export async function main(argv) {
  const o = parseArgs(argv);
  if (o.setup) { await setup(o); return 0; }
  if (!o.inputs.length) {
    console.error('用法: node tools/media/douyin_download.mjs "<抖音链接或分享文本>" [更多…] --out <目录或 .mp4>\n      首次准备: node tools/media/douyin_download.mjs --setup');
    return 1;
  }
  const results = [];
  const state = {chromium: null, ctx: null, headed: o.headed};
  const cleanup = async () => { if (state.ctx) await state.ctx.close().catch(() => {}); state.ctx = null; };
  const onSignal = () => { cleanup().finally(() => process.exit(130)); };
  process.once('SIGINT', onSignal); process.once('SIGTERM', onSignal);
  try {
    for (const input of o.inputs) {
      if (!input.url || !isDouyinUrl(input.url)) { results.push({ok: false, input: input.raw, kind: 'bad_input', message: MESSAGES.bad_input}); continue; }
      try {
        if (!state.ctx) { state.chromium = await loadPlaywright(); state.ctx = await launch(state.chromium, o.profile, state.headed); }
        results.push(await downloadOne(state, input, o, o.inputs.length > 1));
      } catch (e) {
        const kind = e.kind || 'page_changed';
        results.push({ok: false, input: input.raw, url: input.url, kind, message: e.kind ? e.message : `${MESSAGES.page_changed}（${e.message.split('\n')[0]}）`});
        log(`失败：${results.at(-1).message}`);
        if (['no_browser', 'no_playwright', 'profile_busy'].includes(kind)) break;
      }
    }
    if (o.cookiesOut && state.ctx) {
      fs.writeFileSync(o.cookiesOut, cookiesToNetscape(await state.ctx.cookies().catch(() => [])), {mode: 0o600});
    }
  } finally {
    await cleanup();
    process.removeListener('SIGINT', onSignal); process.removeListener('SIGTERM', onSignal);
  }
  if (o.json) console.log('KV_RESULT ' + JSON.stringify(results));
  else for (const r of results) console.log(r.ok ? `OK\t${r.file || r.dir}` : `失败\t${r.input}\t${r.message}`);
  if (results.every(r => r.ok)) return results.some(r => r.incomplete) ? 1 : 0;   // 图文没下全：退出码 1，让调用方注意到
  const kinds = results.filter(r => !r.ok).map(r => r.kind);
  if (kinds.some(k => k === 'need_verify' || k === 'need_login')) return 2;
  if (kinds.every(k => k === 'deleted' || k === 'not_video')) return 3;
  return 1;
}

// 命令行入口（fileURLToPath 在 Windows 和带中文的路径下也能正确比较）
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main(process.argv.slice(2)).then(code => { process.exitCode = code; }, err => {
    console.error('[抖音下载] 出错:', err.message);
    if (process.argv.includes('--json')) console.log('KV_RESULT ' + JSON.stringify([{ok: false, kind: err.kind || 'page_changed', message: err.message}]));
    process.exitCode = 1;
  });
}
