#!/usr/bin/env python3
"""镜头配方：查、看、装。配方在 templates/配方/<id>/，说明见 templates/配方/README.md。

用法：
  python3 tools/recipe.py list                     列出所有配方（一句话用途 + 样片接触表路径）
  python3 tools/recipe.py show <id>                看一个配方的全部变量和默认值，以及要贴进 index.html 的那一行
  python3 tools/recipe.py add <id> <工程目录> --as <这一镜的名字> --set 键=值 [--set 键=值 …] [--start 秒] [--duration 秒] [--force]
      把配方装进工程：按 --set 把变量写死，生成 compositions/<名字>.html（内部元素名自动加前缀，
      同一个配方用几次就 add 几次、起不同的名字），补齐字体 assets/fonts/kv-heavy.woff2、kv-bold.woff2
      和 assets/gsap.min.js（已有就不动），检查用到的素材在不在，然后打印要贴进 index.html 的那一行。
  例：python3 tools/recipe.py add ui-push <工程> --as ui-chat --set ui=assets/images/chat.png --set focus=200,120,900,600 --set pushAt=4
  python3 tools/recipe.py setup <工程目录>
      只装底座（不装配方）：字体、GSAP、动作库 assets/kv-motion.js，并在 index.html 里接上。
  python3 tools/recipe.py scene <工程目录> --as <这一镜的名字> [--media assets/video/xx.mp4] [--duration 4] [--bpm 120] [--start 秒]
      自己写镜头时从这里起手：生成一个用动作库写好的完整镜头（背景慢推 + 三行字按拍进来 + 荧光笔），
      画幅按工程来，然后在这个文件上改内容、改动作。比从白纸写稳。
  python3 tools/recipe.py ui-check <界面截图> [--css-width 1920]
      看一张界面截图能不能用：空白占多少、内容集中在哪，建议推近的 focus，推近后字看不看得清。
      空白太多就重截一个内容满的状态，或照真界面重画（以美观为准，功能文字不乱编）。
"""
import argparse, json, re, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RDIR = ROOT / 'templates' / '配方'
FONTS = {'kv-heavy.woff2': ROOT / 'styles' / 'cn-promo' / 'elements' / 'fonts' / 'SourceHanSansCN-Heavy.woff2',
         'kv-bold.woff2': ROOT / 'styles' / 'cn-news' / 'elements' / 'fonts' / 'SourceHanSansCN-Bold.woff2',
         'kv-regular.woff2': ROOT / 'templates' / '配方' / '_fonts' / 'kv-regular.woff2'}
# 按需字体：配方里用到（文件名出现在生成的镜头里）才复制进工程，别让每个工程都背上 8MB 的宋体
EXTRA_FONTS = {'kv-serif.woff2': ROOT / 'styles' / 'cn-knowledge' / 'elements' / 'fonts' / 'SourceHanSerifSC-Heavy.woff2',
               'kv-smiley.woff2': ROOT / 'styles' / 'cn-promo' / 'elements' / 'fonts' / 'SmileySans-Oblique.woff2',
               'kv-cute.woff2': ROOT / 'styles' / 'cn-tagpop' / 'elements' / 'fonts' / 'ZCOOLQingKeHuangYou-Regular.woff2',
               'kv-en.woff2': ROOT / 'styles' / 'cn-tagpop' / 'elements' / 'fonts' / 'Anton-Regular.woff2'}
GSAP = ROOT / 'engine' / 'node_modules' / 'gsap' / 'dist' / 'gsap.min.js'
KVM = RDIR / '_lib' / 'kv-motion.js'


def recipes():
    return sorted(p.name for p in RDIR.iterdir() if p.is_dir() and (p / f'{p.name}.html').exists())


def variables(rid):
    s = (RDIR / rid / f'{rid}.html').read_text(encoding='utf-8')
    m = re.search(r"data-composition-variables='(\[.*?\])'", s, re.S)
    return json.loads(m.group(1)) if m else []


