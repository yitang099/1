"""参考实现：6333689 同类架构 — 静态页 + /api/v1/qq-token/public/*"""
from __future__ import annotations

import hashlib
import secrets
import time
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from app import captcha

app = FastAPI(title="qq-token-portal-reference", version="0.1.0")

# 验证通过后短期有效的 token（生产环境请用 Redis + 单次消费）
_verification_tokens: dict[str, float] = {}
# 简单限流：account -> last_query_ts
_rate: dict[str, float] = {}
RATE_LIMIT_SEC = 30

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


def ok(data: Any) -> dict:
    return {"code": 0, "msg": "成功", "success": True, "data": data}


def fail(msg: str, code: int = 400, data: dict | None = None) -> JSONResponse:
    body = {"code": code, "msg": msg, "success": False, "data": data or {}}
    return JSONResponse(status_code=200 if code < 400 else code, content=body)


@app.middleware("http")
async def add_trace_headers(request: Request, call_next):
    cid = request.headers.get("x-correlation-id") or str(uuid.uuid4())
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["x-correlation-id"] = cid
    response.headers["x-process-time"] = f"{time.perf_counter() - start:.5f}"
    response.headers["cache-control"] = "no-store"
    return response


@app.get("/api/v1/qq-token/public/slider-captcha")
def get_slider_captcha():
    return ok(captcha.create_challenge())


class VerifyBody(BaseModel):
    captcha_id: str
    offset_x: int
    duration_ms: int = Field(ge=0, le=60000)


@app.post("/api/v1/qq-token/public/slider-captcha/verify")
def post_slider_verify(body: VerifyBody):
    token = captcha.verify(body.captcha_id, body.offset_x, body.duration_ms)
    if not token:
        return fail("验证失败，请重试", code=400)
    _verification_tokens[token] = time.time() + 120
    return ok({"verification_token": token})


class AccountBody(BaseModel):
    account: str
    verification_token: str

    @field_validator("account")
    @classmethod
    def account_digits(cls, v: str) -> str:
        v = v.strip()
        if not v.isdigit() or not (5 <= len(v) <= 10):
            raise ValueError("invalid account")
        return v


def consume_verification(token: str) -> bool:
    exp = _verification_tokens.pop(token, None)
    return exp is not None and exp >= time.time()


def fnv_device_num(account: str) -> int:
    h = 2166136261
    for c in account:
        h = (h ^ ord(c)) * 16777619 & 0xFFFFFFFF
    return h % 99 + 1


def mock_token_batch(account: str) -> dict:
    """演示：10 条 30 秒轮换的动态码。生产环境替换为真实令牌服务。"""
    now = int(time.time() * 1000)
    window = 30_000
    codes = []
    seed = hashlib.sha256(account.encode()).digest()
    for i in range(10):
        valid_from = now + i * window
        expires_at = valid_from + window
        n = int.from_bytes(seed[i * 2 : i * 2 + 2], "big") % 1_000_000
        codes.append(
            {
                "token_code": n,
                "valid_from": valid_from,
                "expires_at": expires_at,
            }
        )
    return {"server_time": now, "device_number": fnv_device_num(account), "codes": codes}


@app.post("/api/v1/qq-token/public/code/account")
def post_code_account(body: AccountBody):
    if not consume_verification(body.verification_token):
        return fail("验证已失效，请重新完成滑块", code=401)

    last = _rate.get(body.account, 0)
    if time.time() - last < RATE_LIMIT_SEC:
        wait = int(RATE_LIMIT_SEC - (time.time() - last)) + 1
        return fail("查询过于频繁，请稍后重试", code=429, data={"retry_after_seconds": wait})

    _rate[body.account] = time.time()
    return ok(mock_token_batch(body.account))


@app.get("/health")
def health():
    return {"status": "ok"}