# v6 历史 E2E 回归映射

日期：2026-12-02。先行映射经主任务批准，范围为 v3/v4/v5 历史消息回放与当前 v6 两配置 HTTP E2E 的职责分离。只改历史测试驱动与专属测试 helper；不改生产、旧 golden 和供 v6 复用的 v5 通用 helper。下文为先行映射；实施结果见末节，历史HTTP与当前HTTP合同分开记录。

## 源边界

固定 v5 `bb867d5e75d1c62d0d25243dd2f636492663b0fa` → v6 `95917a30f695cb8df97e1f7f0060aeba033b50ab` 的完整 Git tree diff 只有文档审核/文档状态服务、DTO/entity/DDL、app wiring、env说明等14路径（含 `.DS_Store`，其中13条文本路径）；RabbitMQ、publisher、consumer、orchestrator、reader、RAG/Search/KG 实现及 SDK 锁无源增量。消费者合同可继续以历史消息验证；不能据此把原 HTTP 状态机当作 v6 合同。

## 冲突与承接

| 旧场景 | v6 合同变化 | 最小处理 |
| --- | --- | --- |
| Draft publish 立即发布并索引 | 默认审核为 PendingReview，不发旧 INDEX，须批准；Archived 直发仍另有路径 | HTTP 生产侧由新 v6 default/no-review 原采证承接；历史消息测试直接投对应已归档消息 |
| PATCH Published→Archived、Archived→Draft | v6 拒绝这些 PATCH 状态迁移，需 archive/save-draft 专用入口 | 不改旧 request/status golden、不插自动批准或旧模式；消费者回放直接种入该历史步已归档 PG/Mongo 后投消息 |
| Published create 原先无消息 | 默认开启审核拒绝；精确 false 成功即三路 INDEX | 旧零消息仅保留为历史事实，不能继续断言当前 HTTP 零消息；新 v6 两配置验证实际创建行为 |
| Published 正文 PATCH 原先不重建 | v6 no-review 立即三路 INDEX；default 保留旧索引 | 新 v6 两配置验证触发差异；历史无消息步骤只改变 reader 输入快照并断言索引无主动变化 |
| Published DELETE | v3 原无删除消息，v4/v5 有两路/三路；v6 是正常 store 前按状态钩子、raw 请求 ID | v3 原结果继续历史消费合同；v4/v5 DELETE 消息回放验证消费清除；v6真实HTTP、Task3 confirm/recovery tests验证当前发送顺序 |

当前 `test_v6_pipeline_e2e.py` 已有 default19步/18消息、no-review16步/35消息的 provenance 断言，真实结果仍以 root 实测报告为准。本评估没有把文件存在等同于 GREEN。其逐步响应/双库/审核行、三路消息和三存储比较，替代的是生产者 HTTP 行为，不能替代历史消费者输入回归。

## 建议的测试边界

保留三个历史测试文件的运行测试入口，但把原 `replay_steps` 的 HTTP 动作改为 **测试侧 seed historical snapshot → publish historical AMQP messages → await consumer completion → compare original downstream state**。文件内历史 source fixture、源 SHA、manifest/hash 验证均保留。名称可改成 historical-message replay，避免误称当前HTTP端到端。无消息步骤仍实际运行种库与索引不变断言；不是 skip。seed 是隔离测试装置，不调用当前 CRUD 服务绕过审核制造“成功 HTTP”。

| 版本 | 归档量与回放内容 | 必须保留的有效断言 |
| --- | --- | --- |
| v3 | 12步、5条 RAG BY_DOC_IDS，fixture `message.body` 为原 JSON 字符串 | 两次有效重建与后续 republish、空正文不删旧 chunks、模型失败后的 chunks、副作用不变、4次 embedding 调用；删除后保留原 v3 `hits` |
| v4 | 14步、14条消息（含晚到/重复 Search 两条） | RAG/Search 两消费链、snapshot独立于库、删除、晚到重建、重复 `_version` 增量、空正文chunks保留、3次 embedding 调用 |
| v5 | 14步、20条消息 | 三消费链、原图类型和副作用、空正文保留图、抽取失败、删除、晚到/重复Search，3 embedding /5 chat 与完整原 chat request body |

