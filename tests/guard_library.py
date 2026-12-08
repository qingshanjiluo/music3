# -*- coding: utf-8 -*-
"""曲库守卫：测试前后各跑一次，任何对用户曲库的增删都会被打出来。

起因：一次"垃圾关键词快速失败"测试忘了传 dest，任务落到了默认的
`投稿/<来源>/`，把一首真歌写进了用户曲库（5188 -> 5189），而测试脚本全绿。
凡是会产生落盘/删除的测试，都必须先 snap 再 check。

用法：
  python -X utf8 tests/guard_library.py snap          # 记基线
  python -X utf8 tests/guard_library.py check         # 比对，有差异 exit 1
  python -X utf8 tests/guard_library.py check --show 20
  python -X utf8 tests/guard_library.py snap --root D:/音乐 --state D:/Temp/_lib.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

DEFAULT_ROOT = r"D:\音乐"
DEFAULT_STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_cache", "_lib_snapshot.json")
AUDIO_EXT = (".mp3", ".flac", ".m4a", ".wav", ".ape", ".ogg")


def scan(root):
    """返回 {相对路径: 字节数}，只统计音频文件。"""
    out = {}
    for dp, _, fs in os.walk(root):
        for f in fs:
            if f.lower().endswith(AUDIO_EXT):
                p = os.path.join(dp, f)
                try:
                    out[os.path.relpath(p, root).replace("\\", "/")] = os.path.getsize(p)
                except OSError:
                    out[os.path.relpath(p, root).replace("\\", "/")] = -1
    return out


def do_snap(root, state):
    files = scan(root)
    data = {"root": os.path.abspath(root), "at": int(time.time()),
            "count": len(files), "files": files}
    os.makedirs(os.path.dirname(os.path.abspath(state)), exist_ok=True)
    with open(state, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False)
    total = sum(v for v in files.values() if v > 0)
    print("基线已记录：%d 首，%.2f GB → %s" % (len(files), total / 1073741824, state))
    return 0


def do_check(root, state, show):
    if not os.path.exists(state):
        print("没有基线文件，先跑 snap：%s" % state)
        return 2
    with open(state, encoding="utf-8") as f:
        base = json.load(f)
    now = scan(root)
    b, n = base.get("files") or {}, now
    added = sorted(set(n) - set(b))
    removed = sorted(set(b) - set(n))
    changed = sorted(k for k in (set(n) & set(b)) if n[k] != b[k])

    print("基线 %d 首 → 现在 %d 首" % (len(b), len(n)))
    if not (added or removed or changed):
        print("ALL GREEN | 曲库零增删改")
        return 0
    if added:
        print("新增 %d 个：" % len(added))
        for k in added[:show]:
            print("   + %s (%.1f KB)" % (k, (n.get(k, 0) / 1024)))
    if removed:
        print("删除 %d 个：" % len(removed))
        for k in removed[:show]:
            print("   - %s" % k)
    if changed:
        print("大小变化 %d 个：" % len(changed))
        for k in changed[:show]:
            print("   ~ %s  %s → %s" % (k, b.get(k), n.get(k)))
    print("FAIL | 测试动到了用户曲库（上面的路径必须由你亲手确认，别自动清理）")
    return 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["snap", "check"])
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--state", default=DEFAULT_STATE)
    ap.add_argument("--show", type=int, default=10)
    a = ap.parse_args()
    if not os.path.isdir(a.root):
        print("曲库路径不存在：%s" % a.root)
        return 2
    return do_snap(a.root, a.state) if a.action == "snap" else do_check(a.root, a.state, a.show)


if __name__ == "__main__":
    sys.exit(main())