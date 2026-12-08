# -*- coding: utf-8 -*-
"""B站适配器：官方搜索 API 取元数据 + yt-dlp 下载音频。

搜索走 B 站 web 接口（1.2s），不再起 yt-dlp 子进程（15s）。
下载仍用 yt-dlp（要处理音视频分离、格式选择、ffmpeg 转码）。

⚠️ 关键：搜索前必须先访问 bilibili.com 首页拿到 buvid3 cookie，
   否则 search/type 接口返回 412 Precondition Failed。
"""
from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import sys
import time

from .models import Track, safe_name

_SEARCH = "https://api.bilibili.com/x/web-interface/search/type"
_HOME = "https://www.bilibili.com/"


def _ytdlp_vendor_dirs():
    """可能装了 yt-dlp 的额外目录（pip --target 到挂载盘，重启不丢）。去重。"""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    seen, out = set(), []
    for cand in (os.path.join(here, "vendor"), "/app/vendor"):
        if not os.path.isdir(cand):
            continue
        real = os.path.realpath(cand)
        if real in seen:
            continue
        seen.add(real)
        out.append(cand)
    return out


def _ytdlp_cmd():
    """返回调用 yt-dlp 的 argv 前缀。

    优先 PATH 上的可执行文件；其次用 `python -m yt_dlp`。
    ⚠️ 子进程不继承父进程的 sys.path，PYTHONPATH 必须由 _run() 补（见 _env_for_child）。
    """
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    for cand in _ytdlp_vendor_dirs():
        if cand not in sys.path:
            sys.path.insert(0, cand)
    try:
        import yt_dlp  # noqa: F401

        return [sys.executable, "-m", "yt_dlp"]
    except Exception:
        return ["yt-dlp"]   # 老路径：让调用方拿到清晰的失败信息


def _env_for_child():
    """子进程环境：去掉代理，并把 vendor 目录塞进 PYTHONPATH（否则 -m yt_dlp 找不到模块）。"""
    env = dict(_ENV)
    dirs = _ytdlp_vendor_dirs()
    if dirs:
        cur = env.get("PYTHONPATH") or ""
        env["PYTHONPATH"] = os.pathsep.join(dirs + ([cur] if cur else []))
    return env

# 免代理：避免干扰操作者自己的代理
_ENV = dict(os.environ)
for _k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
    _ENV.pop(_k, None)

# B 站必须避开 100026 Hi-Res 轨，否则 ffmpeg 转 mp3 失败产出 0 字节
AUDIO_FMT = "30216/30280/30232/bestaudio"

_TAG = re.compile(r"<[^>]+>")
_SEP = "|@|"

try:
    import requests

    _S = requests.Session()
    _S.trust_env = False
    _S.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": "https://www.bilibili.com/",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
    )
    _cookie_ready = False
except Exception:
    _S = None


def _clean(s):
    """去掉 B 站返回的 <em> 高亮标签与 HTML 实体。"""
    if not s:
        return ""
    return html.unescape(_TAG.sub("", str(s))).strip()


def _ensure_cookie():
    """首次使用时访问首页拿 buvid3，否则搜索会被 412。"""
    global _cookie_ready
    if _cookie_ready or _S is None:
        return _cookie_ready
    try:
        _S.get(_HOME, timeout=12)
        _cookie_ready = bool(_S.cookies.get_dict())
    except Exception:
        _cookie_ready = False
    return _cookie_ready


def _dur_parse(s):
    """'4:10' / '1:02:33' -> 秒。"""
    if not s:
        return 0.0
    parts = str(s).split(":")
    try:
        nums = [int(p) for p in parts]
    except Exception:
        return 0.0
    if len(nums) == 2:
        return float(nums[0] * 60 + nums[1])
    if len(nums) == 3:
        return float(nums[0] * 3600 + nums[1] * 60 + nums[2])
    try:
        return float(nums[0])
    except Exception:
        return 0.0


def _run(args, timeout=180):
    try:
        p = subprocess.run(
            args,
            capture_output=True,
            timeout=timeout,
            env=_env_for_child(),
            encoding="utf-8",
            errors="replace",
        )
        return p.returncode, (p.stdout or ""), (p.stderr or "")
    except subprocess.TimeoutExpired:
        return -9, "", "timeout"
    except Exception as e:
        return -1, "", repr(e)


def api_available():
    return _S is not None


