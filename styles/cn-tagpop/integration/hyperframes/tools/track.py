#!/usr/bin/env python3
"""放大镜跟踪：用 OpenCV 模板匹配，算出“要放大的那个部位”在每个时刻的位置，给 TP.loupe 的 track 参数用。

用法:
  python track.py <原片.mp4> <输出.json> <名字>=<开始秒>,<结束秒>,<x>,<y>[,<模板更新率>] [...]
  x、y 是 1080×1920 画布坐标（原片按 cover 铺满画布时的位置）。模板更新率默认 0.3：
    目标形状一直在变（拉领口、搓衣摆的手）用 0.3–0.4；想“钉住”某个固定部位（脖子领口）用 0.1–0.15。

输出: {"名字": [[t, x, y], ...], ...}，每 1/15 秒一个点，已做 5 点平滑。y 不会超过 1700。
依赖: opencv-python、numpy。

核对: 跑完一定要按轨迹把每个时刻的局部裁出来看一眼（见 INTEGRATION.md），匹配度低于 0.5 的段会原地停住，
      目标被手挡住时跟踪可能跳到手上 —— 换起点或降低更新率重跑。
"""
import sys, json
import cv2
import numpy as np


def main():
    if len(sys.argv) < 4:
        print(__doc__); sys.exit(1)
    src, out_path = sys.argv[1], sys.argv[2]
    cap = cv2.VideoCapture(src)
    vw, vh = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    S = max(1080 / vw, 1920 / vh)                     # cover 铺满的缩放
    ox, oy = (vw * S - 1080) / 2, (vh * S - 1920) / 2  # 裁掉的边

    def frame(t):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, f = cap.read()
        if not ok: raise SystemExit(f"读不到 {t}s 的帧")
        return cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)

    result = {}
    for job in sys.argv[3:]:
        name, spec = job.split("=", 1)
        v = [float(a) for a in spec.split(",")]
        s, e, px, py = v[:4]
        ad = v[4] if len(v) > 4 else 0.3
        x, y = (px + ox) / S, (py + oy) / S
        P, R = 75 / S * 1.5, 110 / S * 1.5           # 模板半宽、搜索半径（原片像素）
        f = frame(s)
        tpl = f[int(y - P):int(y + P), int(x - P):int(x + P)].copy()
        pts, t = [], s
        while t <= e + 1e-6:
            f = frame(t)
            x0, y0 = int(max(0, x - P - R)), int(max(0, y - P - R))
            x1, y1 = int(min(f.shape[1], x + P + R)), int(min(f.shape[0], y + P + R))
            res = cv2.matchTemplate(f[y0:y1, x0:x1], tpl, cv2.TM_CCOEFF_NORMED)
            _, mv, _, ml = cv2.minMaxLoc(res)
            if mv > 0.45:
                x, y = x0 + ml[0] + tpl.shape[1] / 2, y0 + ml[1] + tpl.shape[0] / 2
                new = f[int(y - P):int(y + P), int(x - P):int(x + P)]
                if new.shape == tpl.shape:
                    tpl = cv2.addWeighted(tpl, 1 - ad, new, ad, 0)
            pts.append([t, x * S - ox, y * S - oy, mv])
            t += 1 / 15
        a = np.array(pts)
        sm = a.copy()
        for i in range(len(a)):
            lo, hi = max(0, i - 2), min(len(a), i + 3)
            sm[i, 1:3] = a[lo:hi, 1:3].mean(0)
        result[name] = [[round(float(r[0]), 3), round(float(r[1]), 1), round(float(min(r[2], 1700)), 1)] for r in sm]
        print(name, "匹配度", [round(p[3], 2) for p in pts][::3],
              f"x {a[:, 1].min():.0f}-{a[:, 1].max():.0f}  y {a[:, 2].min():.0f}-{a[:, 2].max():.0f}")
    json.dump(result, open(out_path, "w"))
    print("写入", out_path)


if __name__ == "__main__":
    main()
