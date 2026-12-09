#!/usr/bin/env python3
"""给作者发反馈（问题、建议、需求），看作者回复。只用标准库。由 kv.py feedback 调用，流程见 docs/反馈.md。

  python3 tools/kv.py feedback send --file <文字文件> [--kind 问题|建议|需求|其他] [--title 标题] [--contact 联系方式] [--dry-run]
      发一条反馈。--dry-run 只显示会发出去的全部内容，不发（先给用户看、用户同意了再去掉 --dry-run）。
  python3 tools/kv.py feedback list
      列出这台电脑发过的反馈，联网看作者有没有回复、处理到哪了。

会发出去的只有：反馈文字、标题、类型、用户愿意留的联系方式、Kvideo 版本、电脑系统（Mac/Windows）；
激活过服务码的还带服务凭证（作者就知道是哪位客户）。不发文件、本机路径、作品内容。
本机记录在 local/反馈/记录.json（存查询口令，用来看回复）。
"""
import json, sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import service  # noqa: E402

KINDS = ('问题', '建议', '需求', '其他')
MAX_LEN = 5000


def record_path():
    return service.ROOT / 'local' / '反馈' / '记录.json'


def records():
    try:
        data = json.loads(record_path().read_text(encoding='utf-8'))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def os_name():
    return {'darwin': 'Mac', 'win32': 'Windows'}.get(sys.platform, 'Linux')


def payload(text, kind='其他', title=None, contact=None):
    """组出要发的内容（不含凭证）。返回 (内容, 问题)。"""
    text = (text or '').strip()
    if len(text) < 5:
        return None, '反馈内容太短了。'
    if len(text) > MAX_LEN:
        return None, f'反馈内容太长了（{len(text)} 字，最多 {MAX_LEN}），拆成几条发。'
    if kind not in KINDS:
        return None, f"类型只能是：{'、'.join(KINDS)}"
    return {'kind': kind, 'title': (title or '').strip()[:80] or None, 'body': text,
            'contact': (contact or '').strip()[:100] or None, 'kvideo': service.kvideo_version(), 'os': os_name()}, None


def preview(p, with_cred):
    L = ['会发给作者的全部内容：',
         f"  类型：{p['kind']}" + (f"　标题：{p['title']}" if p['title'] else ''),
         f"  联系方式：{p['contact'] or '（不留）'}",
         f"  附带：Kvideo {p['kvideo'] or '?'}、{p['os']}" + ('、本机服务凭证（作者能看到你是哪位客户）' if with_cred else '（没激活服务码，匿名发）'),
         '  正文：']
    L += ['    ' + line for line in p['body'].splitlines()]
    return '\n'.join(L)


def send(text, kind='其他', title=None, contact=None, dry_run=False):
    """返回 (成功?, 说明)。"""
    p, err = payload(text, kind, title, contact)
    if err:
        return False, err
    tok = service.saved_token()
    if dry_run:
        return True, preview(p, bool(tok)) + '\n\n（只是预览，还没发。用户同意后去掉 --dry-run 再运行。）'
    try:
        r = service.call('/v1/feedback', {**p, 'credential': tok} if tok else p)
    except service.ServerError as e:
        return False, f'反馈没发出去：{e}'
    recs = records()
    recs.append({'id': r['id'], 'token': r['token'], 'time': datetime.now().isoformat(timespec='seconds'),
                 'kind': p['kind'], 'title': p['title'] or p['body'][:30]})
    record_path().parent.mkdir(parents=True, exist_ok=True)
    record_path().write_text(json.dumps(recs, ensure_ascii=False, indent=2), encoding='utf-8')
    return True, (f"已发给作者（反馈 #{r['id']}{'，作者能看到你是哪位客户' if r.get('customer') else '，匿名'}）。"
                  '作者回复后，说“看看反馈有没有回复”就能看到（python3 tools/kv.py feedback list）。')


def status():
    """返回 (成功?, 说明)。"""
    recs = records()
    if not recs:
        return True, '这台电脑还没发过反馈。'
    try:
        r = service.call('/v1/feedback/status', {'items': [{'id': x['id'], 'token': x['token']} for x in recs]})
    except service.ServerError as e:
        return False, f'查不到回复：{e}\n本机记录：' + '；'.join(f"#{x['id']} {x['title']}" for x in recs)
    got = {x['id']: x for x in r.get('items', [])}
    L = []
    for x in reversed(recs):
        s = got.get(x['id'])
        head = f"#{x['id']}　{x['time'][:10]}　{x['kind']}：{x['title']}"
        if not s:
            L.append(head + '　（服务器上查不到）')
            continue
        L.append(f"{head}　【{s['status']}】")
        if s.get('reply'):
            L.append(f"  作者回复（{(s.get('replied_at') or '')[:10]}）：" + s['reply'].replace('\n', '\n  '))
    return True, '\n'.join(L)