**v3 特别点：** 当前旧测试导入 v4 `delete` 期待值并将 v3 delete chunks 改成 v4 空值（L28–34、L120–121附近），那是曾为新版本 HTTP DELETE 加的适配。改为历史消息回放后 v3 delete 没有任何消息，必须直接比较其原 `step["hits"]`，不得额外注入 v4 DELETE；当前 DELETE 消费覆盖由 v4/v5/v6 承担。保留 v3 golden 原字节。

每步先种入原 postgres 与 mongo 全量可观察 shape，正确转换 `$date`/`$oid`，不要仅标题/正文。RAG/KG 是 reader 取库，Search INDEX 是独立快照；必须保持历史 status、deleted、version、publish_time 和零消息中间步骤。不新增 published 过滤，删除消息不读库。种库前后断言消费者不反写 PG/Mongo，不能再宣称由当前服务实现了这些历史写入。

若使用动态 ID，只能按明确字段替换 `documentIds[]`、`documentId`、snapshot.id，以及 PG/Mongo关联。禁止任意字符串替换正文/标题。原 taskId/所有其余字段、key order、headers/contentType/deliveryMode保留。v4/v5先验证 bodyBase64 SHA及解码body相等，再局部映射使用当前 JSON codec；此时应明确“ID映射回放”，不能声称发送字节等于原版。Search 晚到/重复重投必须复用第一次实际发出的同一 bytes，UUID不重生。本次选原固定 ID 逐字节回放：在共享索引/图先证实这些源 ID 全部为空，随后串行独占；发现已有数据立即失败，不能覆盖。PG/Mongo使用每测唯一隔离schema/collection。只清理通过空状态门禁后由该测试拥有的 ID。

完成等待须保留每步可观测条件：成功看实际ES/图结果；空/失败看既有独有日志marker及依赖调用结束；读取probe队列不代表消费者完成。保留相邻索引/图完整相等和调用数，避免空状态条件在投递前就成立。AMQP元数据比较证明输入转送，生产者输出一致性仍由既有原publisher单测/新v6E2E验证。

## 文件/并发边界

- v6 直接从 `tests/e2e/test_v5_pipeline_e2e.py` 导入 `ES, await_graph, await_state, check_messages`。这四个helper及其依赖 `assert_snapshot/assert_chunks/normalize_graph/index_state` 不改签名、不改比较规则；只更换历史驱动层，或新增独立历史 replay support。`tests/support/v3_pipeline.py` / `v5_pipeline.py` 也保持原字节，v6正在复用。
- 用真实 RabbitMQ/consumer/reader/chunker/embedding/index/graph，不能绕过 consumer 直接调用 orchestrator 或以fake图冒充集成。v3/v4可禁本来无输入的KG连接，但不加生产降级模式。
- 专用 vhost/PG schema/Mongo；ES只清理本次映射ID。v5真实图与 root v6 E2E 串行，因为图删除有全局孤儿清理，不能仅凭不同文档ID认定安全并发。
- 既有 HTTP 请求/响应比较不静默删除：记录由 v6 default/no-review35步与 B 的新版 HTTP/旧输入回放承接；旧原golden继续immutable且归档历史来源清楚。不能称历史HTTP合同仍符合v6。

## 建议落地顺序

主任务已批准本映射及三个历史测试驱动所有权；实施先对旧 v3 HTTP 驱动取得真实 RED，再新增测试侧 seed/replay support、适配三个历史驱动入口；完整保留旧 fixture hash 与下游状态比较。新 v6 两配置联合回归由主任务另行执行。

实施结果另记录于本文件末尾，实际执行前不宣称 GREEN。关联：[v6 文档流程](document-flow-mapping.md)、[v6 三管线验证](pipeline-verification-mapping.md)。

## 实施与实际验证（2026-12-02）

新增 `tests/support/v6_historical_pipeline.py`；三个旧 E2E 仅测试入口切换为历史消息回放，并清除因此不再使用的 imports。v5 既有11个非入口函数的逐源片段 SHA256 相同；没有改通用比较、schema、production或旧fixture。记录见 `.local/v6-historical-v5-helper-freeze.json`。

实现选择原固定ID：先对 ES/图逐个ID核空，任一已有数据立即拒绝，核空成功后才获得这些ID的清理权；实际投原AMQP bytes（v4/v5 base64+SHA校验，v3原JSON字符串）。PG/Mongo每测唯一schema/collection，每步种完整原快照。测试侧 handler registrar 包裹真实 consumer 回调，只观察完成与异常，不替代 Rabbit 的 ack/nack；完成后全量比较双库和零journal，成功/空内容/失败都不会仅凭“probe读到消息”提前通过。Mongo原日期按现连接的UTC aware codec解码，保留毫秒和值，无日期字符串化放宽。

