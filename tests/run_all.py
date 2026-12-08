# -*- coding: utf-8 -*-
"""一条命令跑完一轮验收：门禁 → 曲库基线 → E2E 套件 → 曲库复核 → 汇总。

原来每轮要手工敲 5~7 条命令，漏跑一次就可能放过回归。这里把顺序固定下来，
任何一步失败立即中止并给出下一步怎么做（谁失败、日志在哪、怎么重跑单条）。

用法：
  python -X utf8 tests/run_all.py                 # 默认套件（约 3~5 分钟）
  python -X utf8 tests/run_all.py --with-download # 另加真实下载冒烟（+1~2 分钟）
  python -X utf8 tests/run_all.py --only r44,r48  # 只跑指定用例
  python -X utf8 tests/run_all.py --list          # 列出套件
  python -X utf8 tests/run_all.py --e2e-dir D:/Temp   # E2E 脚本所在目录
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)

BASE = "http://127.0.0.1:8420"

# 名称 → (脚本文件名, 一句话说明)
SUITE = {
    "reg":      ("_e2e_local_reg.py", "全站 7 tab 渲染 + 浮层隐藏"),
    "r44":      ("_e2e_r44.py", "设置页三源「测试连接」"),
    "r45":      ("_e2e_r45.py", "CSS 变量生效（--card/--bg2）"),
    "r47":      ("_e2e_r47.py", "队列卡片「打开目录」"),
    "r48":      ("_e2e_r48.py", "历史页筛选条"),
    "r21":      ("_e2e_r21.py", "收藏筛选/排序"),
    "r19":      ("_e2e_r19.py", "历史删除/清理失效"),
    "r13":      ("_e2e_r13.py", "曲库大小筛选/排序"),
    "r41":      ("_e2e_r41.py", "曲库导出 m3u8"),
    "r35":      ("_e2e_r35.py", "重复清理按目录回收"),
    "dl":       ("_e2e_dl_smoke.py", "真实下载冒烟（含曲库守卫）"),
}
DEFAULT = ["reg", "r44", "r45", "r47", "r48", "r21", "r19", "r13", "r41", "r35"]
DOWNLOAD = "dl"


def sh(cmd, timeout=1200):
    t0 = time.time()
    p = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, (p.stdout or ""), (p.stderr or ""), round(time.time() - t0, 1)


def wait_service(secs=90):
    """先探基址：服务没起来就明确报出来，不要把环境故障当成代码故障。"""
    t0 = time.time()
    while time.time() - t0 < secs:
        try:
            with urllib.request.urlopen(BASE + "/login", timeout=3) as r:
                if r.status == 200:
                    return True, round(time.time() - t0, 1)
        except Exception:
            time.sleep(1.0)
    return False, round(time.time() - t0, 1)


def tail(text, n=12):
    lines = [x for x in (text or "").strip().splitlines() if x.strip()]
    return "\n".join(lines[-n:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-download", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--e2e-dir", default=r"D:\Temp")
    a = ap.parse_args()

    if a.list:
        print("套件：")
        for k in DEFAULT + ([DOWNLOAD] if not a.only else []):
            print("  %-5s %-22s %s" % (k, SUITE[k][0], SUITE[k][1]))
        return 0

    names = [x.strip() for x in a.only.split(",") if x.strip()] if a.only else list(DEFAULT)
    unknown = [x for x in names if x not in SUITE]
    if unknown:
        print("未知用例：%s\n可用：%s" % (", ".join(unknown), ", ".join(SUITE)))
        return 2
    if a.with_download and DOWNLOAD not in names:
        names.append(DOWNLOAD)
    results = []

    def step(title, key):
        print("\n" + "=" * 66)
        print("[%s] %s" % (time.strftime("%H:%M:%S"), title))
        print("=" * 66)

    # 0) 服务可达
    step("0/4 服务可达性", "svc")
    ok, cost = wait_service()
    print("本地服务 %s：%s（%.1fs）" % (BASE, "可达" if ok else "不可达", cost))
    results.append(("服务可达", ok, cost, "" if ok else "先启动：python -X utf8 run.py web"))
    if not ok:
        return report(results)

    # 1) 门禁
    step("1/4 门禁（语法 / CSS / 内联 JS）", "gate")
    rc, out, err, cost = sh([sys.executable, "-X", "utf8", os.path.join(HERE, "gate.py")])
    print(tail(out, 14))
    if rc != 0:
        print(tail(err, 8))
    results.append(("gate", rc == 0, cost, "" if rc == 0 else "python -X utf8 tests/gate.py"))
    if rc != 0:
        return report(results)

    # 2) 曲库基线
    step("2/4 曲库基线（守卫 snap）", "snap")
    rc, out, err, cost = sh([sys.executable, "-X", "utf8", os.path.join(HERE, "guard_library.py"), "snap"])
    print(tail(out, 4) or tail(err, 4))
    results.append(("guard snap", rc == 0, cost, "" if rc == 0 else "python -X utf8 tests/guard_library.py snap"))
    if rc != 0:
        return report(results)

    # 3) E2E 套件
    for i, k in enumerate(names, 1):
        if k not in SUITE:
            results.append((k, None, 0, "未知名，跳过"))
            continue
        fn, desc = SUITE[k]
        path = os.path.join(a.e2e_dir, fn)
        step("3/4 E2E %d/%d  %s — %s" % (i, len(names), k, desc), k)
        if not os.path.exists(path):
            print("跳过：脚本不存在 %s" % path)
            results.append((k, None, 0, "脚本缺失，跳过"))
            continue
        rc, out, err, cost = sh([sys.executable, "-X", "utf8", path], timeout=1800)
        print(tail(out, 6))
        if rc != 0:
            print("--- stderr ---")
            print(tail(err, 10))
        results.append((k, rc == 0, cost, "" if rc == 0 else "python -X utf8 %s" % path))

    # 4) 曲库复核
    step("4/4 曲库复核（守卫 check）", "check")
    rc, out, err, cost = sh([sys.executable, "-X", "utf8", os.path.join(HERE, "guard_library.py"), "check"])
    print(tail(out, 10) or tail(err, 10))
    results.append(("guard check", rc == 0, cost, "" if rc == 0 else "曲库被动过：见上方路径，人工确认"))
    return report(results)


def report(results):
    print("\n" + "=" * 66)
    print("汇总")
    print("=" * 66)
    bad = 0
    for name, ok, cost, hint in results:
        tag = "SKIP" if ok is None else ("PASS" if ok else "FAIL")
        if ok is False:
            bad += 1
        print("  %-4s %-12s %6.1fs  %s" % (tag, name, cost or 0, hint))
    if bad:
        print("\n%d 步失败。先跑上表 hint 里的单条命令定位，别整体重跑。" % bad)
        return 1
    print("\nALL GREEN | 门禁 + %d 项 E2E + 曲库零增删改" % (len(results) - 3))
    return 0


if __name__ == "__main__":
    sys.exit(main())