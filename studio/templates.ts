// 模板库页面：/kv/templates（挑选页）、/kv/api/templates（列表，来自 tools/template.py）、/kv/templates/files/…（封面、演示页）。
import { execFile } from 'node:child_process';
import { existsSync } from 'node:fs';
import type { IncomingMessage, ServerResponse } from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { sendFile, sendJson } from './common.ts';

const KV = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const LIB = path.join(KV, 'library', 'templates');
let cache: { at: number; rows: unknown[] } | null = null;

function python() {
  const venv = process.platform === 'win32' ? path.join(KV, 'tools', '.venv', 'Scripts', 'python.exe') : path.join(KV, 'tools', '.venv', 'bin', 'python');
  return existsSync(venv) ? venv : process.platform === 'win32' ? 'python' : 'python3';
}

function list(): Promise<unknown[]> {
  if (cache && Date.now() - cache.at < 10 * 60_000) return Promise.resolve(cache.rows);
  return new Promise((resolve, reject) => {
    execFile(python(), ['-X', 'utf8', path.join(KV, 'tools', 'template.py'), 'search', '--top', '5000', '--json'], { maxBuffer: 32 * 1024 * 1024, windowsHide: true, env: { ...process.env, PYTHONIOENCODING: 'utf-8' } }, (err, out, errText) => {
      if (err) return reject(new Error(String(errText || err.message).trim().split('\n').pop()));
      try { const rows = JSON.parse(out); cache = { at: Date.now(), rows }; resolve(rows); } catch (e) { reject(e as Error); }
    });
  });
}

export async function templatesHttp(req: IncomingMessage, res: ServerResponse, url: URL) {
  const p = url.pathname;
  if (p === '/kv/templates' || p === '/kv/templates/') return sendFile(res, path.join(KV, 'studio', 'web', 'templates.html'));
  if (p === '/kv/api/templates') {
    try { return sendJson(res, 200, { templates: await list() }); }
    catch (e) { return sendJson(res, 500, { error: '读不出模板库：' + (e as Error).message }); }
  }
  if (p.startsWith('/kv/templates/files/')) {
    const rel = decodeURIComponent(p.slice('/kv/templates/files/'.length));
    const file = path.resolve(LIB, rel);
    if (!file.startsWith(LIB + path.sep)) return sendJson(res, 403, { error: '路径不对' });
    return sendFile(res, file, 'max-age=3600');
  }
  return sendJson(res, 404, { error: '没有这个页面' });
}
