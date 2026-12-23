"""酷酷 API (txyx) 封号查询 — 本地测试用 BFF + 静态页。"""
from __future__ import annotations

import os
import re
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path

ZXKI_URL = "https://api.zxki.cn/api/txyx"
QQ_RE = re.compile(r"^[1-9]\d{4,14}$")

# 酷酷文档页示例 JSON（上游正常时的结构参考）
DEMO_ZXKI_SAMPLE: dict[str, Any] = {
    "code": 200,
    "message": "请求成功",
    "qq": "123456",
    "data": {
        "ret": 0,
        "err": 0,
        "message": "success",
        "data": {
            "generated_time": "2025-11-07 13:28",
            "credit_score": {
                "total_score": 100,
                "level": "不良",
            },
            "punishment": {
                "total_count": 0,
                "active_count": 0,
                "active_punishments": [],
                "security_level": "green",
            },
        },
    },
}

app = FastAPI(title="腾讯游戏封号查询 (zxki 测试)", version="0.1.0")
STATIC = Path(__file__).resolve().parent / "static"


def _unwrap_zxki(body: dict[str, Any]) -> dict[str, Any]:
    """酷酷 API 外层 code/message + 内层 data.data 结构。"""
    if body.get("status") == "error":
        return {
            "ok": False,
            "source": "zxki",
            "message": body.get("message") or "上游错误",
            "raw": body,
        }
    outer = body.get("data")
    if not isinstance(outer, dict):
        return {"ok": False, "source": "zxki", "message": "响应格式异常", "raw": body}
    inner = outer.get("data") if isinstance(outer.get("data"), dict) else outer
    punish = inner.get("punishment") or {}
    credit = inner.get("credit_score") or {}
    active = punish.get("active_punishments") or []
    history_rows = []
    for p in active:
        if not isinstance(p, dict):
            continue
        history_rows.append(
            {
                "title": p.get("title") or p.get("punish_type") or "处罚",
                "reason": p.get("reason") or p.get("msg") or "",
                "start": p.get("start_time") or p.get("cheat_date") or "",
                "end": p.get("end_time") or p.get("unban_time") or "",
                "game": p.get("game_name") or "",
            }
        )
    level = credit.get("level") or ""
    total_score = credit.get("total_score")
    out = {
        "ok": True,
        "qq": body.get("qq"),
        "generated_time": inner.get("generated_time"),
        "credit": {"total_score": total_score, "level": level},
        "punishment": {
            "total_count": punish.get("total_count", 0),
            "active_count": punish.get("active_count", 0),
            "security_level": punish.get("security_level"),
            "active_punishments": history_rows,
        },
        "summary": _summary(punish, level),
        "raw": body,
    }
    return out


def _summary(punish: dict[str, Any], credit_level: str) -> str:
    active = int(punish.get("active_count") or 0)
    if active > 0:
        return f"存在 {active} 条进行中处罚"
    total = int(punish.get("total_count") or 0)
    if total > 0:
        return "当前无进行中处罚（历史有记录）"
    if credit_level:
        return f"未查到进行中处罚；信用档：{credit_level}"
    return "未查到进行中处罚"


def demo_response(qq: str) -> dict[str, Any]:
    sample = {**DEMO_ZXKI_SAMPLE, "qq": qq}
    inner = sample["data"]["data"]
    inner = {**inner, "main_user_name": qq}
    parsed = _unwrap_zxki(sample)
    parsed["source"] = "demo"
    parsed["demo"] = True
    parsed["summary"] = (
        f"【演示数据】上游 zxki 当前不可用；此为文档样例结构。QQ={qq} "
        + (parsed.get("summary") or "")
    )
    return parsed


async def probe_zxki() -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        r = await client.get(
            ZXKI_URL,
            params={"qq": "10001"},
            headers={"User-Agent": "Mozilla/5.0 (compatible; txyx-ban-query/0.1)"},
        )
    try:
        body = r.json()
    except Exception:
        return {
            "upstream_ok": False,
            "http_status": r.status_code,
            "hint": "酷酷网关未返回 JSON，多为上游腾讯接口 301/下线。接口文档今日调用常为 0。",
            "contact": "8670468@qq.com（酷酷文档页）",
            "snippet": r.text[:200],
        }
    if body.get("status") == "error":
        return {
            "upstream_ok": False,
            "http_status": r.status_code,
            "hint": body.get("message"),
            "detail": "酷酷在代请求腾讯侧时拿到 HTML 301，不是你可修的参数问题。",
            "contact": "8670468@qq.com",
            "raw": body,
        }
    return {"upstream_ok": body.get("code") == 200, "http_status": r.status_code, "raw": body}


async def fetch_txiy(qq: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
        r = await client.get(
            ZXKI_URL,
            params={"qq": qq},
            headers={"User-Agent": "Mozilla/5.0 (compatible; txyx-ban-query/0.1)"},
        )
    try:
        body = r.json()
    except Exception as exc:
        return {
            "ok": False,
            "source": "zxki",
            "message": f"上游非 JSON (HTTP {r.status_code})",
            "raw": r.text[:500],
        }
    if isinstance(body, dict) and body.get("status") == "error":
        return _unwrap_zxki(body)
    if r.status_code >= 400 and body.get("code") != 200:
        return {
            "ok": False,
            "source": "zxki",
            "message": body.get("message") or f"HTTP {r.status_code}",
            "raw": body,
        }
    return _unwrap_zxki(body)


@app.get("/api/health")
async def health():
    probe = await probe_zxki()
    return {
        "ok": True,
        "upstream": ZXKI_URL,
        "upstream_ok": probe.get("upstream_ok"),
        "upstream_probe": probe,
    }


@app.get("/api/upstream-check")
async def upstream_check():
    return await probe_zxki()


@app.get("/api/query")
async def query(
    qq: str = Query(..., min_length=5, max_length=15),
    demo: bool = Query(default=False, description="true 时返回文档样例，用于 UI 联调"),
):
    qq = qq.strip()
    if not QQ_RE.match(qq):
        raise HTTPException(status_code=400, detail="QQ 号格式无效")
    if demo or os.environ.get("TXYX_FORCE_DEMO", "").lower() in ("1", "true", "yes"):
        return demo_response(qq)
    result = await fetch_txiy(qq)
    if not result.get("ok") and os.environ.get("TXYX_AUTO_DEMO", "").lower() in ("1", "true"):
        fallback = demo_response(qq)
        fallback["upstream_error"] = result.get("message")
        return fallback
    return result


@app.post("/api/chaxun")
async def chaxun_compat(qq: str = Query(...), game: str = Query(default="")):
    """与 jcxj 类似的表单名；game 仅展示用，zxki 为 QQ 聚合查询。"""
    _ = game
    return await query(qq=qq)


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")