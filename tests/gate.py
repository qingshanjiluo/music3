# -*- coding: utf-8 -*-
"""统一门禁：Python 语法 + CSS 花括号配平/变量 + 内联 JS 语法（node --check）。

每轮改完代码先跑这一支，再跑 E2E。
用法：python -X utf8 D:/Temp/_gate.py [项目根目录]
"""
import io
import os
import re
import subprocess
import sys
import tempfile

ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = []


def section(t):
    print("=== %s ===" % t)


# 1) Python 语法：所有 .py
section("Python 语法")
py_files = []
for dp, _, fs in os.walk(os.path.join(ROOT, "src")):
    for f in fs:
        if f.endswith(".py"):
            py_files.append(os.path.join(dp, f))
for f in [os.path.join(ROOT, "run.py"), os.path.join(ROOT, "launcher.py")]:
    if os.path.exists(f):
        py_files.append(f)
for f in sorted(py_files):
    try:
        src = io.open(f, encoding="utf-8").read()
        compile(src, f, "exec")
    except SyntaxError as e:
        fails.append("PY %s:%s %s" % (os.path.relpath(f, ROOT), e.lineno, e.msg))
print("%d 个 py 文件" % len(py_files))

# 2) CSS 花括号配平 + 常见失配（从 web.py 的 PAGE 里抽）
section("CSS 配平")
web = io.open(os.path.join(ROOT, "src", "web.py"), encoding="utf-8").read()
style_blocks = re.findall(r"<style>(.*?)</style>", web, re.S)
css = "\n".join(style_blocks)
no_comment = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
opens, closes = no_comment.count("{"), no_comment.count("}")
if opens != closes:
    fails.append("CSS 花括号不配平: { %d vs } %d" % (opens, closes))
print("样式块 %d 个，{ %d / } %d" % (len(style_blocks), opens, closes))
# 变量引用与定义
used = set(re.findall(r"var\((--[a-zA-Z0-9_-]+)\)", no_comment))
defined = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", no_comment))
missing = sorted(u for u in used if u not in defined)
if missing:
    fails.append("CSS 变量未定义: %s" % ", ".join(missing[:8]))
print("变量 %d 个已定义，引用 %d 个，缺失 %d" % (len(defined), len(used), len(missing)))

# 3) 内联 JS：抽出 <script>…</script> 逐块 node --check
section("内联 JS 语法")
scripts = re.findall(r"<script>(.*?)</script>", web, re.S)
node = None
try:
    node = subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=20).stdout.strip()
except Exception:
    node = None
if not node:
    print("跳过：本机没有 node")
else:
    for idx, js in enumerate(scripts):
        if not js.strip():
            continue
        f = os.path.join(tempfile.gettempdir(), "_gate_js_%d.js" % idx)
        io.open(f, "w", encoding="utf-8", newline="\n").write(js)
        r = subprocess.run(["node", "--check", f],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        status = "ok" if r.returncode == 0 else "FAIL"
        print("块 %d（%d 字节）%s" % (idx, len(js), status))
        if r.returncode != 0:
            fails.append("JS 块 %d: %s" % (idx, (r.stderr or "").strip().splitlines()[:3]))

# 4) 危险模式扫描（以往踩过、且静默失效的写法）
section("危险模式")
pat = [
    (r'getElementById\(\s*id\s*\+\s*[\'"]-', "getElementById 双拼 id（历史 bug）"),
    (r'window\._sfull', "引用 window._sfull（let 声明不在 window 上）"),
]
warn = 0
for rx, desc in pat:
    hits = re.findall(rx, web)
    if hits:
        warn += len(hits)
        print("  ⚠ %s ×%d" % (desc, len(hits)))
# 内联 onclick 只统计（几乎所有按钮都用它，不能当失败）
inline = len(re.findall(r'onclick="[a-zA-Z_$][\w$]*\(', web))
print("  内联 onclick 调函数 %d 处（这些函数必须在 window 上）" % inline)
if not warn:
    print("  危险写法无命中")

section("结果")
if fails:
    for x in fails:
        print("FAIL:", x)
    sys.exit(1)
print("ALL GREEN | Python 语法 + CSS 配平/变量 + JS 语法 全通过")