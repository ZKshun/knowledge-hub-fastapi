# v5 正式CLI与六存储验证

2026-12-01，**CLI002通过**，整版状态仍以[验收](acceptance.md)为准。
实际启动`python -m knowledge_hub.main --env-file <新合成env>`，通过真实TCP请求，
不以ASGITransport/TestClient替代。固定原v5全链路14步/20消息作为逐步比较基线。

## 环境与源指纹

有效证据目录`.local/v5-cli-20261201_090926_193d87`，日志`.local/v5-cli-run-002.log`。
新PG/Mongo库`knowledge_hub_fastapi_v5_cli_20261201_090926_193d87`；新Rabbit vhost与
RustFS bucket均`kh-v5-cli-20261201-090926-193d87`。创建前明确检查不存在/为空。
服务38125；本次合成Embedding24330、Chat24331；Snowflake worker936。

专用外部端口PG55432、Mongo57017、RustFS59000、Rabbit55672/admin55673、
Python ES59201、Python Neo4j57688。原侧ES59200/Neo4j57687及原服务不改。
Neo4j实际Kernel2026.08.1 community，固定镜像/四命名卷详见[运行依据](lifecycle-evidence.md)。
模型key均synthetic，URL全loopback；环境从副本删除所有Settings环境键再写本次配置，
不使用工作区真实.env或继承模型凭据。测试子进程指定UTF8日志编码。

130个生产/迁移/锁/配置/管理脚本/合成provider文件在启动前、ready后、结束时逐个SHA256一致；
汇总指纹为`96e6345508d61ff53983e089c93a1e2877d9fe8140104e6c44d354725811c8f3`。
`startup-source.zip`、三份`*-source.json`、启动时Git状态/patch、运行依赖版本及证据manifest
全部保留；验证时HEAD905be97且实现未提交，不将mapping SHA冒充实现指纹。

## 实际链路结果

| 检查 | 实际结果 |
| --- | --- |
| 七运维CLI | 空库upgrade head→downgrade base→upgrade head；Mongo索引初始化两次；恢复前后两次全0，七次exit0 |
| 正式API | OpenAPI精确七项业务操作，docs可读；实际19业务HTTP成功或预期404 |
| 原14步重放 | 草稿、发布、PATCH归档/草稿、重发、空、合成provider失败、删除、迟到/重复Search、直接创建published和删除 |
| 三路消息 | 主链20+上传删除3=23；exchange/routing/type/UUID/ID/属性及Search快照逐项对照，三路UUID互异 |
| 消费完成 | RAG ack7、Search ack9、KG ack7；三队列ready/unacked全0 |
| 模型 | 3次Embedding、5次Chat；Chat请求body精确等于原5条，响应200×4/400×1 |
| 图与索引 | 每步图/双ES/双库对照；日期类型与数值类型保留；空正文不删旧图；最终图0节点 |
| 上传与对象 | 合成TXT37bytes按S3 GET读回相等；文档删除后仍保留1对象，SHA256见下 |
| 最终数据 | 3条PG文档全部软删，操作日志全部completed；Mongo对应记录保留；列表total0/详情404 |
| 清理 | 仅清除本次自有ES ID；保留新数据库/vhost/bucket及证据，未删除容器卷/共享索引 |
| 关闭 | 应用日志Application shutdown complete；无强杀；Windows启动器exit3，不能写成exit0 |
| 进程/端口 | 自有服务/两provider停止、三个端口关闭；原服务和共享存储仍在监听 |

对象SHA256为`2f2191161dabf9bdca47935abe7d80bce5f0d778ea44af31b1aa46c4a1c12f0e`。
公开业务仍只有七HTTP，无全量建图API；BUILD_ALL另由专用原消息/reader测试覆盖。
CLI中降级只发生于本次空库；既有业务库不得照搬降级演练。

## 失败记录与限定修正

首轮`.local/v5-cli-20261201_090710_07963b`在首次发布后等待完成日志超时。
独立检查同一bytes：UTF8解码无中文marker，GBK解码有，原图写入已完成；这是Windows
采证环境编码问题。只将本地harness子进程PYTHONIOENCODING设utf-8，生产和原recipe不改。
失败运行正常关闭且三时刻源码相同；只清理其唯一自有文档的ES/Graph，PG与原始证据保留。

独审发现消息type/CLI ID缺少显式对照，补严格断言后跑002；污染type与float→int图值探针
已证明比较器会拒绝。原golden未改。最终CLI证据独立审查PASS：13份artifact hash、130文件三时刻与当前bytes、四PID/三端口、各队列/模型/存储记录复核通过；C0/I0/M0。全套/CI另由验收记录报告。
