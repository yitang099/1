"""三角洲行动 · QQ 安全中心扫码 + 违规/封禁查询（shallow.ink 集成后端 BFF）。"""
from __future__ import annotations

import os
import time
import uuid
from datetime import datetime
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pathlib import Path

PERMANENT_SEC = 365 * 9 * 86400
STATIC = Path(__file__).resolve().parent / "static"

DEFAULT_BASE = "https://delta-test-api.shallow.ink"

app = FastAPI(title="三角洲封号查询", version="0.1.0")

# login_id -> { framework_token, qq, logged_in, updated_at }
_login_sessions: dict[str, dict[str, Any]] = {}
_anon_cache: dict[str, Any] = {"token": "", "fingerprint": "", "expires_at": 0.0}


def _base_url() -> str:
    return (os.environ.get("DELTA_API_BASE_URL") or DEFAULT_BASE).rstrip("/")


def _auth_mode() -> str:
    mode = (os.environ.get("DELTA_AUTH_MODE") or "").strip().lower()
    if mode in ("api_key", "bearer", "anonymous"):
        return mode
    return "api_key" if os.environ.get("DELTA_API_KEY", "").strip() else "anonymous"


async def _auth_headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    h: dict[str, str] = {}
    mode = _auth_mode()
    key = os.environ.get("DELTA_API_KEY", "").strip()
    if mode == "api_key":
        if not key:
            raise HTTPException(
                status_code=503,
                detail="未配置 DELTA_API_KEY。请在环境变量中填入 shallow 控制台申请的 sk- 密钥。",
            )
        h["X-API-Key"] = key
    elif mode == "bearer":
        if not key:
            raise HTTPException(status_code=503, detail="未配置 DELTA_API_KEY（Bearer 模式）。")
        h["Authorization"] = f"Bearer {key}"
    else:
        tok = await _ensure_anonymous_token()
        h["X-Anonymous-Token"] = tok
    if extra:
        h.update(extra)
    return h


async def _ensure_anonymous_token() -> str:
    now = time.time()
    if _anon_cache.get("token") and now < float(_anon_cache.get("expires_at") or 0) - 60:
        return str(_anon_cache["token"])
    fp = _anon_cache.get("fingerprint") or str(uuid.uuid4())
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.post(
            f"{_base_url()}/api/v1/auth/anonymous-token",
            json={"fingerprint": fp},
        )
    try:
        body = r.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"匿名 Token 非 JSON: {exc}") from exc
    if body.get("code") != 0:
        raise HTTPException(status_code=502, detail=body.get("message") or "匿名 Token 失败")
    data = body.get("data") or {}
    token = data.get("token") or ""
    if not token:
        raise HTTPException(status_code=502, detail="匿名 Token 响应无 token")
    _anon_cache["token"] = token
    _anon_cache["fingerprint"] = fp
    _anon_cache["expires_at"] = now + 23 * 3600
    return token


def _fmt_duration(sec: int) -> str:
    sec = int(sec)
    days, rem = divmod(sec, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days > 0:
        return f"{days}天{hours}小时{minutes}分"
    if hours > 0:
        return f"{hours}小时{minutes}分"
    return f"{minutes}分钟"


def _analyze_record(rec: dict[str, Any], now_ts: float) -> dict[str, Any] | None:
    start = rec.get("start_stmp") or rec.get("start_time") or rec.get("punishAt") or rec.get("startTime") or 0
    duration = rec.get("duration") or 0
    if not duration and rec.get("end_stmp") and start:
        try:
            duration = int(rec["end_stmp"]) - int(start)
        except Exception:
            pass
    try:
        start_i = int(start)
        duration_i = int(duration)
    except Exception:
        start_i, duration_i = 0, 0

    reason = (
        rec.get("reason")
        or rec.get("type")
        or rec.get("punishReason")
        or rec.get("title")
        or rec.get("detail")
        or "未知"
    )
    game = rec.get("game_name") or rec.get("game") or ""
    game_id = rec.get("game_id") or rec.get("gameId")
    if game and game_id:
        game = f"{game}({game_id})"
    elif game_id:
        game = f"游戏ID {game_id}"

    if duration_i >= PERMANENT_SEC:
        return {
            "kind": "permanent",
            "reason": reason,
            "game": game,
            "remaining_text": "永久",
            "end_str": "—",
        }
    if start_i <= 0 or duration_i <= 0:
        return {
            "kind": "unknown",
            "reason": reason,
            "game": game,
            "remaining_text": "—",
            "end_str": rec.get("end_time") or rec.get("expire_at") or "—",
        }
    end = start_i + duration_i
    remaining = end - int(now_ts)
    if remaining <= 0:
        return None
    return {
        "kind": "temp",
        "reason": reason,
        "game": game,
        "remaining_seconds": remaining,
        "remaining_text": _fmt_duration(remaining),
        "end_str": datetime.fromtimestamp(end).strftime("%Y-%m-%d %H:%M"),
    }


def _summarize_bans(records: list[Any]) -> dict[str, Any]:
    now_ts = time.time()
    bans: list[dict[str, Any]] = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        row = _analyze_record(rec, now_ts)
        if row:
            bans.append(row)
    if any(b["kind"] == "permanent" for b in bans):
        status = "permanent"
    elif bans:
        status = "banned"
    else:
        status = "clean"
    nearest = None
    if bans and status == "banned":
        temp = [b for b in bans if b.get("remaining_seconds") is not None]
        if temp:
            nearest = min(temp, key=lambda x: x["remaining_seconds"])
    return {
        "status": status,
        "status_text": {"clean": "正常", "banned": "封禁中", "permanent": "永久封禁", "error": "查询失败"}.get(
            status, status
        ),
        "active_count": len(bans),
        "bans": bans,
        "nearest": nearest,
    }


async def _delta_get(path: str, extra_headers: dict[str, str] | None = None) -> dict[str, Any]:
    headers = await _auth_headers(extra_headers)
    async with httpx.AsyncClient(timeout=25.0) as client:
        r = await client.get(f"{_base_url()}{path}", headers=headers)
    try:
        return r.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"上游非 JSON (HTTP {r.status_code})") from exc


