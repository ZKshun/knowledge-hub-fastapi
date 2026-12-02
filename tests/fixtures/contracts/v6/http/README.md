# v6 原 HTTP 契约证据

固定 Nest 源 `95917a30f695cb8df97e1f7f0060aeba033b50ab`；
`source-build.json` 绑定 52 个导出源文件、133 个编译文件及原锁构建。
全部请求、标题、正文、ID 和审核员均为合成数据。未使用真实 `.env`、用户文档或收费模型。

| 文件 | 原观测 | 范围 |
| --- | --- | --- |
| `observed.json` / `manifest.json` | 215 次 | 默认开启审核的 16 路 HTTP、DTO、query、状态和优先级 |
| `no-review.json` / `no-review-manifest.json` | 18 次 | 配置字符串精确为 `false`，显式审核接口仍可用 |
| `uri.json` / `uri-manifest.json` | 18 次 | 编码参数、静态段、坏 UTF8、错误 method、JSON→URI→DTO 顺序 |
| `regression/*.json` / `regression/manifest.json` | 75 次 | 每条历史 v1 请求及原 before-state 独立植入 v6 后重新观测 |
| `publish-regression.json` / `publish-regression-manifest.json` | 32 + 55 次 | v3/v4完全相同请求和before，固定v6真实HTTP/PG/Mongo；受控原channel编码三路消息 |
| `regression-extra.json` / `regression-extra-manifest.json` | 9 次断言输入，另 1 次创建 setup | 旧手写 null/status/多字段/form 回归受 v6 状态规则影响的补证 |

各 JSON 保留原始响应 bytes（hex）、状态码、Content-Type；主组还保存完整原 headers。
75 条回放保留原 PG/Mongo 前后状态，并逐项绑定历史输入文件 SHA256。旧 v1–v5 文件未修改。
这些实例禁用 RustFS/MQ/ES/Graph，因此这里证明 HTTP 和双库存储，不证明真实三管线投递。

## 复采

先按 [固定原启动器](../../../../../scripts/legacy_v6/launch.py) 和
[回归专用启动器](../../../../../scripts/legacy_v6/regression_launch.py) 建立本项目独立合成实例。
主实例 `3107/knowledge_hub_legacy_v6`、免审实例 `3108/knowledge_hub_legacy_v6_no_review`
的首次顺序采集要求空业务库。不要重置他人实例、共享测试库或已有归档。
回归实例为 `3109/knowledge_hub_legacy_v6_regression`，脚本只接受该明确目标，逐项重建自身业务记录。
运行输出必须是新的 `.local` 路径，核对差异后才建立新的证据记录；不能覆盖本目录 golden。

```powershell
$env:NO_PROXY='127.0.0.1,localhost'
$env:PYTHONIOENCODING='utf-8'
.venv/Scripts/python.exe -m scripts.legacy_v6.http_capture --output .local/v6-http-new.json
.venv/Scripts/python.exe -m scripts.legacy_v6.http_no_review_capture --output .local/v6-no-review-new.json
.venv/Scripts/python.exe -m scripts.legacy_v6.http_uri_capture --output .local/v6-uri-new.json
.venv/Scripts/python.exe -m scripts.legacy_v6.http_regression_capture --output .local/v6-regression-new
.venv/Scripts/python.exe -m scripts.legacy_v6.http_regression_supplement --output .local/v6-regression-extra-new.json
.venv/Scripts/python.exe -m scripts.legacy_v6.http_publish_regression --output .local/v6-publish-regression-new.json
```

75 条中四项 Mongo 故障只命中 `appName=kh-v6-http-regression` 的原连接；先检查不存在其他活动
`failCommand`，只关闭自己设置的故障。Python 回放为每个独立随机 schema 建立专属 Mongo appName，
不停止服务、不全局断网、不改变生产连接配置。旧 D019 恢复契约继续由原测试的明确状态调整验证；
原版未补偿的 raw 状态仍保存在本目录，不把 Python 补偿后的状态写回原观测。

## Python 回放的动态字段

新 251 请求只按已绑定生成 ID 和命名日期字段比较；日期须为 UTC 毫秒格式。其他 JSON 类型、
字段、数组次序、错误文本和响应 Content-Type 均精确比较；非 JSON/HEAD 比较原 bytes 与长度 header。
75 条历史回放沿用既有 ID/日期绑定和无次级排序的同时间分页规则，并检查完整 PG/Mongo 状态与恢复日志。
归档 hash 测试另核对 recipe、源 build 和原响应 bytes，防止把 Python 期望冒充源证据。

实施与未完成门禁见 [HTTP 实施记录](../../../../../docs/versions/v6/http-implementation.md)。

87发布衔接使用Windows现场原Node22.23.2路径，临时回环随机端口Host在recipe结束后关闭；
真实原Nest与双库未改，Rabbit channel只返回合成确认并调用原ChannelWrapper编码，不声明broker结果。
原始87同旧输入hash、request、before由正式测试核对；当前应用期待取v6观测，旧v3/v4 raw不改。

2026-12-02仅格式化http_cases后，215原HTTP真实重采，旧候选与recipes完整保存.local。
215输入/status/type/length和既定动态字段绑定后的body一致；新manifest绑定新采集bytes。
免审request函数/URI输入/87发布输入未变，其raw继续保留。详见HTTP实施记录的格式闭环。
