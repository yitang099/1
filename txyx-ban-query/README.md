# txyx-ban-query

基于 [酷酷 API · txyx](https://api.zxki.cn/doc/txyx.html) 的本地测试页：FastAPI 代理上游 + 简单 Web UI。

## 启动

```bash
cd txyx-ban-query
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8765
```

浏览器打开 `http://127.0.0.1:8765/`。

## API

- `GET /api/query?qq=123456789` — 查询并解析主要字段
- `GET /api/health` — 健康检查

## 说明

截至 2026-12，**酷酷 `txyx` 上游普遍不可用**：网关返回 `远程服务器未返回有效的JSON`（腾讯侧 301 HTML）。文档页「今日调用」也常为 0。这不是你 URL 写错。

- 联调 UI：打开页面勾选 **演示模式**，或 `GET /api/query?qq=123456&demo=true`
- 探测：`GET /api/upstream-check`
- 真实数据：等酷酷修复（文档页邮箱 8670468@qq.com），或改用道友 API 等有密钥的商业上游（需自行改 `main.py`）

## 环境变量（可选）

- `TXYX_FORCE_DEMO=1` — 所有查询走演示样例  
- `TXYX_AUTO_DEMO=1` — 上游失败时自动回退演示样例