def search(keyword, limit=20, log=None, retries=3):
    """官方 API 搜索，返回 Track 列表。约 1.2 秒。

    失败时返回空列表（调用方可退回 yt-dlp 方式）。
    """
    if _S is None:
        return []
    _ensure_cookie()

    for attempt in range(max(1, retries)):
        try:
            r = _S.get(
                _SEARCH,
                params={
                    "search_type": "video",
                    "keyword": keyword,
                    "page": 1,
                    "page_size": min(50, max(1, int(limit))),
                },
                timeout=15,
            )
            j = r.json()
        except Exception as e:
            if log:
                log("bili-api ERR %r" % (e,))
            return []

        code = j.get("code")
        if code == 0:
            break
        # -412 / 412: 风控。等一次再试
        if code in (-412, 412) or r.status_code == 412:
            if attempt < retries - 1:
                if log:
                    log("bili-api 412，8s 后重试")
                time.sleep(8)
                global _cookie_ready
                _cookie_ready = False
                _ensure_cookie()
                continue
        if log:
            log("bili-api code=%s msg=%s" % (code, str(j.get("message"))[:60]))
        return []

    res = ((j.get("data") or {}).get("result")) or []
    out = []
    for it in res:
        bvid = it.get("bvid") or ""
        if not bvid:
            continue
        dur = _dur_parse(it.get("duration"))
        pic = it.get("pic") or ""
        if pic.startswith("//"):
            pic = "https:" + pic
        out.append(
            Track(
                source="bilibili",
                track_id=bvid,
                title=_clean(it.get("title")),
                artists=_clean(it.get("author")),
                album="",
                duration_s=dur,
                ext="mp3",
                cover_url=pic,
                page_url="https://www.bilibili.com/video/%s" % bvid,
            )
        )
    return out


def search_user(keyword, limit=20, log=None, retries=3):
    """B站 UP 主搜索（search_type=user），返回 UP 主列表：mid/name/face/fans/sign。"""
    if _S is None:
        return []
    _ensure_cookie()
    for attempt in range(max(1, retries)):
        try:
            r = _S.get(
                _SEARCH,
                params={
                    "search_type": "user",
                    "keyword": keyword,
                    "page": 1,
                    "page_size": min(50, max(1, int(limit))),
                },
                timeout=15,
            )
            j = r.json()
        except Exception as e:
            if log:
                log("bili-user ERR %r" % (e,))
            return []
        code = j.get("code")
        if code == 0:
            break
        if code in (-412, 412) or r.status_code == 412:
            if attempt < retries - 1:
                if log:
                    log("bili-user 412，8s 后重试")
                time.sleep(8)
                global _cookie_ready
                _cookie_ready = False
                _ensure_cookie()
                continue
        if log:
            log("bili-user code=%s msg=%s" % (code, str(j.get("message"))[:60]))
        return []
    res = ((j.get("data") or {}).get("result")) or []
    out = []
    for it in res:
        mid = it.get("mid") or it.get("uid")
        if not mid:
            continue
        face = it.get("face") or ""
        if face.startswith("//"):
            face = "https:" + face
        out.append({
            "mid": str(mid),
            "name": _clean(it.get("name")),
            "face": face,
            "fans": int(it.get("fans") or 0),
            "sign": _clean(it.get("sign")),
        })
    return out


