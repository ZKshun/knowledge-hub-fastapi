# v5 完整原版发布/删除链路

固定源 `bb867d5e75d1c62d0d25243dd2f636492663b0fa`，隔离原锁构建的真实Nest HTTP
3106连接专用PostgreSQL/MongoDB/RabbitMQ/Elasticsearch/Neo4j。两种模型均为loopback
合成服务，不证明真实模型质量。源码与编译指纹见同版lifecycle/source-build.json。

`end-to-end.json`保存14步骤、20消息及每步HTTP/双库/双ES索引/图快照；
`chat-requests.jsonl`保存5次实际原SDK请求和4成功/1合成400响应。
`manifest.json`绑定6个原记录或采集器/启动器文件的精确字节。
首份有效采集位于本地`.local/v5-pipeline-original-001/`，未以Python输出替换。

步骤覆盖草稿、首次发布、PATCH归档/草稿无触发、重发、空正文保留旧图和旧向量块、
合成Embedding/抽取失败、删除、迟到/重复Search快照、直接创建已发布文档不建索引和删除。
三路消息各自UUID；KG与RAG携带ID，Search携带发布快照。KG完成按新日志偏移等待，
图通过只读查询取得，不靠固定休眠推定完成。失败抽取仍保存Document/Chunk但不新增实体关系。

原与Python两Neo4j实例使用同一固定镜像digest，实际Kernel/APOC为2026.08.1；
源配置的latest没有未知历史部署版本含义。日期归一保留应用ISO字符串与Neo4j datetime类型，
只归一动态文档ID/对应块hash与时间值；整数/浮点数/关系和节点类型严格比较。
原库合成记录保留，采集结束仅清理自有ES ID，图由业务DELETE清除。

Python回放见`tests/e2e/test_v5_pipeline_e2e.py`。正式TCP启动和RustFS上传另见
[CLI验证](../../../../../docs/versions/v5/cli-verification.md)，整体验收见
[v5记录](../../../../../docs/versions/v5/acceptance.md)。
