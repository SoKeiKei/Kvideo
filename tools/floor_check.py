#!/usr/bin/env python3
"""画面底线检查：看渲出来的草稿，查“空、停、翻页”这几类一眼就难看的毛病。不改任何文件。

用法：python3 tools/floor_check.py <草稿.mp4> [--json] [--tail 秒]
  --tail 秒   片尾落版占几秒（默认 4）：这段里允许画面空、允许静止，但静止不能超过 3.5 秒
  --json      输出 JSON（含 failures、warnings、stats）

查什么（都按画面像素算，和用哪个引擎、哪个风格无关）：
  失败项（退出码 1，必须改）：
    - 长时间静止：片尾以外，画面几乎不动超过 2 秒（字落定后要有别的东西在动：素材在播、镜头在走、下一个元素进来）
    - 结尾定格太长：片尾静止超过 3.5 秒
    - 空画面：片尾以外，画面几乎空白（只有一点光、一根线、一行小字）连续超过 1.5 秒，或累计超过全片 20%
    - 像翻页 PPT：连续 3 个以上镜头都是“停 1.2 秒以上、落定后不动的卡片”，而且版式几乎一样（卡点快切不算）
    - 大部分是静止卡片：落定后不动的镜头占全片一半以上
  提醒项（不改变退出码，逐条看是不是有意的）：
    - 静止 1.2–2 秒、空画面 0.8–1.5 秒、两张相邻卡片版式几乎一样
    - 一帧闪：某一帧和前后两帧都差很多、前后两帧却几乎一样（多半是元素闪了一下、穿帮；有意的闪白可以忽略）
注意：这只是底线。过了不代表好看，只代表没有这几类明显毛病；好不好看还要对照镜头配方的样片看帧。
小字、出画、遮挡这类问题用 hyperframes check 查（text_below_floor 等），这里不重复。
"""
import argparse, json, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from kvconfig import cfg

W, H, FPS = 128, 72, 8          # 缩小后分析：够看出空、停、版式，速度快
STILL_DIFF = 0.8                # 相邻两帧平均灰度差低于它，算“没动”（0–255）
EMPTY_EDGE = 0.02               # 有边缘的像素占比低于 2%，算“几乎空白”
CUT_DIFF = 40                   # 相邻帧差高于它，算切换
STILL_FAIL, STILL_WARN = 2.0, 1.2
TAIL_STILL_FAIL = 3.5
EMPTY_FAIL, EMPTY_WARN, EMPTY_SHARE = 1.5, 0.8, 0.20
SAME_LAYOUT = 0.6               # 两张卡片版式相似度（0–1）高于它，算“几乎一样”
CARD_MIN = 1.2                  # 镜头至少停这么久才算“卡片”；更短的是卡点快切，不算翻页


def mmss(t):
    m, s = divmod(max(0.0, t), 60)
    return f'{int(m)}:{s:04.1f}'


def read_frames(path):
    ff = cfg('ffmpeg') or 'ffmpeg'
    cmd = [ff, '-v', 'error', '-i', str(path), '-vf',
           f'fps={FPS},scale={W}:{H}:flags=area,format=gray', '-f', 'rawvideo', '-']
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise SystemExit('读不了视频：' + r.stderr.decode('utf-8', 'replace')[-300:])
    n = len(r.stdout) // (W * H)
    return [r.stdout[i * W * H:(i + 1) * W * H] for i in range(n)]


