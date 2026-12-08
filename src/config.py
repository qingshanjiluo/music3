# -*- coding: utf-8 -*-
"""配置加载。优先级: 环境变量 > config.json > 内置默认。"""
from __future__ import annotations

import json
import os

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# MUSIC3_CONFIG 可指向数据目录（如 /data/config.json）—— 避免代码目录更新时把线上配置冲掉
CFG_PATH = os.environ.get("MUSIC3_CONFIG") or os.path.join(_HERE, "config.json")

# ffmpeg/ffprobe：Windows 用绝对路径（WinGet 安装位），其他平台交给 PATH
_FFMPEG_DEF = (
    r"C:\Users\Administrator\AppData\Local\Microsoft\WinGet\Links\ffmpeg.exe"
    if os.name == "nt"
    else "ffmpeg"
)
_FFPROBE_DEF = (
    r"C:\Users\Administrator\AppData\Local\Microsoft\WinGet\Links\ffprobe.exe"
    if os.name == "nt"
    else "ffprobe"
)

DEFAULTS = {
    # 与 library.DEFAULT_ROOT 保持同一规则：MUSIC3_ROOT 优先，非 Windows 回退 ~/音乐
    "root": os.environ.get("MUSIC3_ROOT")
    or (r"D:\音乐" if os.name == "nt" else os.path.join(os.path.expanduser("~"), "音乐")),
    "sources": ["qq", "netease", "bilibili"],
    "search_size": 15,
    "min_score": 0.15,
    "workers": 3,
    "retries": 2,
    "tag_cover": True,
    "tag_lyric": True,
    "auto_lyric": True,
    "qq_quality_order": [14, 11, 10, 8, 4],
    "qq_cookie": "",
    "netease_cookie": "",
    # B 站下载 cookie（SESSDATA 等）。B 站已对匿名下载视频流返回 403/567，
    # 下载 MV 必须带登录 cookie；留空时音频源仍可用，视频下载会给出明确报错。
    "bili_cookie": "",
    "credit_balance": 100,
    "credit_spent": 0,
    "audio_format": "30216/30280/30232/bestaudio",
    "ffmpeg": _FFMPEG_DEF,
    "ffprobe": _FFPROBE_DEF,
    "valid_min_sec": 8,
    "valid_max_sec": 1500,
    "valid_min_bytes": 150 * 1024,
    "cache_dir": os.path.join(_HERE, "_cache"),
    "src_subdir": {
        "bilibili": os.path.join("投稿", "B站"),
        "netease": os.path.join("投稿", "网易云"),
        "qq": os.path.join("投稿", "QQ音乐"),
        "kuwo": os.path.join("投稿", "酷我"),
        "qianqian": os.path.join("投稿", "千千"),
        "migu": os.path.join("投稿", "咪咕"),
    },
    "src_weight": {
        "qq": 1.00,
        "netease": 0.98,
        "kuwo": 0.90,
        "qianqian": 0.85,
        "migu": 0.80,
        "bilibili": 0.70,
    },
}

_cache = None


def load(reload=False):
    global _cache
    if _cache is not None and not reload:
        return _cache
    cfg = dict(DEFAULTS)
    if os.path.exists(CFG_PATH):
        try:
            with open(CFG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception as e:
            # 静默吞掉的代价：线上 config.json 被 heredoc 编码弄坏成非法 JSON，
            # ffmpeg 于是回退到 Windows 绝对路径，转码报 FileNotFoundError，
            # 排查了三轮才定位。这里必须喊出来。
            import sys as _sys

            print(
                "[config] 解析 %s 失败，已回退内置默认值: %r" % (CFG_PATH, e),
                file=_sys.stderr,
                flush=True,
            )
    # 环境变量覆盖
    if os.environ.get("MUSIC3_ROOT"):
        cfg["root"] = os.environ["MUSIC3_ROOT"]
    _cache = cfg
    return cfg


def get(key, default=None):
    return load().get(key, default)


def save(d=None):
    """原子写 config.json 并刷新缓存（默认只写可覆盖键，不丢未知键）。"""
    global _cache
    cur = dict(load())
    if d:
        cur.update(d)
    try:
        tmp = CFG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False, indent=1)
        os.replace(tmp, CFG_PATH)
        _cache = cur
        return True
    except Exception:
        return False