def search_up_videos(mid, keyword, limit=20, log=None, retries=3):
    """UP 主视频列表：优先官方 x/space/arc/search（mid），退回
    search_type=video 按 keyword 过滤并命中 author 匹配 mid 的视频。"""
    if _S is None:
        return []
    _ensure_cookie()
    mid_s = str(mid)
    # 优先官方空间接口（部分环境无 wbi 签名时可能返回 -101，再走退路）
    try:
        r = _S.get(
            "https://api.bilibili.com/x/space/arc/search",
            params={
                "mid": mid_s,
                "pn": 1,
                "ps": min(50, max(limit * 4, 20)),
                "order": "pubdate",
            },
            timeout=15,
        )
        j = r.json()
        if j.get("code") == 0:
            res = ((j.get("data") or {}).get("list") or {}).get("vlist") or []
            out = []
            for it in res:
                out.append({
                    "bvid": it.get("bvid") or "",
                    "title": _clean(it.get("title")),
                    "author": _clean(it.get("author")),
                    "duration": _dur_parse(it.get("duration")),
                    "cover": (it.get("pic") or "").replace("//", "https://"),
                    "page_url": "https://www.bilibili.com/video/%s" % (it.get("bvid") or ""),
                    # 发布时间戳（秒），供前端按「今天/本周/本月/更早」分组
                    "created": int(it.get("created") or 0),
                    "play": int(it.get("play") or 0),
                })
                if len(out) >= limit:
                    break
            if out:
                return out
    except Exception as e:
        if log:
            log("bili-upvideos ERR %r" % (e,))
    # 退路：按 keyword 搜索视频，命中 author 匹配 mid
    got = search(keyword, limit=min(60, max(limit * 4, 20)), log=log, retries=retries)
    out = []
    for t in got:
        if (t.artists or "") == mid_s:
            out.append({
                "bvid": t.track_id,
                "title": t.title,
                "author": t.artists,
                "duration": t.duration_s,
                "cover": t.cover_url,
                "page_url": t.page_url,
                "created": 0,
                "play": 0,
            })
            if len(out) >= limit:
                break
    return out


def search_ytdlp(keyword, limit=20, retries=3):
    """旧路：yt-dlp 搜（约 15s）。API 不可用时兜底。"""
    fmt = _SEP.join(["%(id)s", "%(title)s", "%(duration)s", "%(uploader)s", "%(webpage_url)s"])
    url = "bilisearch%d:%s" % (max(1, int(limit)), keyword)
    args = _ytdlp_cmd() + [
        "--encoding",
        "utf-8",
        "--no-warnings",
        "--skip-download",
        "--playlist-items",
        "1-%d" % limit,
        "--print",
        fmt,
        url,
    ]
    out = ""
    for attempt in range(retries):
        rc, out, err = _run(args, timeout=240)
        if out.strip():
            break
        if "412" in (err or "") or "429" in (err or ""):
            if attempt == 0:
                time.sleep(8)
                continue
            break
    tracks = []
    for line in (out or "").splitlines():
        line = line.strip()
        if not line or _SEP not in line:
            continue
        parts = line.split(_SEP)
        if len(parts) < 5:
            continue
        vid, title, dur, up, page = parts[0], parts[1], parts[2], parts[3], parts[4]
        if not vid.startswith("BV") and not vid.isdigit():
            continue
        try:
            d = float(dur)
        except Exception:
            d = 0.0
        tracks.append(
            Track(
                source="bilibili",
                track_id=vid,
                title=title,
                artists=up,
                duration_s=d,
                ext="mp3",
                page_url=page or ("https://www.bilibili.com/video/%s" % vid),
            )
        )
    return tracks


def search_any(keyword, limit=20, log=None):
    """优先 API，失败退回 yt-dlp。"""
    got = search(keyword, limit=limit, log=log)
    if got:
        return got
    if log:
        log("bili API 无结果，退回 yt-dlp")
    return search_ytdlp(keyword, limit=limit)


def search_mv(kw, limit=8):
    """搜适合当 MV 的 B 站视频：只留有时长(>60s)、优先标题含 MV/官方等词。"""
    kw2 = "%s MV" % kw
    cands = search(kw2, limit=limit) or []
    if not cands:
        cands = search(kw, limit=limit) or []
    KEY = ("mv", "官方", "music video", "音乐视频", "录像", "live", "现场")
    L, H = [], []
    for t in cands:
        if not (t.duration_s and 60 <= (t.duration_s or 0) <= 900):
            continue
        (H if any(k in t.title.lower() for k in KEY) else L).append(t)
    return H + L


def _cookie_args():
    """B 站已对匿名下载视频流返回 403/567 —— 有配置 cookie 就带上，否则返回空。
    cookie 形如 `SESSDATA=xxx; bili_jct=yyy; buvid3=zzz`（浏览器 F12 复制整串）。"""
    try:
        from . import config as _cfg

        ck = (_cfg.load().get("bili_cookie") or "").strip()
    except Exception:
        ck = ""
    if not ck:
        return []
    return ["--add-header", "Cookie: " + ck]


