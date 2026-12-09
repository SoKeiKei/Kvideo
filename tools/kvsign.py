#!/usr/bin/env python3
"""Kvideo 的签名和验签（Ed25519，RFC 8032）。只用标准库：环境没装好、没有 cryptography 也能验。

用在两处：
- 更新包、定制包：作者用“发布私钥”签名，update.py 装之前用 tools/kvideo_keys.json 里的发布公钥验；
- 服务凭证：作者（以后是服务器）用“服务私钥”签发，kv.py service 用服务公钥验。

私钥永远不进仓库、不进安装包；这里只有算法和公钥。
纯 Python 实现，验一次签名几十毫秒，够用；不用于高频场景。
"""
import base64, hashlib, json
from pathlib import Path

KEYS_FILE = Path(__file__).resolve().parent / 'kvideo_keys.json'  # {"release": ["<公钥 hex>", ...], "service": [...]}

# ---------- Ed25519（RFC 8032 第 5.1 节） ----------
_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)


def _inv(x):
    return pow(x, _P - 2, _P)


def _recover_x(y, sign):
    if y >= _P:
        return None
    x2 = (y * y - 1) * _inv(_D * y * y + 1) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


_GY = 4 * _inv(5) % _P
_GX = _recover_x(_GY, 0)
_G = (_GX, _GY, 1, _GX * _GY % _P)
_ZERO = (0, 1, 1, 0)


def _add(a, b):
    A = (a[1] - a[0]) * (b[1] - b[0]) % _P
    B = (a[1] + a[0]) * (b[1] + b[0]) % _P
    C = 2 * a[3] * b[3] * _D % _P
    D = 2 * a[2] * b[2] % _P
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % _P, G * H % _P, F * G % _P, E * H % _P)


def _mul(s, pt):
    q = _ZERO
    while s > 0:
        if s & 1:
            q = _add(q, pt)
        pt = _add(pt, pt)
        s >>= 1
    return q


def _same(a, b):
    return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0


def _encode(pt):
    zi = _inv(pt[2])
    x, y = pt[0] * zi % _P, pt[1] * zi % _P
    return (y | ((x & 1) << 255)).to_bytes(32, 'little')


def _decode(b):
    if len(b) != 32:
        return None
    y = int.from_bytes(b, 'little')
    sign, y = y >> 255, y & ((1 << 255) - 1)
    x = _recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % _P)


def _h(*parts):
    return int.from_bytes(hashlib.sha512(b''.join(parts)).digest(), 'little')


def _expand(seed):
    if len(seed) != 32:
        raise ValueError('私钥应为 32 字节')
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], 'little')
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_key(seed: bytes) -> bytes:
    return _encode(_mul(_expand(seed)[0], _G))


def sign(seed: bytes, msg: bytes) -> bytes:
    a, prefix = _expand(seed)
    pub = _encode(_mul(a, _G))
    r = _h(prefix, msg) % _L
    R = _encode(_mul(r, _G))
    s = (r + _h(R, pub, msg) % _L * a) % _L
    return R + s.to_bytes(32, 'little')


def verify(pub: bytes, msg: bytes, sig: bytes) -> bool:
    if len(pub) != 32 or len(sig) != 64:
        return False
    A, R = _decode(pub), _decode(sig[:32])
    if A is None or R is None:
        return False
    s = int.from_bytes(sig[32:], 'little')
    if s >= _L:
        return False
    k = _h(sig[:32], pub, msg) % _L
    return _same(_mul(s, _G), _add(R, _mul(k, A)))


# ---------- 公钥和通用小工具 ----------
def canonical(obj) -> bytes:
    """签名用的 JSON 写法：键排序、无空格、UTF-8。签发和验证两边必须一致。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode('ascii').rstrip('=')


def b64d(s: str) -> bytes:
    s = s.strip()
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))


def public_keys(kind: str) -> list:
    """kind = 'release'（更新包、定制包）或 'service'（服务凭证）。没有公钥文件时返回空列表。"""
    try:
        data = json.loads(KEYS_FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    out = []
    for h in data.get(kind, []) or []:
        try:
            b = bytes.fromhex(h)
        except (TypeError, ValueError):
            continue
        if len(b) == 32:
            out.append(b)
    return out


def verify_any(kind: str, msg: bytes, sig: bytes) -> bool:
    """用这一类的任一把公钥验得过就算对（换钥匙时新旧公钥会同时在列表里）。"""
    return any(verify(k, msg, sig) for k in public_keys(kind))