def summary(rid):
    rd = RDIR / rid / 'README.md'
    if not rd.exists():
        return ''
    for line in rd.read_text(encoding='utf-8').splitlines():
        if line.startswith('一句话：'):
            return line[len('一句话：'):].strip()
    return ''


def cmd_list(_):
    print('镜头配方（templates/配方/，详细说明看各自的 README.md，样子看 preview.jpg）：')
    for r in recipes():
        print(f'  {r:<10} {summary(r)}')
        if (RDIR / r / 'preview.jpg').exists():
            print(f'  {"":<10} 样片：{(RDIR / r / "preview.jpg").relative_to(ROOT)}')
    print('整条怎么接：templates/配方/样片/index.html')


def cmd_show(a):
    if a.id not in recipes():
        sys.exit(f'没有这个配方：{a.id}。可用：{", ".join(recipes())}')
    print(f'{a.id}：{summary(a.id)}')
    pv = f'templates/配方/{a.id}/preview.jpg' if (RDIR / a.id / 'preview.jpg').exists() else '（预览图待补）'
    print(f'说明：templates/配方/{a.id}/README.md    样片：{pv}')
    print('变量（add 时用 --set 键=值 写死；没写的用默认值）：')
    for v in variables(a.id):
        print(f'  {v["id"]:<13} 默认 {json.dumps(v.get("default"), ensure_ascii=False):<28} {v.get("label", "")}')
    print(f'装法：python3 tools/recipe.py add {a.id} <工程目录> --as <这一镜的名字> --set 键=值 …')


def frame_size(prj):
    """工程画幅：读 index.html 根元素的 data-width / data-height；读不到按横屏 1920×1080。"""
    idx = prj / 'index.html'
    if idx.exists():
        h = idx.read_text(encoding='utf-8', errors='replace')
        m = re.search(r'<[^>]*data-composition-id="main"[^>]*>', h) or re.search(r'<[^>]*data-width="\d+"[^>]*>', h)
        if m:
            w = re.search(r'data-width="(\d+)"', m.group(0)); hh = re.search(r'data-height="(\d+)"', m.group(0))
            if w and hh:
                return int(w.group(1)), int(hh.group(1))
    return 1920, 1080


def host_line(name, start, duration, size):
    return (f'<div id="{name}" data-composition-id="{name}" data-composition-src="compositions/{name}.html" '
            f'data-start="{start or "<开始秒>"}" data-duration="{duration or "<时长秒>"}" data-track-index="<轨道号>" '
            f'data-track-kind="graphics" data-width="{size[0]}" data-height="{size[1]}"></div>')


