#!/usr/bin/env node
/**
 * 抖音关键词搜索（只做搜索，不下载）
 * 用独立的临时浏览器实例（全新配置目录，不登录、不碰你日常的 Chrome），
 * 打开“综合”搜索页（视频和图文都有），滚动几次，读页面收到的搜索数据，按点赞降序输出。
 *
 * 用法：
 *   node tools/media/douyin_search.mjs "<关键词>" [--limit 20] [--headed] [--out <json>] [--wait-login <秒>] [--profile <目录>]
 *
 * 遇到滑块验证或登录墙：不尝试破解，直接停下并提示（退出码 2）。
 * --profile 指定一个独立的配置目录：你在那个独立窗口里自己登录一次，之后沿用（用完请自己删这个目录）。
 * 只有加了 --headed 和 --wait-login 才会等待：浏览器窗口会开出来，由你自己在那个独立窗口里处理，脚本只等待。
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';
import { chrome } from './chrome.mjs';

export function parseCount(text) {
  if (text == null) return 0;
  const m = String(text).replace(/,/g, '').trim().match(/^([\d.]+)\s*(万|亿|w|W|k|K)?/);
  if (!m) return 0;
  const n = parseFloat(m[1]);
  const unit = {'万': 1e4, '亿': 1e8, w: 1e4, W: 1e4, k: 1e3, K: 1e3}[m[2]] || 1;
  return Math.round(n * unit);
}

function parseArgs(argv) {
  const o = {keyword: '', limit: 20, headed: false, out: '', waitLogin: 0, profile: ''};
  const rest = [];
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--limit') o.limit = parseInt(argv[++i], 10) || 20;
    else if (a === '--headed') o.headed = true;
    else if (a === '--out') o.out = argv[++i];
    else if (a === '--wait-login') o.waitLogin = parseInt(argv[++i], 10) || 0;
    else if (a === '--profile') o.profile = path.resolve(argv[++i]);
    else rest.push(a);
  }
  o.keyword = rest.join(' ').trim();
  return o;
}

async function blocked(page) {
  const title = await page.title().catch(() => '');
  if (/验证码/.test(title)) return '遇到验证（滑块验证码）';
  const login = await page.evaluate(() => /登录后即可搜索|扫码登录/.test(document.body.innerText) && !document.querySelector('a[href*="/video/"], a[href*="/note/"], [id^="waterfall_item_"]')).catch(() => false);
  return login ? '遇到登录墙（搜索需要登录）' : '';
}

const pad = n => String(n).padStart(2, '0');

function fromAweme(a) {
  if (!a?.aweme_id) return null;
  const images = a.images?.length || a.image_post_info?.images?.length || 0;
  const ms = images ? 0 : (a.video?.duration || a.duration || 0);
  const seconds = Math.round(ms / 1000);
  const likes = a.statistics?.digg_count || 0;
  const d = a.create_time ? new Date(a.create_time * 1000) : null;
  return {
    id: a.aweme_id,
    url: `https://www.douyin.com/${images ? 'note' : 'video'}/${a.aweme_id}`,
    kind: images ? 'images' : 'video',
    title: (a.desc || '').replace(/\s+/g, ' ').trim(),
    author: a.author?.nickname || '',
    likes,
    likesText: likes >= 1e4 ? `${(likes / 1e4).toFixed(1)}万` : String(likes),
    duration: images ? `图文${images}张` : `${pad(Math.floor(seconds / 60))}:${pad(seconds % 60)}`,
    seconds,
    published: d ? `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` : '',
  };
}

// 综合搜索的数据有两种：普通 JSON，和分块流（长度行与 JSON 行交替）。
export function parseSearchPayload(text) {
  const bodies = [];
  try { bodies.push(JSON.parse(text)); }
  catch {
    for (const line of String(text).split(/\r?\n/)) {
      if (!line.startsWith('{')) continue;
      try { bodies.push(JSON.parse(line)); } catch { /* 不完整的分块，跳过 */ }
    }
  }
  const items = [];
  for (const body of bodies) {
    for (const row of Array.isArray(body?.data) ? body.data : []) {
      for (const a of [row?.aweme_info, ...(row?.aweme_mix_info?.mix_items || [])]) {
        const it = fromAweme(a);
        if (it) items.push(it);
      }
    }
  }
  return items;
}

// 拿不到搜索数据时的退路：从页面链接里提取（视频和图文）。
const EXTRACT = () => {
  const out = [];
  for (const a of document.querySelectorAll('a[href*="/video/"], a[href*="/note/"]')) {
    const m = a.getAttribute('href').match(/\/(video|note)\/(\d+)/);
    if (!m) continue;
    const card = a.closest('li') || a.parentElement;
    const lines = (card.innerText || '').split('\n').map(s => s.trim()).filter(Boolean);
    out.push({id: m[2], type: m[1], lines});
  }
  return out;
};

