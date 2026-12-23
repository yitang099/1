# 三角洲 · df-vercel.shallow.ink 查封禁

对接 [Delta Force API 用户中心](https://df-vercel.shallow.ink/api-docs) 与后端 **`https://df-api.shallow.ink`**（与官方 Koishi 插件相同）。

## 使用方式（输入 QQ）

shallow **不能**用 API Key 直接查任意陌生 QQ。流程是：

1. 配置 `DELTA_API_KEY`（用户中心申请的 `sk-...`）
2. 每个要查的 QQ：**扫码绑定一次**（QQ 安全中心）
3. 以后 **只填 QQ** 即可查询 → 调用 `GET /login/qqsafe/ban?frameworkToken=...`

绑定信息保存在本地 `data/accounts.json`（勿提交 git）。

## 运行

```bash
cd delta-ban-query
pip3 install -r requirements.txt
export DELTA_API_KEY='sk-你的密钥'
python3 main.py
# http://127.0.0.1:8810
```

可选：`DELTA_API_BASE_URL`（默认 `https://df-api.shallow.ink`，亦可用 `df-api-eo.shallow.ink`）。

## 接口

| 路径 | 说明 |
|------|------|
| `GET /api/query?qq=` | 主流程：已绑定 QQ 查封禁 |
| `POST /api/chaxun?qq=` | 表单兼容 |
| `POST /api/login/qqsafe/qr` | 扫码绑定 |
| `GET /api/accounts` | 已绑定列表 |

文档参考：Apifox 项目与 [koishi-plugin-delta-force](https://github.com/Entropy-Increase-Team/koishi-plugin-delta-force) 的 `ApiService`。