def bake(rid, name, sets, size=(1920, 1080)):
    """把变量写死进配方：改默认值、媒体的兜底 src、合成 id 和内部元素 id（同一条片挂多次也不会撞名）。返回 (文本, 提醒)。"""
    text = (RDIR / rid / f'{rid}.html').read_text(encoding='utf-8')
    notes = []
    m = re.search(r"data-composition-variables='(\[.*?\])'", text, re.S)
    decl = json.loads(m.group(1))
    known = {v['id']: v for v in decl}
    for k, val in sets.items():
        if k not in known:
            sys.exit(f'{rid} 没有变量 {k}。可用：{", ".join(known)}')
        if known[k].get('type') == 'number':
            try:
                val = float(val); val = int(val) if val == int(val) else val
            except ValueError:
                sys.exit(f'变量 {k} 要填数字，收到：{val}')
        known[k]['default'] = val
    body = '[\n  ' + ',\n  '.join(json.dumps(v, ensure_ascii=False) for v in decl).replace("'", '\\u0027') + '\n]'
    text = text[:m.start(1)] + body + text[m.end(1):]
    vals = {k: v.get('default') for k, v in known.items()}
    # 媒体元素的兜底 src 改成实际文件：渲染器和剪辑台预览都直接认得
    def fix_src(mm):
        var = mm.group(2)
        val = vals.get(var)
        return f'src="{val}" data-var-src="{var}"' if val else mm.group(0)
    text = re.sub(r'src="([^"]*)" data-var-src="([^"]+)"', fix_src, text)
    # 视频从素材的第几秒开始播（抠像要和主轨口播对上）：data-media-start 跟着变量走
    text = re.sub(r'data-media-start="[^"]*" data-var-media-start="([^"]+)"', lambda mm: f'data-media-start="{vals.get(mm.group(1)) or 0}" data-var-media-start="{mm.group(1)}"', text)
    if rid == 'ui-push':
        try:
            fx, fy, fw, fh = [float(x) for x in str(vals.get('focus')).split(',')]
            s1 = min(1920 * 0.9 / fw, 1080 * 0.88 / fh)
            if float(vals.get('pushAt') or 0) > 0 and 14 * s1 < 26:
                notes.append(f'提醒：focus 宽 {fw:.0f}、高 {fh:.0f}，推近只放大 {s1:.1f} 倍，界面里 14px 的字推近后约 {14 * s1:.0f}px，看不清。'
                             f'把 focus 缩到要看的那几行（宽 ≤ {1920 * 0.9 * 14 / 26:.0f}、高 ≤ {1080 * 0.88 * 14 / 26:.0f}），或截图时把界面字号放大')
        except (TypeError, ValueError):
            notes.append('提醒：focus 要写成 x,y,宽,高 四个数')
    # 绑定了变量、但变量没填的视频去掉（只去 <video> 本身，外面的容器留着，脚本会自己隐藏）
    text = re.sub(r'<video id="[^"]+"[^>]*data-var-src="([^"]+)"[^>]*></video>', lambda mm: '' if not vals.get(mm.group(1)) else mm.group(0), text)
    if rid == 'type-beat' and not vals.get('plate'):
        notes.append('没填 plate：已去掉镂空用的视频层（knock 版式会自动改成 invert）')
    # 画幅跟工程走（竖屏工程装进来就是竖屏版式）
    text = re.sub(r'(<div id="root" data-composition-id="[^"]+") data-width="\d+" data-height="\d+"', rf'\1 data-width="{size[0]}" data-height="{size[1]}"', text, count=1)
    if name != rid:
        text = text.replace(f'data-composition-id="{rid}"', f'data-composition-id="{name}"')
        text = text.replace(f'__timelines["{rid}"]', f'__timelines["{name}"]').replace(f"M.done('{rid}')", f"M.done('{name}')")
        for tok in sorted(set(re.findall(r'id="((?:tb|up|rw|ec|cl|el|bn|pp|cp|cc|nt|sp|mp|hz|sk|bh|ph|co|st|sw|ac|pt|rc)-[\w-]+)"', text)), key=len, reverse=True):
            text = text.replace(f'id="{tok}"', f'id="{name}-{tok}"').replace(f"'#{tok}'", f"'#{name}-{tok}'")
    return text, notes, vals


def ensure_basics(prj, done, text=''):
    """字体、GSAP、动作库 kv-motion.js 放进工程，index.html 里接上。text = 刚生成的镜头，用到的按需字体也放进去。"""
    fdir = prj / 'assets' / 'fonts'
    fonts = dict(FONTS)
    fonts.update({k: v for k, v in EXTRA_FONTS.items() if k in text})
    for fname, src in fonts.items():
        dst = fdir / fname
        if not dst.exists():
            if not src.exists():
                done.append(f'缺字体源文件 {src.relative_to(ROOT)}，请自己放一个粗体中文字体到 assets/fonts/{fname}')
                continue
            fdir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst); done.append(f'放好字体 assets/fonts/{fname}')
    g = prj / 'assets' / 'gsap.min.js'
    if not g.exists() and GSAP.exists():
        g.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(GSAP, g); done.append('放好 assets/gsap.min.js')
    # 动作库：每次都换成最新版（它只管怎么动，不存用户内容）
    km = prj / 'assets' / 'kv-motion.js'
    if KVM.exists() and (not km.exists() or km.read_bytes() != KVM.read_bytes()):
        km.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(KVM, km); done.append('放好动作库 assets/kv-motion.js')
    idx = prj / 'index.html'
    if idx.exists():
        h = idx.read_text(encoding='utf-8', errors='replace')
        if 'gsap' not in h:
            done.append('index.html 的 <head> 里还没有 <script src="assets/gsap.min.js"></script>，要加上')
        elif 'kv-motion.js' not in h:
            h2 = re.sub(r'(<script[^>]*src="assets/gsap\.min\.js"[^>]*></script>)', r'\1<script src="assets/kv-motion.js"></script>', h, count=1)
            if h2 != h:
                idx.write_text(h2, encoding='utf-8'); done.append('index.html 里加上了 <script src="assets/kv-motion.js">（紧跟 gsap 后面）')
            else:
                done.append('index.html 的 <head> 里要在 gsap 后面加 <script src="assets/kv-motion.js"></script>')


