# -*- coding: utf-8 -*-
"""管理员认证：PBKDF2 口令哈希 + 内存会话表。

启用条件：项目根存在 `admin.json`（由 `python -m src.auth setuser <邮箱> <口令>` 生成）。
文件不存在时视为本地开发模式，不拦任何请求。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN_FILE = os.path.join(HERE, "admin.json")
COOKIE_NAME = "m3_sid"
SESSION_TTL = 7 * 24 * 3600
ITER = 240000

_LOCK = threading.Lock()
_SESS = {}   # sid -> {"email": str, "exp": float}


def _read_admin():
    try:
        with open(ADMIN_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def enabled():
    """admin.json 存在即启用认证。"""
    return os.path.isfile(ADMIN_FILE)


def admin_email():
    """已配置的管理员邮箱（未配置返回空串）。"""
    a = _read_admin()
    return ((a or {}).get("email") or "").strip()


def hash_pw(pw, salt_hex, it=ITER):
    return hashlib.pbkdf2_hmac(
        "sha256", pw.encode("utf-8"), bytes.fromhex(salt_hex), int(it)
    ).hex()


def set_admin(email, pw, it=ITER):
    salt = secrets.token_hex(16)
    doc = {
        "email": email.strip(),
        "salt": salt,
        "iter": int(it),
        "hash": hash_pw(pw, salt, it),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    tmp = ADMIN_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ADMIN_FILE)
    try:
        os.chmod(ADMIN_FILE, 0o600)
    except Exception:
        pass
    return doc


def verify(email, pw):
    """口令校验，恒定时间比较。"""
    a = _read_admin()
    if not a:
        return False
    if (email or "").strip().lower() != (a.get("email") or "").strip().lower():
        return False
    try:
        got = hash_pw(pw or "", a.get("salt") or "", a.get("iter") or ITER)
    except Exception:
        return False
    return hmac.compare_digest(got, a.get("hash") or "")


def new_session(email):
    sid = secrets.token_urlsafe(32)
    with _LOCK:
        now = time.time()
        for k in [k for k, v in _SESS.items() if v["exp"] < now]:
            _SESS.pop(k, None)
        _SESS[sid] = {"email": email, "exp": now + SESSION_TTL}
    return sid


def check(sid):
    if not sid:
        return False
    with _LOCK:
        v = _SESS.get(sid)
        if not v:
            return False
        if v["exp"] < time.time():
            _SESS.pop(sid, None)
            return False
        v["exp"] = time.time() + SESSION_TTL   # 滑动续期
        return True


def drop(sid):
    with _LOCK:
        _SESS.pop(sid or "", None)


def sessions_count():
    with _LOCK:
        return len(_SESS)


def main(argv=None):
    import sys

    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) >= 3 and argv[0] == "setuser":
        d = set_admin(argv[1], argv[2])
        print("管理员已写入 %s（账号 %s）" % (ADMIN_FILE, d["email"]))
        return 0
    if argv and argv[0] == "enable":
        a = _read_admin()
        print("认证状态: %s" % ("启用" if enabled() else "未启用（缺 admin.json）"))
        if a:
            print("  账号: %s  创建: %s" % (a.get("email"), a.get("created")))
        return 0
    print("用法:\n  python -m src.auth setuser <邮箱> <口令>\n  python -m src.auth enable")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())