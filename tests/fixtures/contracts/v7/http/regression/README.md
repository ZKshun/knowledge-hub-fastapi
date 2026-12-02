# 原 v7 对旧 75 项 HTTP 输入的再次观测

固定源 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，原 Node 22.23.2。
`manifest.json` 绑定固定构建、采集器、共享 recipe、全部旧输入和 75 个原输出。
每项保留旧 v1 的 before、method/path/body；唯一新增请求上下文是真实管理员 JWT。
请求经过原 Passport、数据库用户/角色读取、DTO 和业务代码，不替换 guard。
管理员来自原 DDL seed（ADMIN、REVIEWER 两个角色），不是测试伪造角色返回。

采集器 `scripts/legacy_v7/http_regression_capture.py` 使用独占的
`knowledge_hub_legacy_v7_regression` 与 43115；初始化/重复采集都校验双 owner marker。
四项 Mongo 故障仅作用于 `appName=kh-v7-http-regression` 的单次命令。
旧版本 fixture 不改，Python 恢复差异继续通过既有逐项 journal/compensated 断言。

正式归档对应 `.local/v7-http-regression-002`。001 在角色前置核验处失败，
未执行 75 项正文请求；失败 recipe/log 保留在 `.local`，没有把失败产物当金样。
002 在完整格式、Ruff、strict mypy 门禁成功后重新执行。

来源和同输入校验在 `tests/contract/test_v6_http_regression.py`，
业务回放在旧 v1 contract 入口。先行映射见
[历史 HTTP 映射](../../../../../../docs/versions/v7/historical-http-mapping.md)。
