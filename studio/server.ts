// Kvideo 剪辑台服务：在原版 HyperFrames 剪辑台（hyperframes preview）前面套一层。
// - 一次只开一个工程：/kv/open?dir=<工程目录> 换工程（关掉旧的 preview 子进程，起新的）；
// - 其余请求原样转给 preview 子进程（含 WebSocket），网页里塞进 /kv/boot.js（汉化、审片、字幕面板）；
// - /kv/api/… 是 Kvideo 自己的接口（审片意见、字幕、插入文字和动效、工程列表、模板库）。
// 用 node 直接跑（Node ≥ 22.18 自带去类型），不需要编译。由 tools/kv.py studio start|stop|status 管理。
import { spawn, type ChildProcess } from 'node:child_process';
import { existsSync, readFileSync, writeFileSync, rmSync, statSync, readdirSync } from 'node:fs';
import http, { type IncomingMessage, type ServerResponse } from 'node:http';
import net from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { reviewHttp } from './review.ts';
import { subsHttp } from './subs.ts';
import { templatesHttp } from './templates.ts';
import { insertHttp } from './insert.ts';
import { readBody, sendFile, sendJson } from './common.ts';

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const KV = path.dirname(HERE);
const WEB = path.join(HERE, 'web');
const STATE = path.join(KV, 'local', 'studio.json');
const LOG = path.join(KV, 'local', 'studio.log');
const HF = path.join(KV, 'engine', 'node_modules', 'hyperframes', 'bin', 'hyperframes.mjs');

const args = new Map<string, string>();
for (let i = 2; i < process.argv.length; i++) {
  const a = process.argv[i]!;
  if (a.startsWith('--')) { const [k, v] = a.slice(2).split('='); args.set(k!, v ?? process.argv[++i] ?? ''); }
}
const PORT = Number(args.get('port') || process.env.KV_STUDIO_PORT || 3900);

type Current = { dir: string; id: string; port: number; child: ChildProcess; ready: Promise<void>; episode: string | null; name: string };
let current: Current | null = null;
let switching: Promise<Current> | null = null;

function log(...parts: unknown[]) {
  const line = `[${new Date().toISOString()}] ${parts.map(String).join(' ')}\n`;
  try { writeFileSync(LOG, line, { flag: 'a' }); } catch { /* 记不了日志也不影响 */ }
}

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.unref();
    s.on('error', reject);
    s.listen(0, '127.0.0.1', () => { const p = (s.address() as net.AddressInfo).port; s.close(() => resolve(p)); });
  });
}

/** 工程目录的上一级如果是集目录（有集卡 README.md），审片意见和字幕单元都存那里。 */
export function episodeOf(projectDir: string): string | null {
  const up = path.dirname(projectDir);
  return existsSync(path.join(up, 'README.md')) ? up : null;
}

function cardTitle(ep: string | null, dir: string) {
  if (!ep) return path.basename(dir);
  try {
    const m = /^#\s*(.+)$/m.exec(readFileSync(path.join(ep, 'README.md'), 'utf8'));
    if (m) return m[1]!.trim().replace(/[（(]集卡[）)]$/, '').trim();
  } catch { /* 用目录名 */ }
  return path.basename(ep);
}

export function engineEnv(): NodeJS.ProcessEnv {
  return {
    ...process.env,
    HYPERFRAMES_NO_TELEMETRY: '1', DO_NOT_TRACK: '1', HYPERFRAMES_NO_UPDATE_CHECK: '1', HYPERFRAMES_NO_AUTO_INSTALL: '1',
    // 版本历史默认放 Kvideo 的 local/history（引擎默认在用户主目录，占系统盘）；kv.py 已按配置传了就用它的
    HYPERFRAMES_HISTORY_ROOT: process.env.HYPERFRAMES_HISTORY_ROOT || path.join(KV, 'local', 'history'),
  };
}

async function waitPort(port: number, child: ChildProcess, ms = 90_000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    if (child.exitCode !== null) throw new Error('剪辑台引擎启动失败，看 local/studio.log');
    const ok = await new Promise<boolean>(r => {
      const req = http.get({ host: '127.0.0.1', port, path: '/api/projects', timeout: 2000 }, res => { res.resume(); r(res.statusCode === 200); });
      req.on('error', () => r(false)); req.on('timeout', () => { req.destroy(); r(false); });
    });
    if (ok) return;
    await new Promise(r => setTimeout(r, 400));
  }
  throw new Error('剪辑台引擎 90 秒没起来，看 local/studio.log');
}

function stopChild(c: Current | null) {
  if (!c || c.child.exitCode !== null) return;
  try { process.platform === 'win32' ? spawn('taskkill', ['/PID', String(c.child.pid), '/T', '/F']) : process.kill(-c.child.pid!, 'SIGTERM'); }
  catch { try { c.child.kill('SIGTERM'); } catch { /* 已经退了 */ } }
}

