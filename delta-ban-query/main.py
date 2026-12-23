"""三角洲查号演示：主流程「输入 QQ」+ 可选扫码（shallow）。

说明：你已注册的 shallow.ink 集成后端**没有**「任意 QQ 免登」接口；
输入 QQ 时走酷酷 txyx（腾讯信用/近 90 天处罚聚合），并筛三角洲相关条目。
"""
from __future__ import annotations

import os
import re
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
ZXKI_URL = "https://api.zxki.cn/api/txyx"
QQ_RE = re.compile(r"^[1-9]\d{4,14}$")
DELTA_HINTS = ("三角洲", "delta", "delta force", "dfhd", "琳琅")

DEFAULT_BASE = "https://delta-test-api.shallow.ink"

DEMO_ZXKI_SAMPLE: dict[str, Any] = {
    "code": 200,
    "message": "请求成功",
    "qq": "123456789",
    "data": {
        "ret": 0,
        "err": 0,
        "message": "success",
        "data": {
            "generated_time": "2025-11-07 13:28",
            "credit_score": {"total_score": 100, "level": "良好"},
            "punishment": {
                "total_count": 1,
                "active_count": 1,
                "security_level": "yellow",
                "active_punishments": [
                    {
                        "game_name": "三角洲行动",
                        "title": "违规行为处罚",
                        "reason": "演示数据：使用外挂",
                        "start_time": "2025-10-01",
                        "end_time": "2025-12-31",
                    }
                ],
            },
            "games": [{"name": "三角洲行动", "status": "restricted"}],
        },
    },
}

app = FastAPI(title="三角洲 QQ 查封禁", version="0.2.0")

_login_sessions: dict[str, dict[str, Any]] = {}
_anon_cache: dict[str, Any] = {"token": "", "fingerprint": "", "expires_at": 0.0}


def _is_delta_text(text: str) -> bool:
    low = (text or "").lower()
    return any(h in low or h in (text or "") for h in DELTA_HINTS)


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
                detail="扫码模式需 DELTA_API_KEY；仅输入 QQ 查询可不配置。",
            )
        h["X-API-Key"] = key
    elif mode == "bearer":
        if not key:
            raise HTTPException(status_code=503, detail="未配置 DELTA_API_KEY。")
        h["Authorization"] = f"Bearer {key}"
    else:
        h["X-Anonymous-Token"] = await _ensure_anonymous_token()
    if extra:
        h.update(extra)
    return h


async def _ensure_anonymous_token() -> str:
    now = time.time()
    if _anon_cache.get("token") and now < float(_anon_cache.get("expires_at") or 0) - 60:
        return str(_anon_cache["token"])
    fp = _anon_cache.get("fingerprint") or str(uuid.uuid4())
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.post(f"{_base_url()}/api/v1/auth/anonymous-token", json={"fingerprint": fp})
    body = r.json()
    if body.get("code") != 0:
        raise HTTPException(status_code=502, detail=body.get("message") or "匿名 Token 失败")
    token = (body.get("data") or {}).get("token") or ""
    if not token:
        raise HTTPException(status_code=502, detail="匿名 Token 响应无 token")
    _anon_cache.update({"token": token, "fingerprint": fp, "expires_at": now + 23 * 3600})
    return token


