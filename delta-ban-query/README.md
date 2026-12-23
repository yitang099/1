# 三角洲行动 · 输入 QQ 查询（演示站）

## 你要的「只填 QQ」

主流程：**输入 QQ → 查询**（与常见查号站一致）。

- 数据源：酷酷 `https://api.zxki.cn/api/txyx?qq=`（腾讯信用 + 近 90 天处罚聚合）
- 页面会筛 **三角洲** 相关处罚行，并展示全部活跃处罚
- **不是**你在 shallow 注册的三角洲专用 API；shallow **没有**「任意 QQ 免登」接口

上游 txyx 常出现 301/非 JSON 时，勾选页面「演示模式」或设 `DELTA_FORCE_DEMO=1`。

## shallow（你已注册）

仅用于页面底部「高级 · 扫码查本人号」：`DELTA_API_KEY` + QQ 安全中心扫码。

## 运行

```bash
cd delta-ban-query
pip3 install -r requirements.txt
python3 main.py   # http://127.0.0.1:8810
```

可选：`DELTA_API_KEY`、`PORT`、`DELTA_FORCE_DEMO`、`DELTA_AUTO_DEMO`。

## API

- `GET /api/query?qq=` — **主接口**（输入 QQ）
- `POST /api/chaxun?qq=&game=三角洲` — 表单兼容
- `GET /api/health` — txyx 上游探测
- 扫码：`POST /api/login/qqsafe/qr` 等