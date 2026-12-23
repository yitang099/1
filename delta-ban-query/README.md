# 三角洲行动 · 封禁查询（演示站）

本地 BFF + 网页：QQ 安全中心扫码 → 查询违规/封禁记录（[shallow.ink](https://df-vercel.shallow.ink/api-docs) 集成后端）。

## 环境变量

| 变量 | 说明 |
|------|------|
| `DELTA_API_KEY` | 控制台申请的 `sk-...`（推荐） |
| `DELTA_API_BASE_URL` | 默认 `https://delta-test-api.shallow.ink` |
| `DELTA_AUTH_MODE` | `api_key`（默认，有 Key 时）/ `bearer` / `anonymous` |
| `PORT` | 默认 `8810` |

未设置 `DELTA_API_KEY` 时使用**匿名 Token**（适合先试流程，稳定性不如正式 Key）。

## 运行

```bash
cd delta-ban-query
pip3 install -r requirements.txt
export DELTA_API_KEY='sk-你的密钥'   # 可选但推荐
python3 main.py
```

浏览器打开 http://127.0.0.1:8810 ，点击「获取登录二维码」，用 **QQ 安全中心** 扫码，完成后自动展示封禁列表。

## API

- `GET /api/health` — 配置与认证状态
- `POST /api/login/qqsafe/qr` — 获取二维码
- `GET /api/login/qqsafe/status?login_id=` — 轮询扫码
- `GET /api/ban?login_id=` — 查封禁（需扫码完成）

仅供查询**已授权绑定的本人账号**。