def project_dir(arg):
    """工程目录；给的是集目录（下面有 project/）就用它的 project/。"""
    prj = Path(arg).expanduser().resolve()
    if (prj / 'project').is_dir() and ((prj / 'README.md').exists() or (prj / 'project' / 'index.html').exists()):
        prj = prj / 'project'
    return prj


def cmd_setup(a):
    prj = project_dir(a.project)
    if not prj.is_dir():
        sys.exit(f'工程目录不存在：{prj}')
    done = []
    ensure_basics(prj, done)
    for d in done or ['都已经装好了']:
        print('  ' + d)
    print('场景里这样用：const M = KV.motion(tl, { bpm: <配乐 BPM>, root: \'#root\' }); 说明见 templates/配方/_lib/README.md')


def apply_fonts(text, prj, choice, done):
    """把配方里某个角色的字体换成字体库里的一款：这一镜里的字体名改成“角色__字体id”，
    原来的默认字留作兜底（新字体缺的字用它补），字体文件放进工程 assets/fonts/<id>/。"""
    sys.path.insert(0, str(ROOT / 'tools'))
    import fonts as F
    for fam, fid in choice.items():
        m = re.search(r"@font-face\s*\{[^}]*font-family:\s*'" + fam + r"'[^}]*\}", text)
        if not m:
            continue                      # 这个配方不用这个角色
        new = f"{fam}__{re.sub(r'[^A-Za-z0-9_]', '_', fid)}"
        orig = m.group(0)
        text = re.sub(r'\b' + fam + r'\b(?!__)', new, text)
        fallback = orig.replace(f"'{fam}'", f"'{new}'")
        text = text.replace(fallback, orig, 1)                 # 原来的声明留着（动作库的小标签还用它）
        rel = F.copy_to_project(fid, prj)
        rules = [fallback] + F.faces(fid, new, rel)            # 先兜底、后新字体：新字体优先，缺的字用兜底补
        text = text.replace('<style>', '<style>\n  ' + '\n  '.join(rules), 1)
        entry = F.load_catalog().get(fid, {})
        name = entry.get('name', fid)
        if entry.get('script') and 'M.done(' in text:
            # 连笔手写体：不能全大写、不能拉字距。配方里给小英文设的大写和字距，用这款字时撤掉
            fix = ("  root.querySelectorAll('*').forEach((el) => { if (getComputedStyle(el).fontFamily.includes('" + new + "')) {"
                   " el.style.letterSpacing = '0'; el.style.textTransform = 'none';"
                   " if (!el.dataset.kvScript) { el.dataset.kvScript = '1'; el.style.fontSize = (parseFloat(getComputedStyle(el).fontSize) * 1.35) + 'px'; }"
                   " el.childNodes.forEach((n) => { const t = n.textContent; if (n.nodeType === 3 && /[A-Za-z]{2}/.test(t) && (t === t.toUpperCase() || t === t.toLowerCase()))"
                   " n.textContent = t.toLowerCase().replace(/(^|\\s)\\w/g, (c) => c.toUpperCase()); }); } });\n")
            i = text.rindex('M.done(')
            text = text[:i] + fix.lstrip() + '  ' + text[i:]
        done.append(f'字体：{F.ROLES[fam][0]} → {name}（assets/fonts/{fid}/）')
    return text


