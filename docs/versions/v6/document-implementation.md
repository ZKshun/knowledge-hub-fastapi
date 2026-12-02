# v6 文档状态、发布与CRUD副作用实施记录

2026-12-01实施记录，2026-12-02同步状态；先行映射提交`0d7de5731011666a83a9fb8db8ff0a1a6455cf40`，固定原源`95917a30f695cb8df97e1f7f0060aeba033b50ab`。本scope已实现并完成限定验证，根独立247项通过，整版尚未验收。**移植不是重写，不顺便优化；先映射再代码，不确定查原版。** 不将局部通过称作全套、CLI、CI或合并。

## 实际需求链路

| 需求 | 入口/副作用 | 失败与实际证据 |
| --- | --- | --- |
| R6.1创建/发布状态 | create先0/1/审批校验；仅免审1保存后INDEX。publish外层查状态，需审0/1调用submit后读正文，Archived仍direct二次查询/PG save/Mongo/INDEX | 原187受控观测，181方法回放+三路bytes；直接发布保留两读，原2→内层3仍可发布；普通消息错误不撤销状态 |
| R6.1归档/草稿 | archive_document/save_document_as_draft仅1→2/0，PG保存后DELETE，元数据响应 | 无Mongo读取/CRUD journal；原request ID，publishTime保留；真实SQL/三路消息与confirm gate |
| R6.1/R6.5 PATCH | metadata_check在首次Mongo前；原3只禁title/content；异status只1→0。保存后有新正文用原DTO，否则raw Mongo读，再按old/new状态/免审/content定义同步 | metadata-only原无Mongo changes仍保留prepare/日志锁/metadata+completed；post-read失败保留已提交PG且无消息。summary/content继续原CAS/补偿 |
| R6.5 DELETE | before_delete在本次metadata后、Mongo快照/prepare/删除写前执行，仅原1 safeUnpublish(raw请求ID) | 失败前可已有3DELETE；取消hook期间零prepare/写；后续未提交写恢复不补投。原其他状态含raw9零消息 |
| R6.2交界 | get_metadata/save_metadata/load_publication_content三个公开端口供ReviewService；新metadata保留raw9、TypeORM整entity差分/DB时钟、DATETIME_AUTO BSON | 真实原metadata4→3Python测试；A审核独立调用本端口验证，审核流程归reviews scope，不由本报告冒称完成 |

生产仅`modules/documents/{service,workflow,store,writes}.py`。service编排、workflow聚合状态与safe规则、store增加三个端口并转发窄kwargs、writes保留原框架而增加首Mongo前check/本次delete callback/无正文写分支。没有移除journal、全局放宽旧get enum、审核事务/补偿/自动恢复、Outbox或新publisher消息schema。

根所有共享models/errors/repositories/storage_models/config/app/路由/Alembic由根实施；新增ReviewService由A、HTTP/schema/transport由B负责。root当前接线状态/整链路结果另看整版验收，本scope不代替其验证。

## 原证据→RED→最小实现

[先行流程映射](document-flow-mapping.md)先于代码；[原证据说明](../../../tests/fixtures/contracts/v6/documents/README.md)列出边界、资源和重放命令。原锁构建52源/133compiled、Node22.23.2/pnpm12.5.1与四份record/recipe/raw hash绑定，旧v1–v5golden未改。

- direct187原观测：受控em对NULL title的6个非pending记录不模拟PG约束，原字节保留；真实SQL28另补这6例500。正式181方法回放+1hash初跑178failed/4passed（.local/v6-document-direct-red.log），包括旧DELETE多发/晚发的实际断言，不只新签名TypeError。最小service/workflow后182passed/0.81秒。首次GREEN尝试的5差异属于测试分类/取保存失败前时钟/Code属性tag，原record未改；测试解释修正后通过。首次实现自查也将时钟获取改为与原单次Date取值一致，不以Python输出改写golden。
- metadata真实原4观测→新方法缺失3RED（.local/v6-document-metadata-red.log）→窄复用既有存储3GREEN/1.51秒，Code保持原对象，旧get raw9仍严格报错。
- storage真实原28→16failed/12passed（.local/v6-document-storage-red-002.log），明确metadata下架后置读取失败时旧PG仍1不等于原0、原状态错误被前置Mongo/旧签名遮住等。首次诊断测试构造漏kw-only changes已修，其日志不冒充有效业务RED。原R之后writer最小增量→与metadata联合31passed/10.67秒。
- gates实际原四个三confirm受控场景→Python4passed/0.15秒；验证DELETE仍未写、archive已写、create/direct publish已保存且请求等待三个confirm完成。

500原内部name/message完整保留；Python比较公开错误分类/副作用，400/404字符串与对应日志严格比较。没有把假数据库trace当真实SQL；没有把Python取消当Node HTTP断开语义。

## 旧恢复与限定验证

最终限定联合：**291passed / 0skip / 49.24秒，四生产模块branch coverage89.04%**。日志`.local/v6-document-final-001.log`，JUnit`.local/v6-document-final.xml`，coverage`.local/v6-document-coverage.json`。这不是全仓覆盖率或完整套件。

执行集合：unit/documents的test_create_document/test_update_document/test_delete_document/test_v6_document_flow/test_v6_document_gates；integration/documents的test_v6_document_metadata/test_v6_document_storage/test_v6_document_recovery/test_mutation_semantics/test_mutation_recovery/test_mutation_fencing/test_concurrent_mutations。真实库开关KH_RUN_STORAGE_DB_TESTS=1，独立COVERAGE_FILE，不使用HTTP/共享图。291之后将原证据hash测试从direct扩到四档案，另4passed/0.15秒（与291中的1项重叠，不相加伪造新的联合数）。

旧授权3unit+2integration fake/test只适应明确版本变化：创建2拒绝、PATCH非法转换拒绝/仅1→0，Draft删除零MQ，Published删除写前callback/原request ID、commit回包失败后恢复不重投。正文/摘要/version/时刻/已接受补偿断言保留。原mutation恢复/fencing/并发全部在上述联合实跑。

新增取消两项在自身真实双库：early hook等待中取消，没有prepared或存储写；Mongo已执行后取消，重启store恢复正文/version并写rollback fence，第二次恢复0，callback仍仅原一次。prepared/日志行锁/metadata+completed同事务、D020结束证明及D021–D025屏障未删；没有在恢复服务加publisher。

最终14个拥有范围Python文件Ruff格式/check、四源strict mypy通过，`.local/v6-document-static-final.log`。五个原Node采集/guard脚本及四份manifest逐项hash验证。无新增依赖或新移植SDK源码；公共版本/原应用归属/许可由根统一处理。

## 冻结与未完成边界

四生产文件已冻结，hash见`.local/v6-document-production-freeze.json`。原两个新C PG/Mongo库保留，Python只清理自己新UUID测试库；未写主HTTP库/A审核库、真实broker或Neo4j，不停共享服务。

根独立247项及主键generic-plan诊断通过，真实HTTP两配置、完整三管线E2E、正式CLI与包/许可门禁已分别通过；全套/最终Linux CI另见[验收记录](acceptance.md)。第7节映射矩阵不被泛称全部穷尽：受控先后/故障与真实SQL互补，未实施全服务断电、全部并发调度或Node取消；原条件竞争、晚到消息与局部失败保持。未把原无唯一pending/原归档绕审核等行为顺便优化。
