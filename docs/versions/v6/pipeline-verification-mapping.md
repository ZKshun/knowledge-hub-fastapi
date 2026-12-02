# v6 连续发布审核与索引采证映射

先行总映射已提交 `0d7de57`；本表在新增完整链路采集/回放代码前细化 Task 5。固定原版 `95917a30f695cb8df97e1f7f0060aeba033b50ab`，不改生产流程或旧 golden。

| 源路径/行为 | 新采证入口 | Python 回放/断言 |
| --- | --- | --- |
| documents/review service：默认草稿提审、驳回、publish 提审、批准；待审正文拒绝 | `scripts/legacy_v6/pipeline_capture.py` default 顺序 | `tests/e2e/test_v6_pipeline_e2e.py` HTTP body/status、双库、审核每步行、零或三消息 |
| 已发布正文编辑保留旧索引；重新提审 DELETE；批准 INDEX；archive 与 save-draft DELETE；Archived 直发绕过审核 | 同 default；每步保留 ES/Neo4j 与原完成日志 | API/SQL 时钟关联、旧索引完全不变、三路消息及实际消费结果 |
| 删除待审文档不发消息；孤立审核先保存结果后返回缺文档 | 同 default 最后两步 | deleted/审核结果原局部保存；不加补偿 |
| 精确 false：Published 创建/正文 PATCH INDEX；Published→Draft DELETE；空内容及模型失败的旧管线行为 | 同 no-review 独立库/队列 | 不复用旧 v5 HTTP 状态假设，保留旧管线细粒度断言 |
| 原 Search 晚到/重复快照可在删除后重建索引 | no-review 显式重投原消息；仅测试探针 | 原消息 bytes/UUID/headers/三存储不变，Search version 增加 |
| 同进程三消费者、真实 PG/Mongo/MQ/ES/Neo4j、受控模型 | 新 `pipeline_launch.py`，3110/3111 与两个独占新库/vhost；源 manifest 启动前后核验 | Python 独占 vhost/测试数据库 schema，模型只回环合成，不访问付费服务 |

复用 `legacy_v5.pipeline_capture` 的通用索引等待/消息读取/图完成等待，以及 `pipeline_graph` 的图快照；新证据 manifest 绑定这些原 helper 原始字节，旧脚本不改。两配置的请求/响应原 bytes、所有行、每路 MQ body/header、ES/Neo4j 全部归档。

正式CLI验证在 `.local/v6-cli-run.py` 复用前版隔离资源/启动指纹/运维/正常关闭骨架，用默认审核源19步替换旧v5业务流程。通过真实TCP调用新v6回放比较器，额外记录原始HTTP与MQ；使用实际PG/Mongo客户端核验同一CLI所写行，而非ASGI或注入假store。再上传合成TXT验证对象bytes、草稿删除零MQ且附件保留；精确16项OpenAPI操作、7次空库迁移/索引/恢复CLI、队列ack与关闭核验。免审16步已由独立原实例和Python真实服务回放覆盖。

原采证首轮因探针漏写 `/documents` 前缀在第5步中止，001原字节/部分行保留，没有重置。有效default改用3112/新库`knowledge_hub_legacy_v6_pipeline_002`/新vhost`legacy-v6-pipeline-002`；no-review仍3111。有效两份共35步/53消息，首次Python回放3passed/19.76秒；这仅是端到端范围通过，正式CLI与整版尚待验证。


## 保留索引的观测边界补充（2026-12-02，先于比较器修正）

完整002为2951passed/1failed/0skip/93.48%/1007.59秒，失败在默认流程
`published-edit-stale-index` 的当前与上一步chunks比较。完整日志只保留document/version相同及chunks不同，
详细hit差异被pytest截断；不能声称已经恢复那次失败的具体评分或业务字段差异。原v6连续无消息/empty
16对chunks（含_score）恰好相同，不足以证明这个查询评分始终不变。

后续全新自有ES索引 `kh_v6_retention_probe_1796178140937437700` 克隆实际kh_chunk映射和合成目标记录：
仅增加99个无关记录，目标term查询的 `_score` 从0.2876821变为4.2096553；目标全部_source、
_version、_seq_no、_primary_term和其他hit字段均不变。将这两份真实观测交给原比较器，确定性复现错误拒绝。
原数据见本地 `.local/v6-retention-score-probe-001.json`，SHA256
`5bbb24fac77f48edfccfc2681515d2a9aa6c590ef13caa7cf5799b79594181e9`。该探针未修改既有索引。

| 原职责/证据 | 最小测试适配 | 仍严格保留 |
| --- | --- | --- |
| _score是此测试term查询计算的hit元数据，不是索引存储字段；上面真实probe证明会变化 | 仅v6保留状态比较投影掉chunks每个hit的_score，原raw观测仍完整存档 | _index、_id、全部_source字段含indexed_at/publish_time/embedding及任何其他hit字段 |
| 无消息步骤应保持索引存储内容；空正文允许Search按原流程更新但RAG/Graph保留 | 无消息比较其余完整state；empty只比较保留的chunks，Graph保持原全量比较 | 无消息Search文档/indexedAt/版本，所有Graph节点/关系/时间值，原消息数与原body/数据库断言 |
| 首轮CLI使用旧比较器且有143文件绑定 | 改比较器后运行新CLI002，保留CLI001为其旧指纹的历史成功结果 | 新全资源CLI指纹/HTTP/副作用/关闭审计；不能沿用旧CLI声称新比较器已实跑 |

先加入有界RED：只变化上述真实评分应被允许，同时改存储内容、ID、时间、向量、Search版本或Graph值仍必须失败；
再做单一比较器修正和真实两模式回放。生产、原采证recipe、旧v5通用helper与全部原golden不改。
完整003必须再次通过；若其他字段仍不一致继续调查，不能宽化比较或把诊断单项通过当整版通过。