def font_choice(prj, pairs):
    """这一镜用哪些字体：工程默认（project/fonts.json）+ --font 覆盖。"""
    sys.path.insert(0, str(ROOT / 'tools'))
    import fonts as F
    choice = dict(F.project_fonts(prj))
    cat = F.load_catalog()
    for p in pairs or []:
        if '=' not in p:
            sys.exit(f'--font 要写成 角色=字体id，例如 标题=ysbth：{p}')
        k, v = p.split('=', 1)
        fam = F.role_family(k.strip()); v = v.strip()
        if v in ('', '默认', 'default'):
            choice.pop(fam, None); continue
        if v not in cat:
            sys.exit(f'字体清单里没有 {v}（python3 tools/fonts.py list）')
        choice[fam] = v
    return choice


def cmd_add(a):
    if a.id not in recipes():
        sys.exit(f'没有这个配方：{a.id}。可用：{", ".join(recipes())}')
    prj = project_dir(a.project)
    if not prj.is_dir():
        sys.exit(f'工程目录不存在：{prj}')
    name = a.as_name or a.id
    if not re.fullmatch(r'[a-z][a-z0-9-]{0,40}', name):
        sys.exit('--as 只能用小写英文、数字和短横线，例如 hook、ui-chat、wall')
    sets = {}
    for kv in a.set or []:
        if '=' not in kv:
            sys.exit(f'--set 要写成 键=值，收到：{kv}')
        k, v = kv.split('=', 1); sets[k.strip()] = v
    done = []
    comp = prj / 'compositions' / f'{name}.html'
    if comp.exists() and not a.force:
        sys.exit(f'已有 {comp.relative_to(prj)}，没覆盖。换一个 --as 名字，或加 --force 覆盖')
    size = frame_size(prj)
    text, notes, vals = bake(a.id, name, sets, size)
    text = apply_fonts(text, prj, font_choice(prj, a.font), done)
    comp.parent.mkdir(parents=True, exist_ok=True)
    comp.write_text(text, encoding='utf-8')
    done.append(f'生成 {comp.relative_to(prj)}（变量已写死在文件里；要改就改 --set 再加 --force 重新生成）')
    done += notes
    missing = [f'{k}: {f}' for k, v in vals.items() if isinstance(v, str)
               for f in v.split('|') if f.strip().startswith('assets/') and not (prj / f.strip()).exists()]
    if missing:
        done.append('这些文件工程里还没有，先放进去：' + '，'.join(missing))
    ensure_basics(prj, done, text)
    for d in done:
        print('  ' + d)
    print('把这一行贴进 index.html 的根元素里（改开始秒、时长、轨道号）：')
    print('  ' + host_line(name, a.start, a.duration, size))
    print(f'变量说明：python3 tools/recipe.py show {a.id}')


