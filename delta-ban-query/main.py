"""三角洲查封禁 — 对接 df-vercel.shallow.ink / df-api.shallow.ink 官方集成后端。"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

QQ_RE = re.compile(r"^[1-9]\d{4,14}$")
STATIC = Path(__file__).resolve().parent / "static"
DATA_DIR = Path(__file__).resolve().parent / "data"
ACCOUNTS_FILE = DATA_DIR / "accounts.json"

# 与 Koishi 插件默认一致：https://df-vercel.shallow.ink 用户中心申请的 Key
DEFAULT_BASE = "https://df-api.shallow.ink"
DOCS_URL = "https://df-vercel.shallow.ink/api-docs"

app = FastAPI(title="三角洲 shallow.ink 查封禁", version="0.3.0")

_login_sessions: dict[str, dict[str, Any]] = {}


def _base_url() -> str:
    return (os.environ.get("DELTA_API_BASE_URL") or DEFAULT_BASE).rstrip("/")


def _api_key() -> str:
    return os.environ.get("DELTA_API_KEY", "").strip()


def _require_key() -> str:
    key = _api_key()
    if not key:
        raise HTTPException(
            status_code=503,
            detail=f"请设置环境变量 DELTA_API_KEY（在 {DOCS_URL} 登录后创建 sk- 密钥）",
        )
    return key


def _load_accounts() -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not ACCOUNTS_FILE.exists():
        ACCOUNTS_FILE.write_text(json.dumps({"accounts": []}, ensure_ascii=False, indent=2), encoding="utf-8")
    return json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8"))


def _save_accounts(data: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ACCOUNTS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _find_account(qq: str) -> dict[str, Any] | None:
    for row in _load_accounts().get("accounts") or []:
        if isinstance(row, dict) and str(row.get("qq")) == qq:
            return row
    return None


def _upsert_account(qq: str, framework_token: str, *, label: str = "") -> None:
    data = _load_accounts()
    accounts: list[dict[str, Any]] = list(data.get("accounts") or [])
    now = datetime.now(timezone.utc).isoformat()
    for row in accounts:
        if str(row.get("qq")) == qq:
            row["framework_token"] = framework_token
            row["updated_at"] = now
            if label:
                row["label"] = label
            break
    else:
        accounts.append(
            {
                "qq": qq,
                "framework_token": framework_token,
                "label": label or qq,
                "bound_at": now,
            }
        )
    data["accounts"] = accounts
    _save_accounts(data)


async def _shallow_request(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    key = _require_key()
    url = f"{_base_url()}{path}"
    headers = {"Authorization": f"Bearer {key}"}
    async with httpx.AsyncClient(timeout=30.0) as client:
        if method == "GET":
            r = await client.get(url, params=params, headers=headers)
        else:
            r = await client.post(url, json=json_body, headers=headers)
    try:
        body = r.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"上游非 JSON HTTP {r.status_code}") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=502, detail="上游响应格式异常")
    return body


def _ok_code(body: dict[str, Any]) -> bool:
    if body.get("success") is True:
        return True
    return body.get("code") == 0


def _err_msg(body: dict[str, Any]) -> str:
    return str(body.get("msg") or body.get("message") or "上游错误")


def _fmt_ts(ts: int | float | None) -> str:
    if not ts:
        return "—"
    try:
        return datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(ts)


def _fmt_duration(sec: int | None) -> str:
    if not sec:
        return "—"
    sec = int(sec)
    if sec > 365 * 9 * 86400:
        return "永久"
    d, rem = divmod(sec, 86400)
    h = rem // 3600
    return f"{d}天{h}小时" if d else f"{h}小时"


def _parse_ban_list(body: dict[str, Any]) -> list[dict[str, Any]]:
    raw = body.get("data")
    if not isinstance(raw, list):
        return []
    rows: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "game": item.get("game_name") or "—",
                "zone": item.get("zone") or "—",
                "type": item.get("type") or "—",
                "reason": item.get("reason") or item.get("strategy_desc") or "—",
                "start": _fmt_ts(item.get("start_stmp") or item.get("cheat_date")),
                "duration": _fmt_duration(item.get("duration")),
            }
        )
    return rows


@app.get("/api/health")
async def health():
    key_ok = bool(_api_key())
    probe: dict[str, Any] = {"skipped": not key_ok}
    if key_ok:
        try:
            body = await _shallow_request("GET", "/login/qqsafe/qr")
            probe = {"ok": _ok_code(body), "message": _err_msg(body) if not _ok_code(body) else "ok"}
        except HTTPException as e:
            probe = {"ok": False, "message": str(e.detail)}
    accounts = _load_accounts().get("accounts") or []
    return {
        "ok": True,
        "docs": DOCS_URL,
        "api_base": _base_url(),
        "api_key_configured": key_ok,
        "probe": probe,
        "bound_qq_count": len(accounts),
        "note": "shallow 只能查已扫码绑定的 QQ；先绑定再输入 Q 查询。",
    }


@app.get("/api/accounts")
async def list_accounts():
    rows = []
    for a in _load_accounts().get("accounts") or []:
        if not isinstance(a, dict):
            continue
        tok = str(a.get("framework_token") or "")
        rows.append(
            {
                "qq": a.get("qq"),
                "label": a.get("label"),
                "token_preview": f"{tok[:4]}…{tok[-4:]}" if len(tok) > 10 else "",
                "bound_at": a.get("bound_at"),
            }
        )
    return {"accounts": rows}


@app.post("/api/login/qqsafe/qr")
async def login_qr(label: str = Query(default="")):
    body = await _shallow_request("GET", "/login/qqsafe/qr")
    if not _ok_code(body):
        raise HTTPException(status_code=502, detail=_err_msg(body))
    framework = body.get("token") or body.get("frameworkToken")
    if not framework and isinstance(body.get("data"), dict):
        framework = body["data"].get("frameworkToken") or body["data"].get("token")
    qr_image = body.get("qr_image") or (body.get("data") or {}).get("qr_image")
    if not framework or not qr_image:
        raise HTTPException(status_code=502, detail="上游未返回 frameworkToken 或二维码")
    if qr_image and not str(qr_image).startswith("data:"):
        qr_image = f"data:image/png;base64,{qr_image}"
    login_id = str(uuid.uuid4())
    _login_sessions[login_id] = {
        "framework_token": framework,
        "label": label.strip(),
        "phase": "waiting",
        "qq": "",
    }
    return {
        "login_id": login_id,
        "qr_image": qr_image,
        "docs": DOCS_URL,
    }


@app.get("/api/login/qqsafe/status")
async def login_status(login_id: str = Query(..., min_length=8)):
    sess = _login_sessions.get(login_id)
    if not sess:
        raise HTTPException(status_code=404, detail="会话过期，请重新获取二维码")
    body = await _shallow_request(
        "GET",
        "/login/qqsafe/status",
        params={"frameworkToken": sess["framework_token"]},
    )
    code = body.get("code")
    phase = "waiting"
    if code == 0:
        phase = "done"
        final = body.get("token") or body.get("frameworkToken") or sess["framework_token"]
        sess["framework_token"] = final
        qq = str(body.get("qq") or "")
        if not qq and isinstance(body.get("data"), dict):
            qq = str(body["data"].get("qq") or "")
        if qq:
            sess["qq"] = qq
            _upsert_account(qq, final, label=sess.get("label") or qq)
    elif code == 2:
        phase = "scanned"
    elif code == -2:
        phase = "expired"
    sess["phase"] = phase
    return {
        "login_id": login_id,
        "phase": phase,
        "code": code,
        "qq": sess.get("qq"),
        "message": _err_msg(body),
        "raw": body,
    }


@app.get("/api/query")
async def query_by_qq(
    qq: str = Query(..., min_length=5, max_length=15),
    demo: bool = Query(default=False),
):
    qq = qq.strip()
    if not QQ_RE.match(qq):
        raise HTTPException(status_code=400, detail="QQ 号格式无效")

    if demo:
        return {
            "ok": True,
            "qq": qq,
            "source": "demo",
            "summary": "【演示】已绑定 QQ 查询 shallow /login/qqsafe/ban 的展示样例",
            "rows": [
                {
                    "game": "三角洲行动",
                    "zone": "国服",
                    "type": "封号",
                    "reason": "演示：违规行为",
                    "start": "2025-10-01 12:00",
                    "duration": "30天0小时",
                }
            ],
            "docs": DOCS_URL,
        }

    acc = _find_account(qq)
    if not acc:
        raise HTTPException(
            status_code=404,
            detail=f"QQ {qq} 尚未绑定。请先扫码绑定（shallow 无法查询未授权的 QQ）。",
        )

    token = acc.get("framework_token")
    if not token:
        raise HTTPException(status_code=400, detail="绑定记录缺少 frameworkToken，请重新扫码")

    body = await _shallow_request(
        "GET",
        "/login/qqsafe/ban",
        params={"frameworkToken": token},
    )
    if not _ok_code(body):
        return {
            "ok": False,
            "qq": qq,
            "source": "shallow",
            "message": _err_msg(body),
            "raw": body,
        }
    rows = _parse_ban_list(body)
    summary = f"共 {len(rows)} 条违规/封禁记录" if rows else "暂无违规记录"
    return {
        "ok": True,
        "qq": qq,
        "source": "shallow",
        "api": f"{_base_url()}/login/qqsafe/ban",
        "summary": summary,
        "rows": rows,
        "raw": body,
    }


@app.post("/api/chaxun")
async def chaxun(qq: str = Query(...), game: str = Query(default="三角洲")):
    _ = game
    return await query_by_qq(qq=qq, demo=False)


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8810")), reload=True)