@app.get("/api/health")
async def health():
    ok = False
    hint = ""
    try:
        if _auth_mode() == "anonymous":
            await _ensure_anonymous_token()
        else:
            await _auth_headers()
        ok = True
        hint = "认证头已就绪"
    except HTTPException as e:
        hint = str(e.detail)
    return {
        "ok": True,
        "base_url": _base_url(),
        "auth_mode": _auth_mode(),
        "api_key_configured": bool(os.environ.get("DELTA_API_KEY", "").strip()),
        "auth_ready": ok,
        "hint": hint,
    }


@app.post("/api/login/qqsafe/qr")
async def login_qr():
    body = await _delta_get("/api/v1/login/qqsafe/qr")
    if body.get("code") != 0:
        raise HTTPException(status_code=502, detail=body.get("message") or "获取二维码失败")
    data = body.get("data") or {}
    framework = data.get("frameworkToken") or data.get("framework_token")
    qr_image = data.get("qr_image") or ""
    if not framework:
        raise HTTPException(status_code=502, detail="上游未返回 frameworkToken")
    login_id = str(uuid.uuid4())
    _login_sessions[login_id] = {
        "framework_token": framework,
        "logged_in": False,
        "qq": "",
        "updated_at": time.time(),
    }
    return {
        "login_id": login_id,
        "framework_token": framework,
        "qr_image": qr_image,
        "expire": data.get("expire"),
        "tip": "请使用 QQ 安全中心 / 三角洲 App 扫描二维码，完成后自动查询封禁记录。",
    }


@app.get("/api/login/qqsafe/status")
async def login_status(login_id: str = Query(..., min_length=8)):
    sess = _login_sessions.get(login_id)
    if not sess:
        raise HTTPException(status_code=404, detail="登录会话不存在或已过期，请重新获取二维码")
    framework = sess["framework_token"]
    body = await _delta_get(
        "/api/v1/login/qqsafe/status",
        {"X-Framework-Token": framework},
    )
    if body.get("code") != 0:
        return {"login_id": login_id, "phase": "error", "message": body.get("message"), "raw": body}

    inner = body.get("data") or {}
    inner_code = inner.get("code")
    msg = inner.get("msg") or inner.get("message") or ""
    phase = "waiting"
    if inner_code == 0:
        real = (
            inner.get("framework_token")
            or inner.get("frameworkToken")
            or inner.get("token")
            or framework
        )
        sess["framework_token"] = real
        sess["logged_in"] = True
        sess["qq"] = inner.get("qq") or sess.get("qq") or ""
        sess["updated_at"] = time.time()
        phase = "done"
    elif inner_code in (2, 3):
        phase = "scanned"
    elif inner_code == 1:
        phase = "waiting"
    elif inner_code == -2:
        phase = "expired"
    else:
        phase = "unknown"

    return {
        "login_id": login_id,
        "phase": phase,
        "inner_code": inner_code,
        "message": msg,
        "qq": sess.get("qq"),
        "logged_in": sess.get("logged_in", False),
        "raw": body,
    }


@app.get("/api/ban")
async def ban_query(login_id: str = Query(..., min_length=8)):
    sess = _login_sessions.get(login_id)
    if not sess:
        raise HTTPException(status_code=404, detail="会话不存在，请重新扫码")
    if not sess.get("logged_in"):
        raise HTTPException(status_code=400, detail="尚未完成扫码登录")
    framework = sess["framework_token"]
    body = await _delta_get(
        "/api/v1/df/qqsafe/ban",
        {"X-Framework-Token": framework},
    )
    if body.get("code") != 0:
        return {
            "ok": False,
            "message": body.get("message") or "查封禁失败",
            "qq": sess.get("qq"),
            "raw": body,
        }
    raw = body.get("data")
    if isinstance(raw, dict):
        records = raw.get("list") or raw.get("data") or raw.get("records") or []
    elif isinstance(raw, list):
        records = raw
    else:
        records = []
    summary = _summarize_bans(records if isinstance(records, list) else [])
    return {
        "ok": True,
        "qq": sess.get("qq"),
        "summary": summary,
        "records": records,
        "raw": body,
    }


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8810")), reload=True)