def cmd_scene(a):
    prj = project_dir(a.project)
    if not (prj / 'index.html').exists():
        sys.exit(f'这不是工程目录（没有 index.html）：{prj}')
    name = a.as_name
    if not re.fullmatch(r'[a-z][a-z0-9-]{0,40}', name or ''):
        sys.exit('--as 只能用小写英文、数字和短横线，例如 hook、factory、price')
    comp = prj / 'compositions' / f'{name}.html'
    if comp.exists() and not a.force:
        sys.exit(f'已有 {comp.relative_to(prj)}，没覆盖。换一个 --as 名字，或加 --force 覆盖')
    W, H = frame_size(prj)
    dur = float(a.duration or 4)
    portrait = H > W
    U = W if portrait else H * 1.1
    ts, ss, ks = round(U * 0.15), round(U * 0.062), round(U * 0.046)
    x = round(W * 0.075)
    ty = round(H * (0.64 if portrait else 0.52))
    vals = {'__ID__': name, '__W__': str(W), '__H__': str(H), '__BPM__': str(a.bpm or 120), '__DUR__': f'{dur:g}',
            '__X__': str(x), '__KY__': str(ty - round(ks * 1.9)), '__TY__': str(ty), '__TS__': str(ts),
            '__SY__': str(ty + round(ts * 1.2)), '__SS__': str(ss), '__KS__': str(ks)}
    media = a.media or ''
    if media and Path(media).is_absolute():  # 工程里的文件写成相对路径；工程外的要先放进来
        try:
            media = Path(media).resolve().relative_to(prj.resolve()).as_posix()
        except ValueError:
            sys.exit(f'--media 不在工程里：{media}。先用 python3 tools/kv.py project import <集目录> <文件> 放进来，再写它打印的 assets/… 路径')
    notes = []
    if media.lower().endswith(('.mp4', '.mov', '.webm', '.m4v')):
        tag = f'<video id="{name}-v" class="clip" src="{media}" muted playsinline data-start="0" data-duration="{dur:g}" data-track-index="1" data-media-start="0"></video>'
    elif media:
        tag = f'<img id="{name}-img" src="{media}" alt="">'
    else:
        tag = '<!-- 还没放素材：换成 <video id="' + name + '-v" class="clip" src="assets/video/xx.mp4" muted playsinline data-start="0" data-duration="' + f'{dur:g}' + '" data-track-index="1"></video> 或 <img src="assets/images/xx.jpg"> -->'
        notes.append('没给 --media：背景是空的，先放素材')
    if media and not (prj / media).exists():
        notes.append(f'素材 {media} 工程里还没有，先放进去')
    text = (RDIR / '_lib' / '起手镜头.html').read_text(encoding='utf-8')
    text = text.replace('__MEDIA__', tag)
    for k, v in vals.items():
        text = text.replace(k, v)
    comp.parent.mkdir(parents=True, exist_ok=True)
    comp.write_text(text, encoding='utf-8')
    done = [f'生成 {comp.relative_to(prj)}（{W}×{H}，{dur:g} 秒，{a.bpm or 120} BPM）：改里面的字、位置、动作，三条别丢——画面一直在动、按拍进来、最后 M.done']
    done += notes
    ensure_basics(prj, done, text)
    for d in done:
        print('  ' + d)
    print('把这一行贴进 index.html 的根元素里（改开始秒、轨道号）：')
    print('  ' + host_line(name, a.start, f'{dur:g}', (W, H)))
    print('改完跑：python3 tools/check_draft.py <集目录>（或工程目录）')