| 实际执行 | 结果 | 证据 |
| --- | --- | --- |
| 原 v3 HTTP 驱动、当前v6生产 | 1 failed / 7.70s；publish进入审核，原预期RAG消息缺失 | `.local/v6-historical-v3-red.log` |
| 新 v3/v4 历史真实消费回放 | 2 passed / 0 skip / 10.15s | `.local/v6-historical-v34-green-002.log` |
| 新 v5 历史真实三管线及原 provenance | 2 passed / 0 skip / 11.96s | `.local/v6-historical-v5-green-001.log` |

首轮新驱动在 Mongo 预期 naive datetime 与实际 UTC aware 的测试端比较失败，已修预期 decoder；原记录不变，不计为生产偏差。4个owned测试Python文件的Ruff/format通过；新helper三个历史fixture SHA/source/步数门禁及全部39条原消息bytes解码检查通过（v3 5 + v4 14 + v5 20 = 39条；按各版完整步序检查，非去重计数）。C四生产冻结hash未变。旧三个JSON逐bytes等当前已提交HEAD。这里仅报告上述两次GREEN，不把它们相加伪称一次联合整套结果，也不宣称最终CI或v6新HTTP已验收。

## 旧 CRUD 双库生命周期的合法发布入口（2026-12-02，先于测试衔接）

根完整001中 `tests/e2e/test_document_lifecycle.py` 仍以草稿
`PATCH {"content":"","status":1}` 当作发布，实际v6按源返回400。
这与 [原v6重采009](../../../tests/fixtures/contracts/v6/http/regression/009_patch_publish.json)
的草稿PATCH Published拒绝一致，不是生产实现待修问题。

仅此测试设置原支持的精确字符串 `DOCUMENT_REQUIRE_APPROVAL='false'`，把最后一次正文编辑改为
`PATCH {"content":""}`（保持Mongo版本从2增加到3），再通过合法 `PUT /documents/:id/publish`
发布。依据 [原v6免审完整链路](../../../tests/fixtures/contracts/v6/pipeline/no-review.json)：
`republish` 从Draft经PUT转Published；`publish-empty`保留空正文、wordCount0、Mongo版本3并生成publishTime。
不全局关审、不使用生产legacy模式；默认提审/批准由既有v6两模式E2E承接。

保留旧测试所有createBy/updateBy大整数、详情/list、每次Mongo版本、空正文wordCount0、UTC发布时间、
删除响应ID、GET/二次DELETE404、list total0、Mongo正文/版本3/deleted/ObjectId关联及SQL软删除/word_count断言。
新增PUT响应200与空正文/wordCount0检查；生产和旧golden不变，不skip。只复跑该项真实隔离PG/Mongo，
实际限定回放 **1 passed / 0 skip / 5.22秒**，日志 `.local/v6-lifecycle-green-001.log`；
Ruff格式/check通过，AST核对所有原assert均保留（只新增PUT响应检查），源空发布wordCount0/Mongo版本3
另做纯JSON核对，审计 `.local/v6-lifecycle-fix-audit.json`。此修正只涉及本测试与本节映射，已冻结交独审；
不把单项通过写成完整001已通过，完整002由根统一执行。


## 历史回放的保留索引观测边界（2026-12-02，先于 helper 修正）

当前实际历史入口 `tests/support/v6_historical_pipeline.py:replay_steps` 仍在无消息时比较完整
`state == previous[identity]`，并在 `publish-empty` 比较完整 chunks。它们包含 term 查询返回的
hit 顶层 `_score`；旧 v4/v5 文件中保留的 HTTP replay 函数已不是这三个历史测试的执行入口。

[三管线观测边界](pipeline-verification-mapping.md)已有独立私有 ES 索引 probe：
`.local/v6-retention-score-probe-001.json`，SHA256
`5bbb24fac77f48edfccfc2681515d2a9aa6c590ef13caa7cf5799b79594181e9`。
目标 stored 的全部 `_source`、`_version`、`_seq_no`、`_primary_term` 不变，search hit 仅顶层
`_score` 从 0.2876821 变为 4.2096553。对同一真实观测，离线从当前历史 driver AST 提取上述
两条原 assert 执行，得到 **2 failed / 0 skip / 0.55 秒**，日志
`.local/v6-historical-score-red.log`；没有访问数据库、ES、MQ 或图。
这是历史比较器误拒绝的确定性证据，不是恢复了 full002 被截断的实际差异；原 v6 相邻记录
中评分恰好相同、full003 中历史测试是否通过，都不能证明该查询评分是存储不变量。

