# v6 两配置真实审核与索引链路

固定原版 `95917a30f695cb8df97e1f7f0060aeba033b50ab`，52源/133编译的manifest绑定在每份记录中。原应用连接专用PostgreSQL、MongoDB、RabbitMQ、Elasticsearch、Neo4j，Embedding/Chat仅回环合成；对象存储关闭，上传对象另由正式CLI验证。

| 记录 | 范围 | HTTP/显式重投 | MQ |
| --- | --- | --- | --- |
| default.json | 默认开审：提审、驳回、批准、开审正文修改、再提审、归档绕过、草稿、待审删除与孤立审核部分保存 | 19 HTTP | 18 |
| no-review.json | 精确false：创建Published/正文编辑/空内容/模型错误、下架/重发、删除后Search晚到与重复、显式审核仍有效 | 14 HTTP+2重投 | 35 |

每步保存原响应bytes/hash、完整PG/Mongo与该文档审核行、全部消息body/属性、双ES与Neo4j及图完成日志。`*-chat-requests.jsonl`是原Node请求的9条原始provider记录（默认3/免审6），测试逐body比较；不是Python生成的期望。动态ID/时间在Python测试中有明确对应，API时间与SQL行对应，未改变字段的时刻和无消息的索引保持不变。

公开记录来自003，collector所有静态检查在采集前通过。初次001因测试脚本少写路由前缀失败；002完成后，全仓mypy发现采集器三处Optional索引类型错误。修正后003在同一已完成自有库追加新ID：先核旧全部ID都来自指定前次记录、文档已软删、审核均处理完，没有清空旧数据。记录`previousCompletedCaptureSha256`绑定此前完成记录。001/002、旧recipe/manifest/raw bytes与审计保留在本地 `.local/v6-pipeline-pre-typecheck/`；旧v1–v5黄金数据未变。

运行入口：`scripts/legacy_v6/pipeline_launch.py`和`pipeline_capture.py`。default为3112/`knowledge_hub_legacy_v6_pipeline_002`/`legacy-v6-pipeline-002`，免审3111/`knowledge_hub_legacy_v6_pipeline_no_review`/`legacy-v6-no-review`；绝不连接原项目运行卷。验证命令使用`KH_RUN_STORAGE_DB_TESTS=1`、`KH_RUN_PIPELINE_TESTS=1`、`KH_RUN_GRAPH_NEO4J_TESTS=1`与`NO_PROXY=127.0.0.1,localhost`，执行`pytest tests/e2e/test_v6_pipeline_e2e.py`。仅provenance测试不需要存储开关。

原003重新采集35步/53消息通过，provenance与raw bytes 1项通过；Python对002完成3项/19.76秒，003完整回放再次3项/12.07秒通过；最终全套结果以正式验收记录为准。不会把局部验证等同整版验收。