def _unwrap_zxki(body: dict[str, Any], qq: str) -> dict[str, Any]:
    if body.get("status") == "error":
        return {
            "ok": False,
            "mode": "qq",
            "source": "zxki_txyx",
            "qq": qq,
            "message": body.get("message") or "上游错误",
            "raw": body,
        }
    outer = body.get("data")
    if not isinstance(outer, dict):
        return {"ok": False, "mode": "qq", "source": "zxki_txyx", "qq": qq, "message": "响应格式异常", "raw": body}
    inner = outer.get("data") if isinstance(outer.get("data"), dict) else outer
    punish = inner.get("punishment") or {}
    credit = inner.get("credit_score") or {}
    games = inner.get("games") if isinstance(inner.get("games"), list) else []

    all_rows: list[dict[str, str]] = []
    for p in punish.get("active_punishments") or []:
        if not isinstance(p, dict):
            continue
        all_rows.append(
            {
                "game": p.get("game_name") or "",
                "title": p.get("title") or p.get("punish_type") or "处罚",
                "reason": p.get("reason") or p.get("msg") or "",
                "start": p.get("start_time") or p.get("cheat_date") or "",
                "end": p.get("end_time") or p.get("unban_time") or "",
            }
        )

    delta_rows = [r for r in all_rows if _is_delta_text(r.get("game", "") + r.get("title", "") + r.get("reason", ""))]
    delta_games = [g for g in games if isinstance(g, dict) and _is_delta_text(str(g.get("name") or g.get("game_name") or ""))]

    active_n = int(punish.get("active_count") or 0)
    if delta_rows:
        summary = f"三角洲相关进行中处罚 {len(delta_rows)} 条（总处罚活跃 {active_n} 条）"
    elif active_n:
        summary = f"有 {active_n} 条腾讯侧活跃处罚，但未标出三角洲（可看全部处罚或原始 JSON）"
    else:
        summary = "未查到进行中处罚（QQ 聚合源）"

    return {
        "ok": True,
        "mode": "qq",
        "source": "zxki_txyx",
        "qq": body.get("qq") or qq,
        "generated_time": inner.get("generated_time"),
        "credit": {"total_score": credit.get("total_score"), "level": credit.get("level")},
        "punishment": {
            "total_count": punish.get("total_count", 0),
            "active_count": punish.get("active_count", 0),
            "security_level": punish.get("security_level"),
            "active_punishments": all_rows,
            "delta_punishments": delta_rows,
        },
        "delta_games": delta_games,
        "summary": summary,
        "notice": (
            "输入 QQ 依赖酷酷 txyx，不是 shallow 三角洲专用接口；"
            "与 jcxj 类站的私有上游不同。shallow 仅支持扫码查已授权账号。"
        ),
        "raw": body,
    }


def demo_qq_response(qq: str) -> dict[str, Any]:
    sample = {**DEMO_ZXKI_SAMPLE, "qq": qq}
    parsed = _unwrap_zxki(sample, qq)
    parsed["demo"] = True
    parsed["source"] = "demo"
    parsed["summary"] = f"【演示】上游 txyx 常不可用时的样例。{parsed.get('summary')}"
    return parsed


async def probe_zxki() -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        r = await client.get(ZXKI_URL, params={"qq": "10001"}, headers={"User-Agent": "delta-ban-query/0.2"})
    try:
        body = r.json()
    except Exception:
        return {"upstream_ok": False, "http_status": r.status_code, "hint": "酷酷未返回 JSON（多为腾讯侧 301）"}
    if body.get("status") == "error":
        return {"upstream_ok": False, "hint": body.get("message"), "raw": body}
    return {"upstream_ok": body.get("code") == 200, "http_status": r.status_code}


async def fetch_qq_query(qq: str, *, demo: bool) -> dict[str, Any]:
    if demo:
        return demo_qq_response(qq)
    async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
        r = await client.get(ZXKI_URL, params={"qq": qq}, headers={"User-Agent": "delta-ban-query/0.2"})
    try:
        body = r.json()
    except Exception:
        return {"ok": False, "mode": "qq", "source": "zxki_txyx", "qq": qq, "message": f"上游非 JSON HTTP {r.status_code}"}
    if isinstance(body, dict) and body.get("status") == "error":
        return _unwrap_zxki(body, qq)
    return _unwrap_zxki(body if isinstance(body, dict) else {"data": body}, qq)


@app.get("/api/health")
async def health():
    zxki = await probe_zxki()
    return {
        "ok": True,
        "qq_mode": {"provider": ZXKI_URL, "upstream_ok": zxki.get("upstream_ok"), "probe": zxki},
        "scan_mode": {
            "base_url": _base_url(),
            "api_key_configured": bool(os.environ.get("DELTA_API_KEY", "").strip()),
            "note": "shallow 无任意 QQ 查询，仅扫码",
        },
    }


@app.get("/api/query")
async def query(
    qq: str = Query(..., min_length=5, max_length=15),
    demo: bool = Query(default=False),
):
    qq = qq.strip()
    if not QQ_RE.match(qq):
        raise HTTPException(status_code=400, detail="QQ 号格式无效")
    if demo or os.environ.get("DELTA_FORCE_DEMO", "").lower() in ("1", "true"):
        return demo_qq_response(qq)
    result = await fetch_qq_query(qq, demo=False)
    if not result.get("ok") and os.environ.get("DELTA_AUTO_DEMO", "").lower() in ("1", "true"):
        fb = demo_qq_response(qq)
        fb["upstream_error"] = result.get("message")
        return fb
    return result


@app.post("/api/chaxun")
async def chaxun(qq: str = Query(...), game: str = Query(default="三角洲")):
    """与常见查号站表单类似：qq + game（game 用于展示，数据源仍为 QQ 聚合）。"""
    _ = game
    return await query(qq=qq, demo=False)