async function open(dir: string): Promise<Current> {
  dir = path.resolve(dir);
  if (current && current.dir === dir && current.child.exitCode === null) { await current.ready; return current; }
  if (!existsSync(path.join(dir, 'index.html'))) throw new Error(`不是工程目录（没有 index.html）：${dir}`);
  stopChild(current);
  current = null;
  const port = await freePort();
  const out = (d: Buffer) => { try { writeFileSync(LOG, d, { flag: 'a' }); } catch { /* */ } };
  const child = spawn(process.execPath, [HF, 'preview', dir, '--no-open', '--foreground', '--force-new', '--port', String(port)],
    { cwd: dir, env: engineEnv(), detached: process.platform !== 'win32', windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  child.stdout!.on('data', out); child.stderr!.on('data', out);
  log('打开工程', dir, '引擎端口', port, '进程号', child.pid);
  const ep = episodeOf(dir);
  const c: Current = { dir, id: path.basename(dir), port, child, episode: ep, name: cardTitle(ep, dir), ready: Promise.resolve() };
  c.ready = waitPort(port, child).then(async () => {
    // 引擎给的工程 id（一般就是目录名）
    const list = await fetchJson(port, '/api/projects').catch(() => null);
    const hit = list?.projects?.find((p: any) => path.resolve(p.dir) === dir) ?? list?.projects?.[0];
    if (hit?.id) c.id = hit.id;
  });
  current = c;
  saveState();
  await c.ready;
  return c;
}

function fetchJson(port: number, p: string): Promise<any> {
  return new Promise((resolve, reject) => {
    http.get({ host: '127.0.0.1', port, path: p }, res => {
      let s = ''; res.setEncoding('utf8'); res.on('data', d => (s += d)); res.on('end', () => { try { resolve(JSON.parse(s)); } catch (e) { reject(e); } });
    }).on('error', reject);
  });
}

function saveState() {
  const s = { pid: process.pid, port: PORT, project: current?.dir ?? null, enginePid: current?.child.pid ?? null, started: new Date().toISOString() };
  try { writeFileSync(STATE, JSON.stringify(s, null, 1)); } catch { /* */ }
}

/** 本机的工程：episodes/<频道>/<集>/project。带画幅、当前阶段、频道名，给工程栏和首页用。 */
function listProjects() {
  const rows: { dir: string; name: string; episode: string; channel: string; channelName: string; stage: string; width: number; height: number; mtime: number }[] = [];
  const root = path.join(KV, 'episodes');
  for (const ch of safeDir(root)) {
    const channelName = ch === '单条影片' ? '单条影片' : channelTitle(ch);
    for (const ep of safeDir(path.join(root, ch))) {
      const epDir = path.join(root, ch, ep), dir = path.join(epDir, 'project');
      const index = path.join(dir, 'index.html');
      if (!existsSync(index)) continue;
      const size = projectSize(dir);
      rows.push({ dir, name: cardTitle(epDir, dir), episode: epDir, channel: ch, channelName, stage: cardStage(epDir), ...size, mtime: statSync(index).mtimeMs });
    }
  }
  return rows.sort((a, b) => b.mtime - a.mtime);
}

/** 工程画幅：index.html 里第一个 data-width / data-height。 */
function projectSize(dir: string) {
  try {
    const head = readFileSync(path.join(dir, 'index.html'), 'utf8').slice(0, 20000);
    const w = Number(/data-width="(\d+)"/.exec(head)?.[1]), h = Number(/data-height="(\d+)"/.exec(head)?.[1]);
    if (w > 0 && h > 0) return { width: w, height: h };
  } catch { /* 读不到就当横屏 */ }
  return { width: 1920, height: 1080 };
}

function cardStage(ep: string) {
  try { return (/^[ \t]*-\s*当前阶段[：:][ \t]*(.*)$/m.exec(readFileSync(path.join(ep, 'README.md'), 'utf8'))?.[1] ?? '').trim(); }
  catch { return ''; }
}

const channelNames = new Map<string, string>();
function channelTitle(id: string) {
  if (!channelNames.has(id)) {
    let name = id;
    try { const p = JSON.parse(readFileSync(path.join(KV, 'channels', id, 'profile.json'), 'utf8')); name = p['频道名'] || p['名称'] || id; } catch { /* 用 id */ }
    channelNames.set(id, String(name));
  }
  return channelNames.get(id)!;
}

// ---------- 导出的成片：列出、在文件夹里显示 ----------
// 剪辑台界面上的“导出”写到 <工程>/renders/（每个成片旁边一个 .meta.json 记状态）。
const MEDIA = /\.(mp4|mov|webm|gif|mkv)$/i;
function listRenders(dir: string) {
  const rd = path.join(dir, 'renders');
  let names: string[] = [];
  try { names = readdirSync(rd).filter(n => MEDIA.test(n)); } catch { return { dir: rd, files: [] }; }
  const files = names.map(n => {
    const f = path.join(rd, n);
    let status = 'complete';
    try { status = JSON.parse(readFileSync(f.replace(MEDIA, '.meta.json'), 'utf8')).status ?? status; } catch { /* 没有 meta 当作已完成 */ }
    const info = statSync(f, { throwIfNoEntry: false });
    return { name: n, path: f, status, size: info?.size ?? 0, mtime: info?.mtimeMs ?? 0 };
  }).sort((a, b) => b.mtime - a.mtime);
  return { dir: rd, files };
}

/** 在系统文件管理器里显示这个文件（选中它）要运行的命令。
 *  Windows：资源管理器要的是 /select,"路径"（引号只包路径；Node 默认会把整个参数包起来，有空格时资源管理器认不出），
 *  所以自己拼好命令行、关掉 Node 的自动加引号。资源管理器成功时退出码也是 1，不看退出码。 */
export function revealCommand(platform: string, file: string): { cmd: string; args: string[]; verbatim?: boolean } {
  if (platform === 'darwin') return { cmd: 'open', args: ['-R', file] };
  if (platform === 'win32') return { cmd: 'explorer.exe', args: [`/select,"${file.replace(/\//g, '\\')}"`], verbatim: true };
  return { cmd: 'xdg-open', args: [path.dirname(file)] };
}

function reveal(file: string) {
  const c = revealCommand(process.platform, file);
  const child = spawn(c.cmd, c.args, { detached: true, stdio: 'ignore', windowsHide: false, windowsVerbatimArguments: !!c.verbatim });
  child.on('error', e => log('打开文件夹失败', e.message));
  child.unref();
}

function about() {
  const read = (f: string) => { try { return readFileSync(f, 'utf8'); } catch { return ''; } };
  let engine = '';
  try { engine = JSON.parse(read(path.join(KV, 'engine', 'node_modules', 'hyperframes', 'package.json'))).version ?? ''; } catch { /* 没装引擎 */ }
  return { version: read(path.join(KV, 'VERSION')).trim(), engine, node: process.versions.node, notice: read(path.join(KV, 'NOTICE.md')) };
}
const safeDir = (d: string) => { try { return readdirSync(d, { withFileTypes: true }).filter(e => e.isDirectory() && !e.name.startsWith('.')).map(e => e.name); } catch { return []; } };

// ---------- 代理 ----------
const INJECT = '<script src="/kv/boot.js"></script><link rel="stylesheet" href="/kv/kv.css"><link rel="icon" href="/kv/logo.svg" type="image/svg+xml">';

function proxy(req: IncomingMessage, res: ServerResponse, c: Current) {
  const isDoc = req.method === 'GET' && (req.url === '/' || req.url!.startsWith('/?') || req.url === '/index.html');
  const headers = { ...req.headers, host: `127.0.0.1:${c.port}` };
  if (isDoc) delete headers['accept-encoding'];
  const up = http.request({ host: '127.0.0.1', port: c.port, method: req.method, path: req.url, headers }, upRes => {
    if (isDoc && String(upRes.headers['content-type'] ?? '').includes('text/html')) {
      let s = ''; upRes.setEncoding('utf8'); upRes.on('data', d => (s += d));
      upRes.on('end', () => {
        const html = s.replace(/<link[^>]*rel=["'](?:shortcut )?icon["'][^>]*>/gi, '').replace(/<head>/i, '<head>' + INJECT).replace(/<title>[^<]*<\/title>/i, `<title>${escapeHtml(c.name)} · Kvideo 剪辑台</title>`);
        const h = { ...upRes.headers }; delete h['content-length']; delete h['content-encoding'];
        res.writeHead(upRes.statusCode ?? 200, h); res.end(html);
      });
      return;
    }
    res.writeHead(upRes.statusCode ?? 502, upRes.headers);
    upRes.pipe(res);
  });
  up.on('error', e => { if (!res.headersSent) sendJson(res, 502, { error: '剪辑台引擎没响应：' + e.message }); else res.destroy(); });
  req.pipe(up);
}

const escapeHtml = (s: string) => s.replace(/[&<>"]/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]!));

// ---------- 路由 ----------
async function handle(req: IncomingMessage, res: ServerResponse) {
  const url = new URL(req.url ?? '/', `http://127.0.0.1:${PORT}`);
  // 只接本机来源；改东西的请求要求 Origin 是自己（防别的网页跨站调用）
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    const origin = req.headers.origin;
    if (origin && !/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(origin)) return sendJson(res, 403, { error: '不接受别的网站的请求' });
  }
  const p = url.pathname;
  if (p === '/kv' || p === '/kv/' || (p === '/' && !current)) return sendFile(res, path.join(WEB, 'home.html'));
  if (p === '/kv/open') {
    const dir = url.searchParams.get('dir');
    if (!dir) return sendJson(res, 400, { error: '缺 dir' });
    try {
      const c = await (switching = open(dir));
      res.writeHead(302, { Location: `/#project/${encodeURIComponent(c.id)}` }); res.end();
    } catch (e) { sendJson(res, 400, { error: (e as Error).message }); }
    finally { switching = null; }
    return;
  }
  if (p === '/kv/about' || p === '/kv/about/') return sendFile(res, path.join(WEB, 'about.html'));
  if (p === '/kv/api/about') return sendJson(res, 200, about());
  if (p === '/kv/api/renders') return sendJson(res, 200, current ? listRenders(current.dir) : { dir: null, files: [] });
  if (p === '/kv/api/reveal' && req.method === 'POST') {
    if (!current) return sendJson(res, 409, { error: '剪辑台还没打开工程' });
    const name = String((await readBody(req).catch(() => ({})))?.name ?? '');
    const file = path.join(current.dir, 'renders', path.basename(name));
    if (!name || path.basename(name) !== name || !existsSync(file)) return sendJson(res, 404, { error: '没找到这个导出文件' });
    reveal(file);
    return sendJson(res, 200, { ok: true, path: file });
  }
  if (p === '/kv/api/state') return sendJson(res, 200, { project: current?.dir ?? null, id: current?.id ?? null, name: current?.name ?? null, episode: current?.episode ?? null, enginePort: current?.port ?? null, ...(current ? projectSize(current.dir) : {}) });
  if (p === '/kv/api/projects') return sendJson(res, 200, { projects: listProjects(), current: current?.dir ?? null });
  if (p === '/kv/api/stop' && req.method === 'POST') { sendJson(res, 200, { ok: true }); setTimeout(shutdown, 100); return; }
  if (p.startsWith('/kv/api/review')) return reviewHttp(req, res, url, () => current);
  if (p.startsWith('/kv/api/subs')) return subsHttp(req, res, url, () => current);
  if (p.startsWith('/kv/api/insert/')) return insertHttp(req, res, url, () => current);
  if (p.startsWith('/kv/api/templates') || p.startsWith('/kv/templates')) return templatesHttp(req, res, url);
  if (p.startsWith('/kv/')) {
    const file = path.join(WEB, p.slice(4));
    if (!file.startsWith(WEB + path.sep)) return sendJson(res, 403, { error: '路径不对' });
    return sendFile(res, file);
  }
  if (switching) await switching.catch(() => null);
  if (!current) return sendFile(res, path.join(WEB, 'home.html'));
  await current.ready.catch(() => null);
  return proxy(req, res, current);
}

const server = http.createServer((req, res) => {
  handle(req, res).catch(e => { log('出错', e?.stack ?? e); if (!res.headersSent) sendJson(res, 500, { error: String(e?.message ?? e) }); else res.destroy(); });
});

// WebSocket（引擎用来推送文件变化、热刷新）原样转发
server.on('upgrade', (req, socket, head) => {
  const c = current;
  if (!c) return socket.destroy();
  const up = net.connect(c.port, '127.0.0.1', () => {
    const lines = [`${req.method} ${req.url} HTTP/${req.httpVersion}`];
    for (let i = 0; i < req.rawHeaders.length; i += 2) {
      const k = req.rawHeaders[i]!, v = req.rawHeaders[i + 1]!;
      lines.push(`${k}: ${k.toLowerCase() === 'host' ? `127.0.0.1:${c.port}` : v}`);
    }
    up.write(lines.join('\r\n') + '\r\n\r\n');
    if (head?.length) up.write(head);
    up.pipe(socket); socket.pipe(up);
  });
  up.on('error', () => socket.destroy()); socket.on('error', () => up.destroy());
});

function shutdown() {
  stopChild(current);
  try { const s = JSON.parse(readFileSync(STATE, 'utf8')); if (s.pid === process.pid) rmSync(STATE, { force: true }); } catch { /* */ }
  server.close();
  setTimeout(() => process.exit(0), 300);
}
process.on('SIGTERM', shutdown);
process.on('SIGINT', shutdown);

server.listen(PORT, '127.0.0.1', async () => {
  log('Kvideo 剪辑台服务启动，端口', PORT, '进程号', process.pid);
  saveState();
  const first = args.get('project');
  if (first) { try { await open(first); } catch (e) { log('打开工程失败', (e as Error).message); } }
});
server.on('error', e => { log('启动失败', e.message); process.exit(1); });
