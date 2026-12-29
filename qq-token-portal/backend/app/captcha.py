"""拼图滑块验证码：生成、缓存、校验。"""
from __future__ import annotations

import base64
import io
import secrets
import time
from dataclasses import dataclass

from PIL import Image, ImageDraw

CAPTCHA_TTL_SEC = 300
TOLERANCE_PX = 8

_store: dict[str, "CaptchaChallenge"] = {}


@dataclass
class CaptchaChallenge:
    captcha_id: str
    offset_x: int
    piece_y: int
    created_at: float
    expires_at: float


def _purge() -> None:
    now = time.time()
    for cid in [k for k, v in _store.items() if v.expires_at < now]:
        del _store[cid]


def _png_data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def create_challenge() -> dict:
    _purge()
    w, h = 320, 160
    piece_w, piece_h = 48, 48
    offset_x = secrets.randbelow(max(1, w - piece_w - 40)) + 20
    piece_y = secrets.randbelow(max(1, h - piece_h - 20)) + 10

    bg = Image.new("RGB", (w, h), (230, 236, 245))
    draw = ImageDraw.Draw(bg)
    for i in range(0, w, 24):
        draw.line([(i, 0), (i, h)], fill=(210, 218, 230))
    for j in range(0, h, 24):
        draw.line([(0, j), (w, j)], fill=(210, 218, 230))
    draw.rectangle([offset_x, piece_y, offset_x + piece_w, piece_y + piece_h], outline=(64, 158, 255), width=2)

    piece = bg.crop((offset_x, piece_y, offset_x + piece_w, piece_y + piece_h))
    hole = Image.new("RGB", (piece_w, piece_h), (245, 247, 250))
    bg.paste(hole, (offset_x, piece_y))

    captcha_id = secrets.token_urlsafe(24)
    now = time.time()
    _store[captcha_id] = CaptchaChallenge(
        captcha_id=captcha_id,
        offset_x=offset_x,
        piece_y=piece_y,
        created_at=now,
        expires_at=now + CAPTCHA_TTL_SEC,
    )

    return {
        "captcha_id": captcha_id,
        "canvas_width": w,
        "canvas_height": h,
        "piece_width": piece_w,
        "piece_height": piece_h,
        "piece_y": piece_y,
        "background_image": _png_data_url(bg),
        "piece_image": _png_data_url(piece),
    }


def verify(captcha_id: str, offset_x: int, duration_ms: int) -> str | None:
    _purge()
    ch = _store.pop(captcha_id, None)
    if not ch or time.time() > ch.expires_at:
        return None
    if duration_ms < 300 or duration_ms > 30000:
        return None
    if abs(offset_x - ch.offset_x) > TOLERANCE_PX:
        return None
    return secrets.token_urlsafe(32)