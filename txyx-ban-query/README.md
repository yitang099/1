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

上游由酷酷 API 转发腾讯侧数据；若返回 `远程服务器未返回有效的JSON`，为 **zxki 上游暂时不可用**，与应用无关。