function toItem({id, type, lines}) {
  const dur = lines.find(l => /^\d{1,2}:\d{2}(:\d{2})?$/.test(l)) || '';
  const likeLine = lines.find(l => /^[\d.]+(万|亿)?$/.test(l)) || '';
  const authorLine = lines.find(l => l.startsWith('@')) || '';
  const [author, ...timeParts] = authorLine.replace(/^@/, '').split('·').map(s => s.trim());
  const ai = lines.indexOf(authorLine);
  const timeLine = timeParts.join('·') || (ai >= 0 ? lines.slice(ai + 1).find(l => /前|昨天|刚刚|\d+月\d+日|\d{4}-\d{2}/.test(l)) : '') || '';
  const title = lines.filter(l => l !== dur && l !== likeLine && l !== authorLine && l !== timeLine && !l.startsWith('@')).sort((a, b) => b.length - a.length)[0] || '';
  const parts = dur.split(':').map(Number);
  const seconds = parts.length === 3 ? parts[0] * 3600 + parts[1] * 60 + parts[2] : parts.length === 2 ? parts[0] * 60 + parts[1] : 0;
  return {id, url: `https://www.douyin.com/${type}/${id}`, kind: type === 'note' ? 'images' : 'video', title, author: author || '', likes: parseCount(likeLine), likesText: likeLine, duration: dur, seconds, published: timeLine};
}

async function main() {
  const o = parseArgs(process.argv.slice(2));
  if (!o.keyword) { console.error('用法: node douyin_search.mjs "<关键词>" [--limit 20] [--headed] [--out <json>] [--wait-login <秒>]'); process.exit(1); }
  // 和 douyin_download.mjs 共用同一个独立配置目录：登录/验证一次，搜索和下载都沿用
  const profile = o.profile || path.join(path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..'), 'local', 'browser-profile', 'douyin');
  fs.mkdirSync(profile, {recursive: true});
  let ctx;
  try {
    ctx = await chromium.launchPersistentContext(profile, {
      executablePath: chrome(), headless: !o.headed, viewport: {width: 1280, height: 900},
      args: ['--no-first-run', '--disable-blink-features=AutomationControlled'],
    });
    const page = ctx.pages()[0] || await ctx.newPage();
    const seen = new Map();
    page.on('response', async r => {
      if (!/\/aweme\/v1\/web\/(general\/search|search\/item)\//.test(r.url())) return;
      const text = await r.text().catch(() => '');
      for (const it of parseSearchPayload(text)) if (!seen.has(it.id)) seen.set(it.id, it);
    });
    await page.goto('https://www.douyin.com/', {waitUntil: 'domcontentloaded'});
    await page.waitForTimeout(4000);
    await page.goto(`https://www.douyin.com/search/${encodeURIComponent(o.keyword)}`, {waitUntil: 'domcontentloaded'});
    await page.waitForTimeout(5000);
    await page.keyboard.press('Escape').catch(() => {});
    let why = await blocked(page);
    if (why && o.headed && o.waitLogin > 0) {
      console.error(`${why}。已开出独立窗口，等待你自己处理（最多 ${o.waitLogin} 秒）……`);
      const end = Date.now() + o.waitLogin * 1000;
      while (why && Date.now() < end) { await page.waitForTimeout(3000); why = await blocked(page); }
    }
    if (why) { console.error(`${why}，已停止（不会尝试破解）。`); process.exitCode = 2; return; }
    for (let i = 0; i < 8 && seen.size < o.limit * 2; i++) {
      for (const r of await page.evaluate(EXTRACT)) if (!seen.has(r.id)) seen.set(r.id, toItem(r));
      await page.mouse.wheel(0, 1800);
      await page.waitForTimeout(2000);
    }
    const items = [...seen.values()].sort((a, b) => b.likes - a.likes).slice(0, o.limit);
    if (!items.length) { console.error('页面里没提取到作品（可能改版或未加载出来）。'); process.exitCode = 3; return; }
    if (o.out) fs.writeFileSync(o.out, JSON.stringify(items, null, 2));
    else console.log(JSON.stringify(items, null, 2));
    console.error('\n点赞\t时长\t发布\t创作者\t标题\t链接');
    for (const it of items) console.error([it.likesText || it.likes, it.duration, it.published, it.author, it.title.slice(0, 30), it.url].join('\t'));
  } finally {
    if (ctx) await ctx.close().catch(() => {});
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main().catch(e => { console.error(e.message); process.exit(1); });
