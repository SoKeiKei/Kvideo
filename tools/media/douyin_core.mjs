/**
 * 抖音下载的纯逻辑（不启动浏览器、不联网），给 douyin_download.mjs 用，也方便单独测试。
 * 文件名规则和 download.py 的 safe_filename 保持一致（两边测试用同一组例子）。
 */

// 分享文本里常见“复制此链接，打开抖音搜索”，链接后面紧跟中文；只认 URL 允许的 ASCII 字符
const URL_RE = /https?:\/\/[A-Za-z0-9\-._~:/?#[\]@!$&'()*+,;=%]+/g;

export function extractUrls(text) {
  const out = [];
  for (const m of String(text || '').matchAll(URL_RE)) {
    const u = m[0].replace(/[),.;!'"\]]+$/, '');
    if (!out.includes(u)) out.push(u);
  }
  return out;
}

export function isDouyinUrl(url) {
  try {
    const h = new URL(url).hostname.toLowerCase();
    return h === 'douyin.com' || h.endsWith('.douyin.com') || h.endsWith('.iesdouyin.com') || h === 'iesdouyin.com';
  } catch { return false; }
}

export function idFromUrl(url) {
  const m = String(url || '').match(/\/(?:video|note|share\/video|share\/note)\/(\d{8,})/) || String(url || '').match(/[?&](?:modal_id|vid|aweme_id)=(\d{8,})/);
  return m ? m[1] : '';
}

const RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i;

// 标题清洗：Windows 不允许的字符和控制字符变空格，去掉表情符号和零宽字符，# 去掉，空白变下划线，按字数截断
export function cleanTitle(title, maxLen = 40) {
  let s = String(title || '').normalize('NFC');
  s = s.replace(/[<>:"/\\|?*\p{Cc}]/gu, ' ');
  s = s.replace(/[\p{So}\p{Cf}\p{Co}\p{Cn}\ufe0e\ufe0f]/gu, '');  // 表情和符号、零宽字符等（和 download.py 同一套规则）
  s = s.replace(/#/g, ' ');
  s = s.replace(/\s+/g, '_').replace(/_+/g, '_');
  s = [...s].slice(0, maxLen).join('');
  s = s.replace(/^[._\s-]+|[._\s-]+$/g, '');
  if (RESERVED.test(s)) s = `_${s}`;
  return s;
}

// ext 传空串 = 不带扩展名（图文作品的文件夹名用）
export function safeName(title, platform, id, ext = 'mp4', maxLen = 40) {
  const t = cleanTitle(title, maxLen) || 'video';
  const tail = [platform, String(id || '').replace(/[^A-Za-z0-9_-]/g, '')].filter(Boolean).join('-');
  return ext ? `${t}-${tail}.${ext}` : `${t}-${tail}`;
}

// 标题“验证码中间页”是抖音的验证页；正文里只认滑块类字样（登录框里也有“获取验证码”，不能算）
const VERIFY_TITLE_RE = /验证码|captcha/i;
const VERIFY_TEXT_RE = /拖动滑块|滑动验证|请完成下列验证|完成安全验证|向右滑动|按住左边按钮/;
const LOGIN_RE = /登录后即可观看|登录后查看|请先登录|扫码登录|登录后才能/;
const DELETED_RE = /作品不存在|视频不存在|作品已删除|视频已删除|已被删除|作品已失效|无法观看|内容已下架|作品已下架|不存在或已被删除/;

/**
 * 看一眼页面状态，归成一类：
 *   ok（拿到视频信息或视频流）、note（图文作品，要另外取详情，见 noteImages）、deleted、need_verify、need_login、pending（还没加载出来）
 * 图文页面不会触发视频用的详情接口，所以只看地址是 /note/ 也算 note（但先看有没有验证、已删除的迹象）。
 */
export function classifyPage({title = '', text = '', url = '', detail = null, filterMsg = '', streamUrl = '', captcha = false} = {}) {
  if (detail) {
    // 图集作品页面上常带一个 video 对象（背景音乐），所以不能看有没有 video；只有真有时长的视频才当视频
    if (hasImages(detail) && !isRealVideo(detail)) return {kind: 'note'};
    if (detail.aweme_type === 68 && !isRealVideo(detail)) return {kind: 'note'};
    if (detail.status?.is_delete || detail.status?.is_prohibited) return {kind: 'deleted'};
    if (pickPlayUrl(detail).url) return {kind: 'ok'};
  }
  if (filterMsg) return {kind: 'deleted', why: filterMsg};
  const onNotePage = /\/note\/\d/.test(url);
  if (captcha || VERIFY_TITLE_RE.test(title) || VERIFY_TEXT_RE.test(text)) return {kind: 'need_verify'};
  if (DELETED_RE.test(text)) return {kind: 'deleted'};
  if (onNotePage) return {kind: 'note'};
  if (streamUrl) return {kind: 'ok'};
  if (LOGIN_RE.test(text)) return {kind: 'need_login'};
  return {kind: 'pending'};
}

/**
 * 状态机：根据观察结果决定下一步。
 *   download：去下载；wait：再等一会儿再看；open_window：换成有窗口模式，让用户自己过验证；fail：停下，带上原因
 * need_login 不立刻判定：抖音页面常弹登录框但视频照样能看，等到加载超时还没拿到视频才算“要登录”。
 */
export function decide({kind, headed = false, allowWindow = true, elapsedMs = 0, loadMs = 20000, waitMs = 180000}) {
  if (kind === 'ok') return {action: 'download'};
  if (kind === 'deleted' || kind === 'not_video') return {action: 'fail', kind};
  const limit = headed ? waitMs : loadMs;
  if (kind === 'need_verify' || (kind === 'need_login' && elapsedMs >= loadMs)) {
    if (headed) return elapsedMs < waitMs ? {action: 'wait'} : {action: 'fail', kind};
    return allowWindow ? {action: 'open_window', kind} : {action: 'fail', kind};
  }
  if (elapsedMs < limit) return {action: 'wait'};
  return {action: 'fail', kind: kind === 'need_login' ? 'need_login' : 'page_changed'};
}

/** 从作品详情里挑播放地址：不超过 maxHeight 的最高清，同清晰度优先 H.264（剪辑台和各系统兼容好） */
export function pickPlayUrl(detail, maxHeight = 1080) {
  const v = detail?.video || {};
  const cands = [];
  for (const b of v.bit_rate || []) {
    const pa = b.play_addr || {};
    const url = (pa.url_list || [])[0];
    if (!url) continue;
    const h = Math.min(pa.height || 0, pa.width || pa.height || 0) || pa.height || 0;
    cands.push({url, height: h, h265: Boolean(b.is_h265 || b.is_bytevc1), rate: b.bit_rate || 0});
  }
  const ok = cands.filter(c => !c.height || c.height <= maxHeight);
  ok.sort((a, b) => (b.height - a.height) || (a.h265 - b.h265) || (b.rate - a.rate));
  if (ok.length) return ok[0];
  const pa = v.play_addr || v.play_addr_h264 || {};
  const url = (pa.url_list || [])[0] || '';
  return {url, height: Math.min(pa.height || 0, pa.width || pa.height || 0) || 0, h265: false, rate: 0};
}

// ---------- 图文作品（一组图片，可能带背景音乐） ----------

function imageList(detail) {
  const imgs = detail?.images || detail?.image_post_info?.images;
  return Array.isArray(imgs) ? imgs : [];
}

export function hasImages(detail) { return imageList(detail).length > 0; }

/** 真正的视频：有时长（毫秒）又有播放地址。图文作品里的 video 对象时长是 0，只是放音乐用的 */
export function isRealVideo(detail) {
  return (detail?.video?.duration || 0) >= 1000 && Boolean(pickPlayUrl(detail).url);
}

export function urlExt(url) {
  try { return (new URL(url).pathname.match(/\.([A-Za-z0-9]+)$/) || [])[1]?.toLowerCase() || ''; } catch { return ''; }
}

const EXT_RANK = {jpeg: 0, jpg: 0, png: 1, webp: 2};

/**
 * 从详情里取图片列表，按页面顺序。每张给：宽、高、候选地址（jpeg 优先，免转码；webp 兜底；同扩展名保持原顺序，后面的当备用线路）。
 * 只用 url_list；download_url_list 带水印条，不用。
 */
export function noteImages(detail) {
  return imageList(detail).map((im, i) => {
    const urls = (im.url_list || im.display_image?.url_list || []).filter(u => /^https?:\/\//.test(u));
    const ranked = urls.map((u, k) => ({u, k, r: EXT_RANK[urlExt(u)] ?? 3}))
      .sort((a, b) => (a.r - b.r) || (a.k - b.k)).map(x => x.u);
    return {index: i + 1, width: im.width || 0, height: im.height || 0, urls: ranked};
  });
}

/** 按文件头认图片格式，返回扩展名（jpg/webp/png/gif），不是图片返回空串 */
export function sniffImageExt(buf) {
  const b = buf instanceof Uint8Array ? buf : new Uint8Array(buf || []);
  if (b.length >= 3 && b[0] === 0xFF && b[1] === 0xD8 && b[2] === 0xFF) return 'jpg';
  if (b.length >= 12 && String.fromCharCode(...b.slice(0, 4)) === 'RIFF' && String.fromCharCode(...b.slice(8, 12)) === 'WEBP') return 'webp';
  if (b.length >= 8 && b[0] === 0x89 && String.fromCharCode(...b.slice(1, 4)) === 'PNG') return 'png';
  if (b.length >= 6 && String.fromCharCode(...b.slice(0, 3)) === 'GIF') return 'gif';
  return '';
}

/** 抖音时间戳（秒）→ 北京时间 "YYYY-MM-DD HH:MM:SS"，和本机时区无关 */
export function beijingTime(sec) {
  if (!sec) return '';
  return new Date((Number(sec) + 8 * 3600) * 1000).toISOString().slice(0, 19).replace('T', ' ');
}

/** 文案.txt 的内容：正文、标签、作者、发布时间、作品 id、链接、张数 */
export function noteCaption(detail, {url = '', count = 0} = {}) {
  const id = detail?.aweme_id || idFromUrl(url);
  const desc = String(detail?.desc || detail?.preview_title || detail?.item_title || '').trim();
  const tags = [...new Set((detail?.text_extra || []).map(t => t?.hashtag_name).filter(Boolean))];
  const lines = ['【标题/正文】', desc || '（无）', ''];
  lines.push(`标签：${tags.length ? tags.map(t => '#' + t).join(' ') : '（无）'}`);
  const author = detail?.author?.nickname;
  if (author) lines.push(`作者：${author}`);
  const t = beijingTime(detail?.create_time);
  if (t) lines.push(`发布时间：${t}（北京时间）`);
  lines.push(`作品 id：${id || '（未知）'}`);
  lines.push(`链接：${url || (id ? `https://www.douyin.com/note/${id}` : '')}`);
  if (count) lines.push(`图片：${count} 张`);
  lines.push('来源：抖音图文作品（页面公开数据）。入选前请看图确认内容，标题和文案不一定和图对得上。');
  return lines.join('\n') + '\n';
}

/** 给 yt-dlp 兜底用的 cookies.txt（Netscape 格式），只含抖音域名，来自独立配置目录 */
export function cookiesToNetscape(cookies) {
  const lines = ['# Netscape HTTP Cookie File', '# 由 Kvideo 从独立浏览器配置目录导出，用完即删'];
  for (const c of cookies || []) {
    if (!/douyin\.com$/i.test(String(c.domain || '').replace(/^\./, ''))) continue;
    const domain = c.domain.startsWith('.') ? c.domain : `.${c.domain}`;
    const exp = c.expires && c.expires > 0 ? Math.floor(c.expires) : 0;
    lines.push([domain, 'TRUE', c.path || '/', c.secure ? 'TRUE' : 'FALSE', exp, c.name, c.value].join('\t'));
  }
  return lines.join('\n') + '\n';
}

export const MESSAGES = {
  need_verify: '抖音要求验证（滑块/验证码）。脚本不破解验证：请在弹出的独立浏览器窗口里自己完成一次，之后会记住，下次一般不用再弄。',
  need_login: '这条视频要登录才能看。脚本不替你登录；你愿意的话，可以在独立窗口里自己登录（只存在本项目的独立配置目录里），否则换一条公开视频。',
  deleted: '视频已删除、设为私密或不可见。',
  not_video: '这是图文作品，不是视频，没有视频可下。',
  note_no_images: '这是图文作品，但没取到图片地址：可能抖音改版，或页面没加载完。重试一次；还不行把完整输出告诉维护者。',
  network: '网络问题：连不上抖音或下载中断。检查网络后重试。',
  page_changed: '页面上没找到视频地址：可能是抖音改版，或者页面没加载完。可以重试一次；还不行把完整输出告诉维护者。',
  profile_busy: '独立浏览器配置目录正被另一个下载占用（或上次异常退出没关干净）。等那个结束，或关掉那个独立窗口后重试。',
  no_browser: '没找到可用的 Chrome / Edge。装一个，或设环境变量 CHROME 指到浏览器程序。',
  no_playwright: '缺少依赖 playwright-core。在 tools/media 目录运行一次 npm install（约 10MB，不下载浏览器）。',
  bad_input: '没认出抖音链接。请给 douyin.com 的视频链接或 App 里“分享 → 复制链接”的整段文字。',
};
