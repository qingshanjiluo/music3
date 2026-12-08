# -*- coding: utf-8 -*-
"""后台任务中心：创建、查询、SSE 订阅进度。"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid

_LOCK = threading.Lock()
_JOBS = {}

# 每个 job 保留的最大日志条数
MAX_LINES = 500
# 落盘保留的任务条数（重启后仍能在「批量」页看到最近任务，含失败清单）
MAX_PERSIST = 30


def _persist_path():
    d = None
    try:
        from . import config as _cfg

        d = _cfg.load().get("cache_dir")
    except Exception:
        d = None
    if not d:
        d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_cache")
    return os.path.join(d, "jobs.json")


def _record(j, keep_lines=60):
    return {
        "id": j.get("id"),
        "kind": j.get("kind"),
        "state": j.get("state"),
        "created": j.get("created"),
        "updated": j.get("updated"),
        "total": j.get("total", 0),
        "done": j.get("done", 0),
        "ok": j.get("ok", 0),
        "skip": j.get("skip", 0),
        "fail": j.get("fail", 0),
        "error": j.get("error", ""),
        "meta": j.get("meta") or {},
        "lines": (j.get("lines") or [])[-keep_lines:],
    }


def _save_locked():
    """调用方必须已持有 _LOCK。原子写，失败静默（持久化不是关键路径）。"""
    try:
        rows = [_record(j) for j in sorted(_JOBS.values(), key=lambda x: x.get("created", 0))[-MAX_PERSIST:]]
        p = _persist_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False)
        os.replace(tmp, p)
        return True
    except Exception:
        return False


def save():
    with _LOCK:
        return _save_locked()


def _load_persisted():
    try:
        with open(_persist_path(), "r", encoding="utf-8") as f:
            rows = json.load(f)
        if not isinstance(rows, list):
            return 0
        n = 0
        for r in rows[-MAX_PERSIST:]:
            if not isinstance(r, dict) or not r.get("id"):
                continue
            if r.get("state") == "running":
                # 进程死掉时还标着 running 的任务：标成 interrupted，别假装还在跑
                r["state"] = "interrupted"
                r.setdefault("error", "服务重启，任务已中断")
            r.setdefault("version", 0)
            r.setdefault("lines", [])
            r.setdefault("meta", {})
            r.setdefault("updated", r.get("created", time.time()))
            _JOBS[r["id"]] = r
            n += 1
        return n
    except Exception:
        return 0


_LOADED = _load_persisted()


def create(kind, total=0, meta=None):
    """建任务，返回 job_id。"""
    jid = uuid.uuid4().hex[:12]
    with _LOCK:
        _JOBS[jid] = {
            "id": jid,
            "kind": kind,
            "state": "running",   # running / done / error / canceled
            "created": time.time(),
            "updated": time.time(),
            "total": total,
            "done": 0,
            "ok": 0,
            "skip": 0,
            "fail": 0,
            "lines": [],
            "meta": meta or {},
            "error": "",
            "version": 0,
        }
        _save_locked()
    return jid


def set_meta(jid, **kv):
    """把附加信息并入 job.meta（如失败条目清单，供「重试失败项」用）。"""
    with _LOCK:
        j = _JOBS.get(jid)
        if not j:
            return False
        m = j.get("meta")
        if not isinstance(m, dict):
            m = {}
            j["meta"] = m
        m.update(kv)
        j["updated"] = time.time()
        j["version"] += 1
        _save_locked()
        return True


def log(jid, text, **counters):
    """追加一行日志，可选累加计数器。"""
    with _LOCK:
        j = _JOBS.get(jid)
        if not j:
            return
        line = "%s %s" % (time.strftime("%H:%M:%S"), text)
        j["lines"].append(line)
        if len(j["lines"]) > MAX_LINES:
            j["lines"] = j["lines"][-MAX_LINES:]
        for k, v in counters.items():
            if k in j:
                j[k] += v
        j["updated"] = time.time()
        j["version"] += 1
        # 每 8 条落一次盘：够新，又不至于每行日志都写文件
        if j["version"] % 8 == 0:
            _save_locked()


def progress(jid, done=None, total=None):
    with _LOCK:
        j = _JOBS.get(jid)
        if not j:
            return
        if done is not None:
            j["done"] = done
        if total is not None:
            j["total"] = total
        j["updated"] = time.time()
        j["version"] += 1


def finish(jid, state="done", error=""):
    with _LOCK:
        j = _JOBS.get(jid)
        if not j:
            return
        j["state"] = state
        j["error"] = error
        j["updated"] = time.time()
        j["version"] += 1
        _save_locked()


def get(jid, since=0):
    """取快照。since>0 时只返回该版本之后的增量日志。"""
    with _LOCK:
        j = _JOBS.get(jid)
        if not j:
            return None
        snap = {k: v for k, v in j.items() if k != "lines"}
        if since and j["version"] > since:
            snap["new_lines"] = j["lines"][-30:]
        else:
            snap["lines"] = list(j["lines"])
        return snap


def list_jobs(limit=20):
    with _LOCK:
        rows = sorted(_JOBS.values(), key=lambda x: -x["created"])[:limit]
        return [
            {
                "id": r["id"],
                "kind": r["kind"],
                "state": r["state"],
                "done": r["done"],
                "total": r["total"],
                "ok": r["ok"],
                "fail": r["fail"],
                "skip": r["skip"],
                "created": r["created"],
                "meta": r["meta"],
            }
            for r in rows
        ]


def cancel(jid):
    with _LOCK:
        j = _JOBS.get(jid)
        if j and j["state"] == "running":
            j["state"] = "canceled"
            j["updated"] = time.time()
            j["version"] += 1
            _save_locked()
            return True
    return False


def forget(ids):
    """从任务中心彻底移除（含落盘记录），用于卡片「移除」/「清空队列」。
    不删日志文件以外的任何东西，返回实际移除的条数。"""
    if isinstance(ids, str):
        ids = [ids]
    ids = [x for x in (ids or []) if x]
    if not ids:
        return 0
    with _LOCK:
        n = 0
        for jid in ids:
            if _JOBS.pop(jid, None) is not None:
                n += 1
        if n:
            _save_locked()
        return n


def is_canceled(jid):
    with _LOCK:
        j = _JOBS.get(jid)
        return bool(j and j["state"] == "canceled")


def sse_format(jid, since=0):
    """生成一条 SSE 事件文本。"""
    snap = get(jid, since=since)
    if snap is None:
        return "event: error\ndata: {\"error\":\"unknown job\"}\n\n"
    return "event: progress\ndata: %s\n\n" % json.dumps(snap, ensure_ascii=False)


def cleanup(max_age=3600):
    """清理超时已完成任务。"""
    now = time.time()
    with _LOCK:
        for k in list(_JOBS.keys()):
            j = _JOBS[k]
            if j["state"] != "running" and now - j["updated"] > max_age:
                del _JOBS[k]