def edge_map(f):
    """返回 (边缘像素占比, 16×9 格子里哪些格有内容)。"""
    cnt, cells = 0, [0] * (16 * 9)
    for y in range(1, H - 1):
        r = y * W
        cy = y * 9 // H
        for x in range(1, W - 1):
            i = r + x
            if abs(f[i + 1] - f[i - 1]) + abs(f[i + W] - f[i - W]) > 48:
                cnt += 1
                cells[cy * 16 + x * 16 // W] += 1
    per = (W // 16) * (H // 9)
    return cnt / ((W - 2) * (H - 2)), frozenset(i for i, c in enumerate(cells) if c > per * 0.06)


def mean_diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def runs(flags):
    """[(开始帧, 结束帧不含)]：flags 连续为 True 的段。"""
    out, s = [], None
    for i, v in enumerate(flags + [False]):
        if v and s is None:
            s = i
        elif not v and s is not None:
            out.append((s, i)); s = None
    return out


def jaccard(a, b):
    if not a and not b:
        return 1.0
    return len(a & b) / max(1, len(a | b))


def flashes(path):
    """按原帧率逐帧（缩到 48×27）找“一帧闪”。返回 [时刻秒]。"""
    ff = cfg('ffmpeg') or 'ffmpeg'
    w, h = 48, 27
    r = subprocess.run([ff, '-v', 'error', '-i', str(path), '-vf', f'scale={w}:{h}:flags=area,format=gray', '-f', 'rawvideo', '-'], capture_output=True)
    pr = subprocess.run([(cfg('ffprobe') or 'ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=avg_frame_rate', '-of', 'csv=p=0', str(path)], capture_output=True, text=True)
    try:
        a, _, b = pr.stdout.strip().partition('/'); fps = float(a) / float(b or 1)
    except ValueError:
        fps = 30.0
    fr = [r.stdout[i * w * h:(i + 1) * w * h] for i in range(len(r.stdout) // (w * h))]
    out = []
    for i in range(1, len(fr) - 1):
        d1, d2, d0 = mean_diff(fr[i - 1], fr[i]), mean_diff(fr[i], fr[i + 1]), mean_diff(fr[i - 1], fr[i + 1])
        if d1 > 9 and d2 > 9 and d0 < min(d1, d2) * 0.3:
            out.append(round(i / fps, 2))
    return out


def analyse(path, tail):
    fs = read_frames(path)
    n = len(fs)
    if n < FPS:
        raise SystemExit('视频太短，没法检查')
    dur = n / FPS
    tail_start = max(0.0, dur - tail)
    em = [edge_map(f) for f in fs]
    dens = [e[0] for e in em]
    diff = [0.0] + [mean_diff(fs[i], fs[i - 1]) for i in range(1, n)]
    fails, warns = [], []

    # 1. 静止
    for s, e in runs([d < STILL_DIFF for d in diff]):
        t0, t1 = max(0, s - 1) / FPS, e / FPS
        L = t1 - t0
        if t1 >= dur - 0.2 and t0 >= tail_start - 1.0:
            if L > TAIL_STILL_FAIL:
                fails.append(f'结尾定格太长：{mmss(t0)}–{mmss(t1)} 静止 {L:.1f} 秒（落版最后一行停 1.5–3 秒就够）')
            continue
        if L >= STILL_FAIL:
            fails.append(f'长时间静止：{mmss(t0)}–{mmss(t1)} 画面几乎不动 {L:.1f} 秒')
        elif L >= STILL_WARN:
            warns.append(f'静止偏长：{mmss(t0)}–{mmss(t1)} 不动 {L:.1f} 秒')

    # 2. 空画面
    body = [i for i in range(n) if i / FPS < tail_start]
    empty_flags = [dens[i] < EMPTY_EDGE and i / FPS < tail_start for i in range(n)]
    for s, e in runs(empty_flags):
        L = (e - s) / FPS
        if L >= EMPTY_FAIL:
            fails.append(f'空画面：{mmss(s / FPS)}–{mmss(e / FPS)} 画面几乎空白 {L:.1f} 秒')
        elif L >= EMPTY_WARN:
            warns.append(f'空画面偏长：{mmss(s / FPS)}–{mmss(e / FPS)} 几乎空白 {L:.1f} 秒（过渡中一闪可以，停住不行）')
    share = sum(empty_flags) / max(1, len(body))
    if share > EMPTY_SHARE:
        fails.append(f'空画面太多：片尾以外有 {share * 100:.0f}% 的时间画面几乎空白')

    # 3. 镜头：按切换分段，看每段落定后动不动、版式像不像
    cuts = [0] + [i for i in range(1, n) if diff[i] > CUT_DIFF] + [n]
    shots = []
    for a, b in zip(cuts, cuts[1:]):
        if b - a < 2:
            continue
        settle = min(b - 1, a + int(0.4 * FPS))
        inner = sorted(diff[settle + 1:b]) or [0.0]
        motion = inner[len(inner) // 2]
        mid = (settle + b) // 2
        shots.append({'start': a / FPS, 'end': b / FPS, 'still': motion < STILL_DIFF,
                      'layout': em[mid][1], 'dens': dens[mid]})
    body_shots = [s for s in shots if s['start'] < tail_start]
    still_time = sum(min(s['end'], tail_start) - s['start'] for s in body_shots if s['still'] and s['end'] - s['start'] >= CARD_MIN)
    if tail_start > 0 and still_time / tail_start > 0.5:
        fails.append(f'大部分是静止卡片：片尾以外 {still_time / tail_start * 100:.0f}% 的时间，镜头落定后就不动了')
    # 连续相似静止卡片
    i = 0
    while i < len(body_shots):
        j = i
        card = lambda s: s['still'] and s['end'] - s['start'] >= CARD_MIN
        while (j + 1 < len(body_shots) and card(body_shots[j]) and card(body_shots[j + 1])
               and jaccard(body_shots[j]['layout'], body_shots[j + 1]['layout']) >= SAME_LAYOUT):
            j += 1
        k = j - i + 1
        if k >= 3:
            fails.append(f'像翻页 PPT：{mmss(body_shots[i]["start"])}–{mmss(body_shots[j]["end"])} 连续 {k} 张落定不动、版式几乎一样的卡片')
        elif k == 2:
            warns.append(f'两张相邻卡片版式几乎一样：{mmss(body_shots[i]["start"])}–{mmss(body_shots[j]["end"])}')
        i = j + 1

    fl = flashes(path)
    if fl:
        warns.append(f'一帧闪 {len(fl)} 处：' + '，'.join(mmss(t) for t in fl[:6]) + '（某一帧和前后都不一样，多半是元素闪了一下或穿帮，逐帧看）')

    lens = [s['end'] - s['start'] for s in shots]
    stats = {'时长秒': round(dur, 2), '镜头数': len(shots),
             '平均镜头秒': round(sum(lens) / max(1, len(lens)), 2),
             '空画面占比': round(share, 3), '静止卡片占比': round(still_time / max(0.01, tail_start), 3)}
    return fails, warns, stats


def main():
    ap = argparse.ArgumentParser(description='画面底线检查', usage='python3 tools/floor_check.py <草稿.mp4> [--tail 秒] [--json]')
    ap.add_argument('file')
    ap.add_argument('--tail', type=float, default=4.0, help='片尾落版占几秒（默认 4）')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    fails, warns, stats = analyse(a.file, a.tail)
    if a.json:
        print(json.dumps({'failures': fails, 'warnings': warns, 'stats': stats}, ensure_ascii=False, indent=1))
    else:
        print(f'画面底线检查：{a.file}')
        print('  ' + '，'.join(f'{k} {v}' for k, v in stats.items()))
        for f in fails:
            print('  ✗ ' + f)
        for w in warns:
            print('  △ ' + w)
        if not fails:
            print('  底线通过（只说明没有空、停、翻页这几类明显毛病；好不好看还要对照样片看帧）')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