def cmd_ui_check(a):
    try:
        from PIL import Image, ImageFilter
    except ImportError:
        sys.exit('要 Pillow：用 tools/.venv/bin/python 运行，或 pip install Pillow')
    im = Image.open(a.image).convert('L')
    W0, H0 = im.size
    css_w = a.css_width or (W0 / 2 if W0 >= 2600 else W0)
    k = W0 / css_w                                      # 截图像素 / 界面 CSS 像素
    GW, GH = 48, 27
    sm = im.resize((GW * 8, GH * 8)).filter(ImageFilter.FIND_EDGES)
    px = sm.load()
    dense = [[0] * GW for _ in range(GH)]
    for gy in range(GH):
        for gx in range(GW):
            c = sum(1 for y in range(gy * 8, gy * 8 + 8) for x in range(gx * 8, gx * 8 + 8) if px[x, y] > 40)
            dense[gy][gx] = c / 64
    has = [[d > 0.06 for d in row] for row in dense]
    blank = 1 - sum(map(sum, has)) / (GW * GH)
    # 在“推近后字看得清”的尺寸里（宽 600–930、16:9），找内容最满的几块，当 focus 候选
    cw, ch = css_w / GW, (H0 / k) / GH
    integ = [[0] * (GW + 1) for _ in range(GH + 1)]
    for y in range(GH):
        for x in range(GW):
            integ[y + 1][x + 1] = has[y][x] + integ[y][x + 1] + integ[y + 1][x] - integ[y][x]
    cands = []
    for wcss in (930, 760, 600):
        gw = max(1, round(wcss / cw)); gh = max(1, round(wcss * 9 / 16 / ch))
        if gw > GW or gh > GH:
            continue
        for y in range(GH - gh + 1):
            for x in range(GW - gw + 1):
                n = integ[y + gh][x + gw] - integ[y][x + gw] - integ[y + gh][x] + integ[y][x]
                cands.append((n / (gw * gh), x * cw, y * ch, gw * cw, gh * ch))
    cands.sort(reverse=True)
    picked = []
    for c in cands:
        if all(abs(c[1] - p[1]) > p[3] * 0.5 or abs(c[2] - p[2]) > p[4] * 0.5 for p in picked):
            picked.append(c)
        if len(picked) == 3:
            break
    print(f'截图 {W0}×{H0}，按界面宽 {css_w:.0f} 算（{k:.0f} 倍图）')
    print(f'整张空白约占 {blank * 100:.0f}%')
    print('适合推近的区域（内容最满的几块，推近后 14px 的字约 27–44px）：')
    for fr, fx, fy, fw, fh in picked:
        s1 = min(1920 * 0.9 / fw, 1080 * 0.88 / fh)
        print(f'  focus={fx:.0f},{fy:.0f},{fw:.0f},{fh:.0f}   内容占 {fr * 100:.0f}%，放大 {s1:.1f} 倍')
    best = picked[0][0] if picked else 0
    verdict = []
    if blank > 0.6:
        verdict.append('空白太多：这张截图不好看。重截一个内容满的状态（对话里有几轮来回、时间线上排满片段），或照真界面重画——以美观为准，功能和文字不能编')
    if best < 0.45:
        verdict.append('就算推近，最满的一块也有一半是空的：推近后画面还是空。重截一个内容满的状态，或照真界面重画（以美观为准，功能文字不能编）')
    if k < 1.5:
        verdict.append('不是 2 倍图，推近后会糊：用 2 倍分辨率重截')
    print('结论：' + ('；'.join(verdict) if verdict else '可以用：先摆全界面，再推近到第一个 focus（--set focus=… --set pushAt=…），界面占满画面、字看得清'))


def main():
    ap = argparse.ArgumentParser(description='镜头配方：查、看、装', usage=__doc__)
    sp = ap.add_subparsers(dest='cmd', required=True)
    sp.add_parser('list').set_defaults(f=cmd_list)
    s = sp.add_parser('show'); s.add_argument('id'); s.set_defaults(f=cmd_show)
    s = sp.add_parser('add'); s.add_argument('id'); s.add_argument('project')
    s.add_argument('--as', dest='as_name', help='这一镜的名字（小写英文），同一个配方用两次就起两个名字')
    s.add_argument('--set', action='append', help='变量，写成 键=值，可写多个')
    s.add_argument('--font', action='append', help='这一镜换字体，写成 角色=字体id（角色：标题、正文、宋体、可爱、英文、细体），可写多个；不写用工程默认（fonts.py use）')
    s.add_argument('--start'); s.add_argument('--duration'); s.add_argument('--force', action='store_true')
    s.set_defaults(f=cmd_add)
    s = sp.add_parser('setup'); s.add_argument('project'); s.set_defaults(f=cmd_setup)
    s = sp.add_parser('scene'); s.add_argument('project'); s.add_argument('--as', dest='as_name', required=True)
    s.add_argument('--media'); s.add_argument('--duration'); s.add_argument('--bpm'); s.add_argument('--start'); s.add_argument('--force', action='store_true')
    s.set_defaults(f=cmd_scene)
    s = sp.add_parser('ui-check'); s.add_argument('image'); s.add_argument('--css-width', type=float, help='截图对应的界面宽度（CSS 像素），默认按 2 倍图猜')
    s.set_defaults(f=cmd_ui_check)
    a = ap.parse_args(); a.f(a)


if __name__ == '__main__':
    main()
