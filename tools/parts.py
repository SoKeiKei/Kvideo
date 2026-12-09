#!/usr/bin/env python3
"""HyperFrames 现成零件目录：查、列、装。只用标准库。

  python3 tools/parts.py search 字幕 高亮 [--type component|block|moment|reference] [--ratio 9/16] [--limit 20]
  python3 tools/parts.py list --by-use
  python3 tools/parts.py add <id> <工程目录>

目录文件：library/parts/hyperframes.json（HyperFrames 公开零件库的快照，来源见 NOTICE.md）。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

KV = Path(__file__).resolve().parent.parent
CATALOG = KV / "library/parts/hyperframes.json"
CLI = KV / "engine/node_modules/hyperframes/bin/hyperframes.mjs"

# 中文同义词 -> 英文标签/标题词（小写）
SYN = {
    "字幕": ["caption", "captions", "subtitle", "caption-style", "karaoke"],
    "subtitle": ["caption", "captions", "caption-style"],
    "转场": ["transition", "wipe", "cut", "dissolve", "reveal"],
    "过渡": ["transition", "wipe", "dissolve"],
    "切换": ["transition", "cut", "swap"],
    "人名条": ["lower-third", "lower third", "name"],
    "名字条": ["lower-third", "lower third"],
    "标题条": ["lower-third", "title", "headline"],
    "下三分之一": ["lower-third"],
    "花字": ["kinetic", "typography", "text-effects", "kinetic_type", "text"],
    "文字特效": ["typography", "text-effects", "kinetic"],
    "字效": ["typography", "text-effects"],
    "高亮": ["highlight", "emphasis", "sweep", "spotlight"],
    "强调": ["emphasis", "highlight", "callout"],
    "贴纸": ["sticker", "sticker_burst", "emoji"],
    "表情": ["emoji"],
    "标注": ["annotation", "callout", "handwritten", "arrow", "underline", "marker"],
    "箭头": ["arrow", "annotation"],
    "圈": ["circle", "callout"],
    "下划线": ["underline", "squiggle"],
    "数字": ["counter", "number", "count", "data", "stat"],
    "计数": ["counter", "count"],
    "数据": ["data", "chart", "stat", "counter"],
    "图表": ["chart", "graph", "data"],
    "推镜": ["camera_push", "push", "zoom", "camera"],
    "拉镜": ["unzoom", "zoom", "camera"],
    "镜头": ["camera", "push", "pan", "whip"],
    "运镜": ["camera", "push", "pan"],
    "遮罩": ["mask_reveal", "mask", "clip-path", "reveal"],
    "揭示": ["reveal", "mask_reveal"],
    "背景": ["background", "texture", "gradient", "grain"],
    "氛围": ["background", "texture", "grain", "vignette", "overlay", "light"],
    "颗粒": ["grain", "texture"],
    "暗角": ["vignette"],
    "光效": ["light", "sweep", "glow"],
    "口播": ["a-roll", "talking", "talking-head", "presenter", "reference"],
    "硬切": ["hard_cut", "hard-cut", "cut"],
    "手绘": ["handwritten", "hand-drawn", "hw"],
    "弹窗": ["notification", "pop", "overlay", "card"],
    "通知": ["notification"],
    "打字": ["typing", "type", "typewriter"],
    "故障": ["glitch"],
    "霓虹": ["neon", "glow"],
    "撕纸": ["torn paper", "paper"],
    "光标": ["cursor", "pointer"],
    "鼠标": ["cursor", "pointer"],
    "手机": ["phone", "device", "mock-ui"],
    "片头": ["intro", "title"],
    "片尾": ["outro", "cta"],
    "号召": ["cta"],
    "社交": ["social", "tiktok"],
    "进度": ["progress", "countdown"],
    "倒计时": ["countdown"],
}

# 用途分组：(组名, 匹配的 tag/标题词)。靠前的优先。
USES = [
    ("字幕样式", ["caption-style", "captions", "karaoke"]),
    ("转场", ["transition", "transition-primitive", "wipe", "cut_to_black", "whip-pan", "match-cut", "dissolve"]),
    ("人名条与标题条", ["lower-third", "lower third", "title-card", "name-card"]),
    ("关键词强调与花字", ["typography", "kinetic", "kinetic_type", "text-effects", "highlight", "emphasis", "text-treatment", "anchored_word_cuts"]),
    ("数字与数据", ["counter", "data", "chart", "stat", "countdown", "graph"]),
    ("贴纸与标注", ["sticker", "sticker_burst", "annotation", "callout", "handwritten", "emoji", "arrow"]),
    ("背景与氛围", ["background", "texture", "grain", "vignette", "gradient", "light", "overlay", "glow"]),
    ("镜头运动", ["camera", "camera_push", "parallax", "zoom", "push", "pan", "mask_reveal"]),
]
REF_USE = "口播参考案例"
OTHER = "其他"


def load():
    if not CATALOG.exists():
        sys.exit("找不到零件目录文件 library/parts/hyperframes.json（随项目带）。用 python3 tools/kv.py repair 还原，或直接用引擎自带的：python3 tools/kv.py hf <集> catalog <关键词>")
    return json.loads(CATALOG.read_text(encoding="utf-8"))["entries"]


def kind(e):
    return e.get("collection", "")


def name_of(e):
    """registry 里的名字：sourceUrl 里 components/<名字>/ 或 blocks/<名字>/。"""
    m = re.search(r"/registry/(?:components|blocks)/([^/]+)/", e.get("sourceUrl", ""))
    return m.group(1) if m else ""


def can_add(e):
    return kind(e) in ("component", "block") and bool(name_of(e))


def haystack(e):
    return " ".join([e.get("id", ""), e.get("title", ""), e.get("description", ""), " ".join(e.get("tags", []))]).lower()


def use_of(e):
    if kind(e) == "reference":
        return REF_USE
    tags = [t.lower() for t in e.get("tags", [])]
    title = e.get("title", "").lower()
    eid = e.get("id", "").lower()
    for use, keys in USES:
        for k in keys:
            if k in tags or k in title or k in eid:
                return use
    return OTHER


def is_portrait(e):
    r = e.get("ratio") or ""
    return r in ("9/16", "1080/1920", "1440/2560")


def short(s, n=70):
    s = (s or "").replace("\n", " ").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def preview(e):
    return e.get("resultVideo") or e.get("video") or e.get("poster") or "（无预览）"


def expand(words):
    """每个查询词 -> 一组备选词（原词 + 同义词）。"""
    groups = []
    for w in words:
        w = w.lower()
        alts = {w}
        for zh, en in SYN.items():
            if zh in w or w in zh and len(w) > 1:
                alts.update(en)
        groups.append(alts)
    return groups


def cmd_search(a):
    es = load()
    groups = expand(a.words)
    out = []
    for e in es:
        if a.type and kind(e) != a.type:
            continue
        if a.ratio and (e.get("ratio") or "").replace("1080/1920", "9/16") != a.ratio:
            continue
        h = haystack(e)
        tags = [t.lower() for t in e.get("tags", [])]
        title = e.get("title", "").lower()
        score = 0
        for g in groups:
            hit = 0
            for w in g:
                if w in tags:
                    hit = max(hit, 3)
                elif w in title:
                    hit = max(hit, 3)
                elif w in h:
                    hit = max(hit, 1)
            if hit == 0:
                score = -1
                break
            score += hit
        if score < 0:
            continue
        if can_add(e):
            score += 1  # 能直接装的优先
        if is_portrait(e):
            score += 1
        out.append((score, e))
    out.sort(key=lambda x: (-x[0], x[1].get("id", "")))
    if not out:
        print("没找到。换个说法试试，或看 `python3 tools/parts.py list --by-use`。")
        return
    print(f"找到 {len(out)} 个，显示前 {min(a.limit, len(out))} 个。")
    for _, e in out[: a.limit]:
        add_txt = f"能装：parts.py add {e['id']} <工程目录>" if can_add(e) else "只能看（参考片段）"
        ratio = e.get("ratio") or "-"
        print(f"\n{e['id']}  [{kind(e)}·{use_of(e)}·{ratio}]")
        print(f"  {e.get('title','')}")
        if e.get("description"):
            print(f"  {short(e['description'], 90)}")
        print(f"  {add_txt}")
        print(f"  预览：{preview(e)}")


def cmd_list(a):
    es = load()
    groups = {}
    for e in es:
        groups.setdefault(use_of(e), []).append(e)
    order = [u for u, _ in USES] + [REF_USE, OTHER]
    for u in order:
        items = groups.get(u, [])
        if not items:
            continue
        print(f"\n== {u}（{len(items)}）==")
        if u == OTHER and not a.all:
            print("  （略，加 --all 全列）")
            continue
        shown = items if a.all or len(items) <= a.per_group else items[: a.per_group]
        # 优先显示能装的、竖屏的
        items_sorted = sorted(items, key=lambda e: (not can_add(e), not is_portrait(e), e["id"]))
        shown = items_sorted if a.all else items_sorted[: a.per_group]
        for e in shown:
            mark = "装" if can_add(e) else "看"
            print(f"  [{mark}] {e['id']}  {short(e.get('title',''), 40)}  ({e.get('ratio') or '-'})")
        if len(items) > len(shown):
            print(f"  … 还有 {len(items) - len(shown)} 个，用 search 查，或加 --all")


def find_entry(es, key):
    key = key.strip()
    for e in es:
        if e["id"] == key:
            return e
    for e in es:
        if can_add(e) and name_of(e) == key:
            return e
    low = key.lower()
    for e in es:
        if e["id"].lower() == low or e["id"].lower() == "hf-component-" + low or e["id"].lower() == "hf-block-" + low:
            return e
    return None


def cmd_add(a):
    es = load()
    e = find_entry(es, a.id)
    if not e:
        sys.exit(f"目录里没有 {a.id}。先用 search 查 id。")
    if not can_add(e):
        print(f"{e['id']} 是{kind(e)}，不能 add，只能当参考看。")
        print(f"这是参考片段，看预览：{preview(e)}")
        if e.get("sourceUrl"):
            print(f"来源：{e['sourceUrl']}")
        return
    if not CLI.exists():
        sys.exit("找不到视频引擎命令行（engine/node_modules/hyperframes）。先运行 python3 tools/kv.py init --engine")
    if not shutil.which("node"):
        sys.exit("没找到 node。")
    proj = Path(a.dir).expanduser().resolve()
    if not proj.is_dir():
        sys.exit(f"目录不存在：{proj}")
    if not (proj / "hyperframes.json").exists():
        (proj / "hyperframes.json").write_text(json.dumps({
            "registry": "https://raw.githubusercontent.com/heygen-com/hyperframes/main/registry",
            "paths": {"blocks": "compositions", "components": "compositions/components", "assets": "assets"},
        }, indent=2), encoding="utf-8")
        print("（目录里没有 hyperframes.json，已建一个最小的）")
    name = name_of(e)
    print("提示：add 要联网，从 GitHub 取零件；装好后零件文件在本地，渲染时字体和 gsap 脚本也可能联网。")
    sys.path.insert(0, str(KV / "tools"))
    import project  # 和 kv.py hf 同一套引擎环境（缓存目录、版本历史、不上报）
    r = subprocess.run(["node", str(CLI), "add", name, "--dir", str(proj), "--no-clipboard", "--json"],
                       capture_output=True, text=True, env=project.engine_env())
    try:
        res = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        print("add 失败：")
        print((r.stderr or r.stdout)[-1500:])
        sys.exit(1)
    if not res.get("ok", True) and res.get("errors"):
        print("add 失败：", res["errors"])
        sys.exit(1)
    cfg = json.loads((proj / "hyperframes.json").read_text(encoding="utf-8"))
    files = [i["target"] for i in cfg.get("registryItems", []) if i["name"] == name]
    if not files and res.get("written"):
        files = [str(Path(p).relative_to(proj)) for p in res["written"]]
    print(f"\n已装 {name}（{e.get('title','')}）。生成文件：")
    for f in files:
        print(f"  {f}")
    snippet = res.get("snippet")
    if snippet and snippet.lstrip().startswith("<div"):
        snippet = snippet.replace('<div ', f'<div id="{name}" data-start="0" data-track-index="2" ', 1)
        snippet = snippet.replace('data-width="1920" data-height="1080"', 'data-width="1080" data-height="1920"')
    elif files:
        snippet = (f'<div id="{name}" data-composition-id="{name}" data-composition-src="{files[0]}" '
                   f'data-start="0" data-duration="5" data-track-index="2" data-width="1080" data-height="1920"></div>')
    print("\n怎么用：把下面这段放进 index.html 的根元素里（改 data-start、data-duration 到需要的时间）：")
    print("  " + snippet)
    # 竖屏提示
    for f in files:
        p = proj / f
        if p.exists():
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if re.search(r"\b1920\b", txt) and not is_portrait(e):
                print(f"\n注意：{f} 里写死了 1920 宽（横屏）。竖屏 1080x1920 要改：")
                print("  body/根容器宽高 1920x1080 -> 1080x1920；data-width/data-height 对调；")
                print("  文字换行宽度若按 1920 算的（如 1620）改小到约 960；位置（bottom/left）按竖屏重排。")
            if "<template>" not in txt:
                print(f"  {f} 不是标准子页面，若挂载后位置不对，给它的 #root 加 position:absolute; inset:0。")
            if re.search(r"WORDS\s*=|text:\s*\"", txt):
                print(f"  {f} 里的字/时间是示例，要换成本集的逐句时间和文案。")
    print(f"\n预览：{preview(e)}")
    print("装完跑 hyperframes check 和 snapshot 看一眼。许可以 registry 说明为准。")


def main():
    ap = argparse.ArgumentParser(description="HyperFrames 现成零件：查、列、装")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="按用途或关键词查，中英文都行")
    s.add_argument("words", nargs="+")
    s.add_argument("--type", choices=["component", "block", "moment", "reference", "example"])
    s.add_argument("--ratio", help="如 9/16")
    s.add_argument("--limit", type=int, default=20)
    s.set_defaults(fn=cmd_search)
    l = sub.add_parser("list", help="按用途分组列出")
    l.add_argument("--by-use", action="store_true", default=True)
    l.add_argument("--per-group", type=int, default=12)
    l.add_argument("--all", action="store_true")
    l.set_defaults(fn=cmd_list)
    d = sub.add_parser("add", help="装到工程目录")
    d.add_argument("id")
    d.add_argument("dir")
    d.set_defaults(fn=cmd_add)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
