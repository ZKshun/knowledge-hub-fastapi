# 原 v7 对冻结 v6 HTTP 序列的再次观测

固定源 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，原 Node 22.23.2。
`default` 保留 215 项旧 case，`uri` 保留 18 项原 method/path/body bytes，
`no-review` 保留精确 `DOCUMENT_REQUIRE_APPROVAL=false` 的 18 项旧 case。
body 里的旧 reviewerId/name 没有删除；它们在 v7 被 whitelist 拒绝及随后工作流改变，
均由原应用重新观测得出。没有从 Python 响应构造 expected。

每组 `manifest.json` 绑定旧输入 bytes、固定源构建、采集器及 raw/observed 输出；
raw 保留 HTTP 响应 bytes、headers、绑定后的真实请求路径。
两个配置的 `startup.json` 记录源构建、原进程/launcher、recipe 与配置。
默认/URI 采完后，仅验证并停止本任务的 43115 原进程，再以新 recipe 启动 false 实例。
其他原应用、数据库、MQ、ES 和图数据没有被重置。

采集命令为 `scripts/legacy_v7/http_historical_sequence_capture.py --group <组> --output <新目录>`；
需要先运行经过源码与双 owner marker 验证的原回环服务，并通过全部静态门禁。
真实管理员 JWT 经过原用户/角色查询；每组只重置本任务的文档/审核/Mongo 数据，身份 seed 保留。

旧输入与原输出完整性校验、当前回放位于 `tests/contract/test_v6_http*.py`。
先行映射见 [历史 HTTP 映射](../../../../../../docs/versions/v7/historical-http-mapping.md)。