拟在 full003 结束并获实现许可后，仅由历史 driver 局部只读复用当前
`tests/e2e/test_v6_pipeline_e2e.py:stored_index_state`：比较时只排除每个 hit **顶层** `_score`，
不改此公共函数所在文件、不复制或移动算法、不改变采样 query。原 raw state、原消息及 golden
仍完整保留评分；`_source` 内任何同名字段也不得被递归删除。

仍严格保留所有其他 hit 字段（含 `_index`、`_id`）、全部业务 `_source`、ID、时间、embedding、
无消息 Search document 的全文/`indexedAt`/实际版本、Graph 全量属性相等；empty 只保持原先应
保留的 chunks/Graph，不错误要求正常更新的 Search snapshot/version 不变。原 **39 消息、40 步**
（v3 5/12、v4 14/14、v5 20/14）、原 bytes/UUID/headers、真实消费者完成等待、PG/Mongo 全量
未反写、模型调用数与完整 chat 请求、晚到/重复 Search bytes 均不放宽。

实施后保留同一离线 2 RED 的后续 GREEN 机器证据，已有 12 项观测边界单测继续保护投影，
不新增只镜像调用表达式的形式测试。经根协调数据面空闲后，仅运行历史三个 E2E 入口联合
四项（3 个真实消费场景及原 v5 provenance），实际结果另记；本节落盘时 helper 未改、后续
GREEN/联合验证均未运行。原 v5 通用 helpers、生产、recipe 和旧 fixture 不改。

CLI002 的 143 路径指纹清单不含历史 support helper/本映射；上述最小方案不改现有 CLI 比较器
文件。根将在实施后逐路径精确核验 digest，再判断 CLI002 的既有有效性，不能仅凭数量或本节
声明替代核验。最终 exact-head CI 仍须完整覆盖修改后的历史 driver。


### 历史 helper 观测边界实际收口（2026-12-02）

上文是先行映射。根 full003 已在本次纯测试 helper 修改**之前**完成：2964 passed / 0 skip /
93.49% / 984.76秒；不能把这次完整运行说成已经使用下面的新历史比较。根在 full003 exit0 后
授权本限定实施，仅改 `tests/support/v6_historical_pipeline.py` 两条保留比较，函数体内只读导入
既有 `stored_index_state`。原 raw state/previous 没有改写，除 hit 顶层 `_score` 外全部比较保留；
没有修改生产、旧三个 test 入口、v5 helpers、CLI143成员、原recipe或golden，也未新增镜像调用的测试。

同一离线诊断测试通过 AST 识别实际历史 driver 的这两条断言（修改前后相同选择规则与真实probe
数据），许可后再次确认 **2 failed / 5.17秒**，最小修正后 **2 passed / 3.83秒**。机器日志为
`.local/v6-historical-score-red-002.log` 与 `.local/v6-historical-score-green-001.log`；测试仅在.local，
正式既有12项投影边界oracle不改。

经协调独占 Python 图/ES 的短窗口，以 `NO_PROXY=127.0.0.1,localhost,::1`、独立basetemp运行
三个历史 E2E 文件联合：**4 passed / 0 skip / 10.43秒，exit0**（三真实消费场景加原v5 provenance）。
日志/JUnit为 `.local/v6-historical-retention-real-001.log` / `.xml`，基线目录
`.local/pytest-v6-historical-retention-real-001`。固定原40步/39消息、原消息bytes与全部原hash门禁
通过，原真实消费/模型/ES/Graph/双库断言均继续运行，未只做离线投影代替集成。完成后已释放服务。

实施前后逐路径重算 CLI002 startup-source 的143个文件SHA，全部仍匹配；旧v5文件也在其中，
所以本修正没有改变它的比较器指纹。最终冻结审计为 `.local/v6-historical-retention-final-audit.json`，
供根再独立核验并决定CLI证据保留。此次没有重跑完整套件，不把分开的full003与本次限定GREEN冒称
一次相同测试代码的完整执行；最终 exact-head CI 仍须覆盖新历史 helper。