def download_video(track, dest_dir, timeout=900, quality="best[height<=1080]"):
    """下载 B 站视频（MV 用，不转码，保留画面）。返回 (ok, msg, path)。"""
    os.makedirs(dest_dir, exist_ok=True)
    base = safe_name("%s - %s (MV)" % (track.artists or "B站", track.title), 100)
    final = os.path.join(dest_dir, base + ".mp4")
    if os.path.exists(final) and os.path.getsize(final) > 500 * 1024:
        return True, "exists", final

    url = track.page_url or ("https://www.bilibili.com/video/%s" % track.track_id)
    tmp = os.path.join(dest_dir, ".tmp_" + base + ".%(ext)s")
    ck_args = _cookie_args()
    rc, out, err = _run(
        _ytdlp_cmd() + [
            "--encoding", "utf-8",
            "-f", "bv*[height<=1080]+ba/b[height<=1080]/" + quality,
            "--merge-output-format", "mp4",
            "--no-playlist",
            "--no-warnings",
            "-o", tmp,
        ] + ck_args + [url],
        timeout=timeout,
    )
    produced = os.path.join(dest_dir, ".tmp_" + base + ".mp4")
    if os.path.exists(produced) and os.path.getsize(produced) > 500 * 1024:
        os.replace(produced, final)
        return True, "ok", final
    # 可能是别的后缀（mkv/webm），找出来改名
    for ext in ("mp4", "mkv", "webm", "flv"):
        p2 = os.path.join(dest_dir, ".tmp_" + base + "." + ext)
        if os.path.exists(p2) and os.path.getsize(p2) > 500 * 1024:
            dst = os.path.join(dest_dir, base + "." + ext)
            os.replace(p2, dst)
            return True, "ok(%s)" % ext, dst
    raw_msg = (err or out or "")
    if any(k in raw_msg for k in ("403", "567", "412")) and not ck_args:
        return False, ("B站拒绝了匿名请求（403/412/567）：请在「设置 → B站 Cookie」填 SESSDATA 后重试"), ""
    return False, "yt-dlp rc=%s: %s" % (rc, raw_msg[-240:]), ""


def download(track, dest_dir, timeout=900):
    """下 B 站音频转 mp3。返回 (ok, msg, path)。"""
    os.makedirs(dest_dir, exist_ok=True)
    base = safe_name("%s - %s" % (track.artists or "B站", track.title), 100)
    final = os.path.join(dest_dir, base + ".mp3")
    if os.path.exists(final) and os.path.getsize(final) > 150 * 1024:
        return True, "exists", final

    tmp = os.path.join(dest_dir, ".tmp_" + base + ".%(ext)s")
    url = track.page_url or ("https://www.bilibili.com/video/%s" % track.track_id)
    ck_args = _cookie_args()      # 音频下载也要带 cookie，否则匿名请求常被 412/403
    rc, out, err = _run(
        _ytdlp_cmd() + [
            "--encoding",
            "utf-8",
            "-x",
            "--audio-format",
            "mp3",
            "--audio-quality",
            "0",
            "-f",
            AUDIO_FMT,
            "--no-playlist",
            "--no-warnings",
            "-o",
            tmp,
        ] + ck_args + [url],
        timeout=timeout,
    )
    produced = os.path.join(dest_dir, ".tmp_" + base + ".mp3")
    if os.path.exists(produced) and os.path.getsize(produced) > 150 * 1024:
        try:
            os.replace(produced, final)
            # B站没有歌词接口，落盘后联网补一份
            lyric = ""
            try:
                from . import config as _c2, lyricfill

                if _c2.load().get("auto_lyric", True) and track.title:
                    ly, src = lyricfill.find_lyric(track.title, track.artists or "")
                    if ly:
                        lyric = ly
                        lyricfill.save_cached(final, ly)
            except Exception:
                pass
            try:
                from . import tagger

                tagger.tag(
                    final,
                    title=track.title,
                    artists=track.artists,
                    cover_url=track.cover_url,
                    lyric=lyric,
                    source="bilibili",
                )
            except Exception:
                pass
            return True, "ok", final
        except Exception as e:
            return False, repr(e), ""
    # 清理残留
    for f in os.listdir(dest_dir):
        if f.startswith(".tmp_" + base):
            try:
                os.remove(os.path.join(dest_dir, f))
            except Exception:
                pass
    raw_msg = (err or out or "no output")
    if any(k in raw_msg for k in ("403", "567", "412")) and not ck_args:
        return False, ("B站拒绝了匿名请求（403/412/567）：请在「设置 → B站 Cookie」填 SESSDATA 后重试"), ""
    return False, raw_msg[-400:], ""
