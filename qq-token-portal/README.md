# QQ 令牌查询门户 — 参考架构

复刻 [6333689.com](https://6333689.com/) **同类形态**（非业务拷贝）：

| 组件 | 说明 |
|------|------|
| **前端** | 单页 `frontend/index.html`：内联 CSS/JS、CSP、自研拼图滑块、`fetch` 调 API |
| **网关** | nginx 托管静态文件，`/api/` 反代到后端 |
| **后端** | FastAPI：`/api/v1/qq-token/public/*`，JSON `{ code, msg, data }` |
| **验证** | GET 滑块图 → POST 校验 → 发放一次性 `verification_token` |
| **查询** | POST 账号 + token → 返回 **10 条**带时间窗的动态码（本仓库为 **演示算法**） |

## 本地运行（验证用）

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8080
```

另开终端用 nginx 或临时静态服务托管 `frontend/`，且需同源；最快自测：

```bash
cd backend && uvicorn app.main:app --port 8080 &
# 用浏览器打开 frontend/index.html 需通过 nginx 同源；或：
curl -s http://127.0.0.1:8080/api/v1/qq-token/public/slider-captcha | head -c 200
```

## 部署到 114（`/data`）

1. 将本目录同步到 `/data/qq-token-portal/`
2. 按 `deploy/nginx.conf.example` 配置域名与 SSL
3. systemd 或 `tmux` 常驻：`uvicorn app.main:app --host 127.0.0.1 --port 8080`
4. 生产替换 `main.py` 里 `mock_token_batch` 为真实令牌/云机服务

## 你要自己实现的部分

- 真实 **QQ/云机令牌** 数据源（本仓库仅 SHA256 演示码）
- **Redis** 存 captcha、verification_token、限流
- 日志、监控、HTTPS 证书、备份

## API 契约（与对照站一致）

- `GET  /api/v1/qq-token/public/slider-captcha`
- `POST /api/v1/qq-token/public/slider-captcha/verify`
- `POST /api/v1/qq-token/public/code/account`