# --- shallow 扫码（查本人已授权号，非任意 QQ）---


async def _delta_get(path: str, extra_headers: dict[str, str] | None = None) -> dict[str, Any]:
    headers = await _auth_headers(extra_headers)
    async with httpx.AsyncClient(timeout=25.0) as client:
        r = await client.get(f"{_base_url()}{path}", headers=headers)
    return r.json()


def _fmt_duration(sec: int) -> str:
    sec = int(sec)
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return f"{d}天{h}小时{m}分"
    if h:
        return f"{h}小时{m}分"
    return f"{m}分钟"


def _analyze_record(rec: dict[str, Any], now_ts: float) -> dict[str, Any] | None:
    start = rec.get("start_stmp") or rec.get("start_time") or rec.get("startTime") or 0
    duration = rec.get("duration") or 0
    try:
        start_i, duration_i = int(start), int(duration)
    except Exception:
        start_i, duration_i = 0, 0
    reason = rec.get("reason") or rec.get("title") or rec.get("type") or "未知"
    game = rec.get("game_name") or rec.get("game") or ""
    if duration_i >= PERMANENT_SEC:
        return {"kind": "permanent", "reason": reason, "game": game, "remaining_text": "永久", "end_str": "—"}
    if start_i <= 0 or duration_i <= 0:
        return {"kind": "unknown", "reason": reason, "game": game, "remaining_text": "—", "end_str": "—"}
    end = start_i + duration_i
    remaining = end - int(now_ts)
    if remaining <= 0:
        return None
    return {
        "kind": "temp",
        "reason": reason,
        "game": game,
        "remaining_text": _fmt_duration(remaining),
        "end_str": datetime.fromtimestamp(end).strftime("%Y-%m-%d %H:%M"),
    }


@app.post("/api/login/qqsafe/qr")
async def login_qr():
    body = await _delta_get("/api/v1/login/qqsafe/qr")
    if body.get("code") != 0:
        raise HTTPException(status_code=502, detail=body.get("message") or "获取二维码失败")
    data = body.get("data") or {}
    framework = data.get("frameworkToken") or data.get("framework_token")
    if not framework:
        raise HTTPException(status_code=502, detail="无 frameworkToken")
    login_id = str(uuid.uuid4())
    _login_sessions[login_id] = {"framework_token": framework, "logged_in": False, "qq": "", "updated_at": time.time()}
    return {"login_id": login_id, "qr_image": data.get("qr_image"), "expire": data.get("expire")}


@app.get("/api/login/qqsafe/status")
async def login_status(login_id: str = Query(..., min_length=8)):
    sess = _login_sessions.get(login_id)
    if not sess:
        raise HTTPException(status_code=404, detail="会话过期，请重新取码")
    body = await _delta_get("/api/v1/login/qqsafe/status", {"X-Framework-Token": sess["framework_token"]})
    inner = (body.get("data") or {}) if body.get("code") == 0 else {}
    ic = inner.get("code")
    if ic == 0:
        sess["logged_in"] = True
        sess["qq"] = inner.get("qq") or sess.get("qq")
        sess["framework_token"] = inner.get("framework_token") or inner.get("frameworkToken") or sess["framework_token"]
    phase = {0: "done", 1: "waiting", 2: "scanned", 3: "scanned", -2: "expired"}.get(ic, "unknown")
    return {"login_id": login_id, "phase": phase, "logged_in": sess.get("logged_in"), "qq": sess.get("qq"), "message": inner.get("msg")}


@app.get("/api/ban")
async def ban_scan(login_id: str = Query(..., min_length=8)):
    sess = _login_sessions.get(login_id)
    if not sess or not sess.get("logged_in"):
        raise HTTPException(status_code=400, detail="请先完成扫码")
    body = await _delta_get("/api/v1/df/qqsafe/ban", {"X-Framework-Token": sess["framework_token"]})
    if body.get("code") != 0:
        return {"ok": False, "mode": "scan", "message": body.get("message"), "qq": sess.get("qq"), "raw": body}
    raw = body.get("data")
    records = []
    if isinstance(raw, dict):
        records = raw.get("list") or raw.get("data") or []
    elif isinstance(raw, list):
        records = raw
    bans = [b for r in records if isinstance(r, dict) and (b := _analyze_record(r, time.time()))]
    return {
        "ok": True,
        "mode": "scan",
        "source": "shallow_qqsafe",
        "qq": sess.get("qq"),
        "summary": "封禁中" if bans else "未解析到进行中封禁",
        "bans": bans,
        "raw": body,
    }


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8810")), reload=True)