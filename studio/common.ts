// 审片、字幕共用：错误类型、原子写盘、同文件排队、集卡字段、字幕字数上限。
import { mkdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { createReadStream, statSync } from 'node:fs';
import type { IncomingMessage, ServerResponse } from 'node:http';
import path from 'node:path';

export class KvideoError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.status = status; }
}

export const sha256 = (text: string | Buffer) => createHash('sha256').update(text).digest('hex');

export async function writeAtomic(file: string, content: string | Buffer) {
  await mkdir(path.dirname(file), { recursive: true });
  const temporary = `${file}.${process.pid}.${Date.now()}.${Math.random().toString(36).slice(2, 8)}.tmp`;
  try { await writeFile(temporary, content); await rename(temporary, file); }
  finally { await rm(temporary, { force: true }); }
}

const locks = new Map<string, Promise<unknown>>();
/** 同一个 key（一般是文件路径）的操作排队进行。只管本进程；kv.py 同时写的情况由调用方比对内容兜底。 */
export async function withLock<T>(key: string, run: () => Promise<T>): Promise<T> {
  const previous = locks.get(key) ?? Promise.resolve();
  const next = previous.catch(() => {}).then(run);
  locks.set(key, next);
  try { return await next; } finally { if (locks.get(key) === next) locks.delete(key); }
}

export async function readText(file: string): Promise<string | null> {
  try { return (await readFile(file, 'utf8')).replace(/^﻿/, ''); }
  catch (error) { if ((error as NodeJS.ErrnoException).code === 'ENOENT') return null; throw error; }
}

/** 集卡（集目录 README.md）里 “- 字段：值” 的值；没有返回空串。和 kv.py 的 card_field 同一规则。 */
export async function cardField(episodeDir: string, key: string) {
  const text = await readText(path.join(episodeDir, 'README.md')).catch(() => null);
  if (!text) return '';
  const escaped = key.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return new RegExp('^[ \\t]*-\\s*' + escaped + '[：:][ \\t]*(.*)$', 'm').exec(text)?.[1]?.trim() ?? '';
}

export const DEFAULT_SUB_MAX = 14;
/** 字幕每段字数上限：集卡指定的声线档案里的 subtitle.maxChars；读不到用 14（和 docs/阶段/4-配音.md 一致）。 */
export async function subtitleMaxChars(kv: string, episodeDir: string | null): Promise<{ max: number; source: string }> {
  if (!episodeDir) return { max: DEFAULT_SUB_MAX, source: '默认' };
  const voice = await cardField(episodeDir, '声线档案');
  if (voice && !voice.startsWith('无') && !voice.startsWith('（')) {
    const dir = path.isAbsolute(voice) ? voice : path.join(kv, voice);
    try {
      const profile = JSON.parse(await readText(path.join(dir, 'profile.json')) ?? 'null');
      const max = Number(profile?.subtitle?.maxChars);
      if (Number.isInteger(max) && max > 0 && max < 100) return { max, source: '声线档案' };
    } catch { /* 档案坏了就用默认 */ }
  }
  return { max: DEFAULT_SUB_MAX, source: '默认' };
}

// ---------- HTTP 小工具 ----------
export function sendJson(res: ServerResponse, status: number, value: unknown) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
  res.end(JSON.stringify(value));
  return true;
}

export function readBody(req: IncomingMessage, limit = 1024 * 1024): Promise<any> {
  return new Promise((resolve, reject) => {
    let size = 0; const chunks: Buffer[] = [];
    req.on('data', (d: Buffer) => { size += d.length; if (size > limit) { reject(new Error('内容太大')); req.destroy(); } else chunks.push(d); });
    req.on('end', () => { const t = Buffer.concat(chunks).toString('utf8'); try { resolve(t ? JSON.parse(t) : {}); } catch { reject(new Error('不是 JSON')); } });
    req.on('error', reject);
  });
}

const TYPES: Record<string, string> = { '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.html': 'text/html; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.webp': 'image/webp', '.mp4': 'video/mp4' };

export function sendFile(res: ServerResponse, file: string, cache = 'no-cache') {
  const info = statSync(file, { throwIfNoEntry: false });
  if (!info?.isFile()) return sendJson(res, 404, { error: '没有这个文件' });
  res.writeHead(200, { 'Content-Type': TYPES[path.extname(file).toLowerCase()] ?? 'application/octet-stream', 'Content-Length': info.size, 'Cache-Control': cache });
  createReadStream(file).pipe(res);
  return true;
}

