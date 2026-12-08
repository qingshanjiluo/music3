# -*- coding: utf-8 -*-
"""真实下载冒烟：走 /api/queue 完整链路（搜索→取直链→下载→打标签），落到临时子目录。

用途：上上轮的生产事故（镜像没装 yt-dlp）说明"站点能开 ≠ 功能可用"，
回归必须有一条真的把歌下下来的用例。用完即删，绝不动用户曲库。
"""
import os, shutil, sys, time
import requests as rq

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard_library as _guard   # 曲库守卫：跑完必须零增删

B = "http://127.0.0.1:8420"
EMAIL, PW = "sifangzhiji@qq.com", "Pipi20100817"
ROOT = r"D:\音乐"
SUB = "_e2e_dl"
ABS = os.path.join(ROOT, SUB)

S = rq.Session(); S.trust_env = False
for _ in range(80):
    try:
        if S.get(B + "/login", timeout=3).status_code == 200:
            break
    except Exception:
        pass
    time.sleep(0.5)
S.post(B + "/api/login", json={"email": EMAIL, "password": PW}, timeout=10)

before = S.get(B + "/api/stats", params={"act": "library"}, timeout=180).json()
n_before = before.get("total")
print("基线：曲库 %s 首，%.2f GB" % (n_before, (before.get("bytes") or 0) / 1073741824))

# 曲库守卫：记下全量音频清单，跑完比对（防止像上次那样把测试歌写进 投稿/）
_guard.do_snap(_guard.DEFAULT_ROOT, _guard.DEFAULT_STATE)

if os.path.isdir(ABS):
    shutil.rmtree(ABS, ignore_errors=True)

print("=== 1) 发起单曲下载任务（QQ 源 → 临时子目录）===")
r = S.post(B + "/api/queue", json={"keywords": ["晴天 周杰伦"], "n": 1,
                                   "sources": ["qq"], "dest": SUB, "force": True},
           timeout=60)
print("status:", r.status_code, r.text[:200])
assert r.status_code == 200, "任务创建失败"
jid = r.json().get("job")
assert jid, "没拿到 job id"

print("=== 2) 等任务结束（最多 240s）===")
st, last = None, ""
t0 = time.time()
while time.time() - t0 < 240:
    d = S.get(B + "/api/jobs", timeout=20).json()
    rows = d if isinstance(d, list) else (d.get("jobs") or [])
    me = next((x for x in rows if x.get("id") == jid), None)
    if not me:
        time.sleep(2); continue
    st = me.get("state")
    line = "state=%s ok=%s fail=%s done=%s" % (st, me.get("ok"), me.get("fail"), me.get("done"))
    if line != last:
        print("   ", line); last = line
    if st in ("done", "error", "canceled"):
        break
    time.sleep(3)
print("耗时 %.1fs" % (time.time() - t0))

print("=== 3) 校验落盘文件 ===")
files = []
if os.path.isdir(ABS):
    for dp, _, fs in os.walk(ABS):
        for f in fs:
            p = os.path.join(dp, f)
            files.append((os.path.relpath(p, ROOT), os.path.getsize(p)))
for f, sz in files:
    print("   %8.1f KB  %s" % (sz / 1024, f))
mp3 = [x for x in files if x[0].lower().endswith(".mp3")]
assert st == "done", "任务未成功结束：%s" % st
assert mp3, "没有下到 mp3：%s" % files
name, size = mp3[0]
assert size > 200 * 1024, "文件太小（%d 字节），可能是空壳" % size
assert "晴天" in name, "下到的不是目标曲目：%s" % name
print("✓ 真实下载成功：%s（%.1f KB）" % (name, size / 1024))

print("=== 4) 清理并核对基线 ===")
shutil.rmtree(ABS, ignore_errors=True)
assert not os.path.isdir(ABS), "临时目录未清掉"
after = S.get(B + "/api/stats", params={"act": "library"}, timeout=180).json()
n_after = after.get("total")
print("清理后：曲库 %s 首" % n_after)
assert n_after == n_before, "曲库数量变了：%s -> %s" % (n_before, n_after)

print("ALL GREEN | 任务 done · 真实 mp3 %.1f KB · 落到 %s · 清理后曲库回到 %s 首" % (size / 1024, SUB, n_after))

# 守卫复核：曲库必须零增删改（_e2e_dl 已删，所以这里应当干净）
_rc = _guard.do_check(_guard.DEFAULT_ROOT, _guard.DEFAULT_STATE, show=20)
assert _rc == 0, "曲库守卫失败：测试动到了用户曲库，见上方路径"