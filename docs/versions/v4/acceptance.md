# v4 验收记录

- 日期：2026-12-01；状态：**merged；最终资料head的Linux CI通过，PR8合并，Issue7关闭，main/v4远端同树**。
- Python分支v4；实现提交`9b143d22000c30878d2e4dcaf30d94baf8ce3b16`已推送，
  先行映射`d355729`先于代码。最后资料提交不改变该实现，实际HEAD以Git为准。
- 固定原版：NestJS `3199525bd11e7ea78de1c20217bb0b2ebab44420`；Python 起点 main
  `27015aee8abe612167c65cebffcf260f486ad078`。
- 范围：[规格](spec.md)、[总映射](source-mapping.md)、[发布/MQ映射](publish-mq-mapping.md)、
  [Search映射](search-mapping.md)、[契约](../../contracts/v4.md)、
  [实施计划](../../superpowers/plans/2026-12-01-v4.md)、[学习讲义](implementation-flow-report.md)。
- 原则：**移植不是重写，不顺便优化；先映射再代码；不确定先查原版。**

## 需求→入口→副作用→失败→响应→证据

| 需求 | 入口、实现与副作用 | 失败、恢复和响应 | 原证据与实际验证 | 当前结果 |
| --- | --- | --- | --- | --- |
| R4.1 发布双管线 | PUT publish→documents service/store→publisher；沿前版PG保存、Mongo读取后传saved Document与raw content，同时启动RAG/Search，两独立UUID | Mongo错误在投递catch外，已提交PG不回滚；投递false/异常不撤销发布；Promise.all式首错不取消兄弟；HTTP成功不等待索引 | [原direct](../../../tests/fixtures/contracts/v4/publish/direct.json)47值+4屏障；[原HTTP](../../../tests/fixtures/contracts/v4/publish/http.json)55操作/88消息；[发布scope](publication-implementation.md)最终253通过/0skip/58.78秒 | 独立复审135项通过，C0/I0/M0 |
| R4.2 Search快照 | publisher_snapshot：原值预览→固定15字段→日期调用→MQ BSON/JSON转换；正文UTF16前1000单元 | null/undefined、JS真值、非字符串length与substring、BSON日期分阶段；Search构造失败允许已启动RAG继续；不先套HTTP转换 | 原direct与[18组length补证](../../../tests/fixtures/contracts/v4/publish/length.json)；length补证11 RED后71 GREEN，已含在253项；三模块累计scope覆盖92.45% | 独立原值/并发/length重采与归档一致；C0/I0/M0 |
| R4.3 删除两索引 | DELETE→原store.soft_delete成功→after_unpublish；原请求ID分别进入DELETE_BY_DOC_IDS与Search DELETE；前者按document_id删所有块，后者按ES _id删一条 | 存储失败不进新hook；投递失败不撤销删除；既有v1恢复保留，扫描不发新消息；正常返回{id,deleted:true} | 原HTTP含前导0请求ID、重复404、Mongo失败/缺失；旧发布/删除/恢复57项阶段GREEN；[14步闭环](../../../tests/fixtures/contracts/v4/pipeline/end-to-end.json)覆盖删除及旧INDEX恢复 | 原及限定回放和完整1897项回归通过 |
| R4.4 双队列与消费 | 一个Rabbit channel声明两组durable topic/queue四绑定；consumer先解码/JSON/日志，再调用orchestrator；RAG删除无reader/chunk/model | 正常return ack；向外抛错nack且requeue=false；Search普通delete错误通常ack，非字符串message/坏日志可nack；不加schema/QoS/DLQ | [58consumer](../../../tests/fixtures/contracts/v4/mq/consumer.json)、[99分发](../../../tests/fixtures/contracts/v4/orchestrator/original.json)+[7warn补证](../../../tests/fixtures/contracts/v4/orchestrator/warnings.json)、[真实broker13案](../../../tests/fixtures/contracts/v4/mq/broker.json)；[最终276联合](../../../scripts/legacy_v4/mq-implementation-report.md)通过/0skip/33.63秒，scope95.44% | 根独立173项通过；warn M1已关闭，C0/I0/M0 |
| R4.5 Search ES | SearchIndexService→ElasticsearchSearchIndex；独立client，health/exists/create；String内层ID/原spread/indexedAt→PUT完整替换+refresh；DELETE用外层ID | 普通init失败仅禁本client，构造失败外抛；写错外抛；删除按原message处理；空ID、URI、非字符串错误和产品校验均有探针 | [Search实施记录](search-implementation.md)、[原证据说明](../../../tests/fixtures/contracts/v4/search/README.md)：50 wire、3错误shape、5传输、2独立状态及8阶段真实ES；另3独审补证先RED后修复，原92+新4共96通过/0skip/15.94秒 | 三项移植差异已修复并独立关闭，C0/I0/M0 |
| R4.6 生命周期/前版能力 | PipelineRuntime构造Search并注入；双consumer先注册；两ES并发init后ready，close两ES→Rabbit→Embedding；既有CRUD/上传/恢复继续 | 两client独立降级；取消或单路失败释放已拥有资源；create/upload/PATCH含归档/GET不新增投递；没有新搜索API | [原Nest4场景](lifecycle-evidence.md)；作者11生命周期+2真实E2E GREEN，独立13/0skip/7.68秒及3故障探针PASS；[正式CLI002](cli-verification.md)在最终生产指纹上通过 | 生命周期及CLI独审通过；本地及最终Linux完整1897项通过，已合并 |

表中的通过数有交叉覆盖，不能求和当作全仓通过数。Task2与Task3作者最终限定记录已
冻结；发布、MQ、Search及生命周期独审均已完成，本地整版门禁通过。Python发布HTTP回放
的MQ边界为编码记录器；真实broker确认和整条链路由单独MQ/E2E验证，三者不混称。

## 环境与来源

当前实际检查在Windows / Python3.12.14；原Node22.23.2、pnpm12.5.1。原v4固定锁构建
完成，46源/112编译文件同时记录Git blob及实际导出字节，见
[source-build](../../../tests/fixtures/contracts/v4/lifecycle/source-build.json)。新增功能没有
引入业务DDL、环境键或新的外部服务；依赖版本仍以当前uv.lock为准。

共用的专用测试服务是PG55432、Mongo57017、RustFS59000、Rabbit55672/admin55673、
原ES59200与PythonES59201。原HTTP3105使用v4专属库/vhost；Python测试为随机schema、
Mongo collection、Rabbit vhost和独立文档ID。模型仅调用回环合成HTTP，不调用收费模型。
所有ES清理只限本轮拥有的ID，禁止删除共享kh_chunk/kh_document或已有运行卷。

证据位于`tests/fixtures/contracts/v4/{publish,mq,orchestrator,search,lifecycle,pipeline}`，
采集器在`scripts/legacy_v4/`；各manifest绑定source/compiled/recipe或输入输出hash。
实际源运行记录与Python比较结果分开，重采写新目录，不能覆盖原golden或用Python输出
生成预期。v3原HTTP/分块/模型/MQ/ES等证据保持原字节。

## 已执行限定验证

| 检查 | 实际结果 | 可复核证据 |
| --- | --- | --- |
| 原发布者与真实发布/删除HTTP采集 | direct47+4并发；HTTP55操作/88消息；另18组length | publish目录及3个采集器、对应manifest |
| 发布者length限定回放 | 71 passed；先有11项长度转换RED，已含在最终253项内 | `.local/v4-length-green-002.log` |
| 发布/删除HTTP回放 | 56 passed，包含原记录hash验证 | `.local/v4-http-replay-001.log`；作者已报告 |
| 既有发布/删除/恢复定向 | 57 passed，已含在最终253项内 | [发布实施记录](publication-implementation.md) |
| 发布/删除最终联合及覆盖 | 253 passed、0 skipped、58.78秒；修正coverage参数后追加71快测，累计三模块92.45%，不重复计数 | `.local/v4-publication-final-002.log`、`.local/v4-publication-coverage-003.log`；Ruff13/mypy18通过 |
| 发布/快照/删除独立审查 | 77单元+58真实双库，共135个不同用例通过/0skip；重采原47值+4并发+18length与归档一致；C0/I0/M0 | `.local/v4-publication-review.md`、`.local/v4-publication-review-db.log` |
| 双队列/编排/真实broker最终联合 | 276 passed、0 skipped、33.63秒；六生产模块scope覆盖95.44% | [MQ实施报告](../../../scripts/legacy_v4/mq-implementation-report.md)、`.local/v4-mq-coverage.json`；Ruff15/mypy7通过 |
| 双队列/编排独立审查 | 173 passed、0 skipped、2.27秒，含真实broker；直接warn M1已独立关闭，C0/I0/M0 | `.local/v4-mq-independent-review.md`、`.local/v4-mq-independent-review.log` |
| Search+旧ES作者联合 | 原92项通过后独审新增3差异；正式补证3 RED/1hash GREEN，修正后96 passed、0 skipped、15.94秒，限定coverage输出95.83% | [实施记录及命令](search-implementation.md)、`.local/v4-search-revision-final.log`；三项独立复核已关闭 |
| Search静态与source绑定 | Ruff10Python/13格式、strict mypy6生产+1support、Node采集脚本语法通过；新原3组与独审原记录byteexact | Search实施记录；原50组和既有补证不改，新增review-regressions另存 |
| 生命周期及新旧E2E作者运行 | 11生命周期；2真实E2E、7.31秒 | [生命周期记录](lifecycle-evidence.md)，`.local/v4-e2e-both-001.log` |
| 生命周期/E2E独立复跑 | 13 passed、0 skipped、7.68秒；3故障探针PASS；Ruff9/mypy3 | `.local/v4-lifecycle-review-tests.log`、`.local/v4-lifecycle-e2e-review.md` |
| 正式CLI修复后002 | stage=passed；14步原链路、19业务HTTP、16真实消息、3合成模型调用、7运维命令、正常关闭；121文件三阶段指纹一致 | [CLI记录](cli-verification.md)、`.local/v4-cli-20261201_074407_8a6230/`；最终独立审计已通过 |
| 全仓静态与锁 | Ruff350格式/check、strict mypy150、uv离线锁88包通过 | `.local/v4-static-001.log`；最终包/许可与Linux平台审计另行进行 |
| 完整001历史失败 | 1891 passed、2 failed、0 skipped、579.02秒；HTTP日志测试及100ms embedding诊断失败 | `.local/v4-full-001.log`；覆盖文件与限定Search共用过，不将其覆盖值用于验收 |
| HTTP日志测试修正 | 只解析HTTP logger的JSON记录，仍检查全部日志不泄露private body；fresh temp定向6项通过 | 根复核记录；生产日志行为未改 |
| Embedding诊断时间尺度修正 | timeout与header/body延迟统一×5，全部结果/wire/URL/retry断言不变；带独立coverage的限定56项通过/0skip/10.07秒，Ruff/格式通过 | `.local/v4-embedding-timeout-diagnosis.md`、`.local/v4-embedding-timeout-final.log`；生产600秒常量及原golden不变 |
| 两项测试修正独立复核 | C0/I0/M0；AST确认日志原9断言保留并新增1项，embedding原13断言完全相同；生产与原golden未改 | `.local/v4-final-test-fixes-review.md`；只读diff/AST/证据核验，没有另跑完整套件 |
| Search三项限定复审 | 独立原Node/Python三探针完整trace一致；新正式4项通过/0skip/0.77秒，三项均关闭，C0/I0/M0 | `.local/v4-search-fix-rereview.md`、`.local/v4-search-rereview-formal.log` |
| 最终完整002 | **1897 passed、0 skipped、0 failed，92.56%，560.56秒**；全部六个真实集成开关开启，独立coverage文件 | `.local/v4-full-002.log`、同名JUnit XML和summary JSON；覆盖原v1–v4全部单元/集成/契约/E2E |
| 源码与Windows平台包 | 0.4.0源码包1434文件、wheel152文件；113生产Python文件集合/字节无缺失，34原许可/NOTICE逐字节一致，RECORD全部匹配 | `.local/dist-v4-final-002/audit.json`最终重建核验通过；Linux平台由最终CI验证 |
| 交付审计 | 170暂存文件，105新证据/采集器Git blob与工作区原字节相同；旧v1–v3 fixture无修改，无.local/env/运行数据/study或密钥模式混入 | `.local/v4-staged-byte-audit.json`、`.local/v4-publication-scan.json`；三个普通文本文件仅Git标准LF转换 |

原publisher首轮51失败/1hash通过，Search首轮50失败/1hash通过及真实ES1失败均是实现前
行为RED。首次root联合运行曾因并行MQ常量未齐产生collection失败，不能当作业务RED；
接口齐备后才得到表中GREEN。Search补充错误/产品头偏差均另采原证据、RED后修正，未
放宽原路径/请求bytes/错误值断言。

发布scope联合首轮244通过/9失败是旧BSON测试漏传新增Search依赖，未进入业务；补上
遇调用即失败的测试端口后253通过，原输入和断言不变。该次coverage参数误用斜杠漏计
helper，随后正确参数追加快测得到三模块92.45%；没有把重复71项算入唯一测试数。

CLI002的121文件源码指纹为
`05ac3a2e4f774b2492bf68e4e851945bbda49b7cc82b0e915ba1b0974196d026`，启动/ready/结束清单
逐字节一致，覆盖Search三项修正后的生产实现；后续两个修改只属于测试。launcher退出码
仍为3，正常关闭由应用shutdown完成、进程/端口和资源记录证明，不写成exit0。

完整001的embedding失败表现为最终TimeoutError一致，但server只收到6条、原记录7条。
自然独立复跑及带trace/coverage各10轮均通过；受控首次连接前等待150ms足以重现7次
client尝试、6条wire和同一错误。它证明100ms诊断对调度敏感，**不能追溯或证明完整001
的唯一根因**。本次只扩大诊断尺度，保持3:1延迟/期限比；正式默认超时与原记录不变，
也不声称任意长系统停顿都能通过。完整002使用独立覆盖文件，最终1897项全部通过；
原失败日志与诊断记录继续保留，没有删除失败或放宽严格回放断言。

## 待完成的整版门禁

| 门禁 | 状态与要求 |
| --- | --- |
| Task2/Task3最终联合与独审 | 已冻结，作者253/276、独立135/173及各scope覆盖见上表；独审均C0/I0/M0，不替代全仓回归 |
| Search及CLI独立收口 | 已完成：Search三项均关闭，C0/I0/M0；CLI002独立核全部manifest/源码zip/消息与HTTP bytes/14步原数据库和ES比较通过；生命周期/E2E文档M1已关闭 |
| 全v1–v4真实集成与覆盖 | 完整002通过：1897/0skip/92.56%/560.56秒；001两失败及修正如实保留 |
| 全仓静态、依赖锁、许可与包 | Ruff350/strict mypy150/uv88通过；34第三方原许可、源码/Windows平台wheel、RECORD/生产源码完整性和敏感内容扫描通过；Linux平台由CI验证 |
| 正式CLI/README | 最终生产指纹上的CLI002及独审通过，含七个公开操作及运维、双索引/对象/关闭；README导航和当前实现范围已同步 |
| Linux CI | [实现CI46603339675](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46603339675)/job142489777798 **success**：1897 passed、0 skipped、93.24%、272.47秒；[最终资料CI46604702113](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46604702113)/job142494411302 **success**：1897 passed、0 skipped、93.23%、157.00秒 |
| PR合并/远端同步 | pending；CI和审查通过后经PR合并main，核对Issue关闭及远端main/v4，保留用户改动 |

整版待执行命令沿本版[计划](../../superpowers/plans/2026-12-01-v4.md)。运行时需明确开启
`KH_RUN_STORAGE_DB_TESTS`、`KH_RUN_LEGACY_DB_TESTS`、`KH_RUN_OBJECT_STORAGE_TESTS`、
`KH_RUN_MQ_TESTS`、`KH_RUN_VECTOR_ES_TESTS`、`KH_RUN_PIPELINE_TESTS` 等相关门禁，并使用
专用合成环境。未执行的命令不在此处伪装成通过记录。

## 差异、审查和限制

1. D041按固定源明确仅PUT publish/正常DELETE触发；没有搜索查询API、Outbox、持久任务、
   DLQ、自动重建、失败补偿或版本栅栏。晚到INDEX重新出现、部分消息失败后数据已提交
   都是保留行为。D039仍仅授权此前PDF跨页图片挂起修复。
2. v1恢复保留；新删除hook不在恢复扫描重发。发布仍保持前版PG先提交、Mongo后读与
   TypeORM快照语义。原delete-mongo-error为PG已删，Python既有v1恢复协议保留未删行；
   [原证据说明](../../../tests/fixtures/contracts/v4/publish/README.md)分别断言这一已接受
   差异与共同500/零新消息，不以v4覆盖v1恢复。RAG消费读库、Search消费快照，不加入
   状态过滤或快照同步事务。
3. Python取消/资源关闭适配沿已接受规则，不等同于所有原Nest异常退出行为；Search/Vector
   成功或降级仍按源独立。Search局部URL/错误适配修正的是移植偏差，未改变原业务结果。
4. 相互独立的实施者进行审查，修复者不自行关闭自己的问题。发布、MQ、Search、
   生命周期/E2E及最后两项测试修正均已收口，未关闭C/I/M为0。Search三项先由原Node/
   Python真实loopback证实，再补正式原证据、3 RED和最小实现；独立复跑原三trace及
   正式4项全部一致。修正仅恢复HEAD302、Location和caused_by数组的原SDK行为。
5. 本轮未证明远程模型质量、生产数据迁移、所有代理/TLS/DNS及操作系统故障调度。
   局部受控故障必须与完整真实链路分别看待；不把直接service调用当成broker ack证据。

## Linux实现验收

[CI46603339675](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46603339675)对应实现`9b143d22000c30878d2e4dcaf30d94baf8ce3b16`，
job142489777798所有步骤success。实际日志为 **1897 passed、0 skipped、93.24%、272.47秒**，
Linux/Python3.12.14。Ruff350格式/check、strict mypy150、uv88通过，0.4.0源码与
linux_x86_64 wheel构建成功，PG/Mongo/RustFS/Rabbit/ES真实服务和完整测试/清理通过。
本地原日志与摘要在`.local/v4-ci-implementation*`；这是云端实测，不沿用Windows数值。
最终资料head `4f4808e7d0b091f5230bc38a4969111a59b201b3` 的
[CI46604702113](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46604702113)
与job142494411302已全部14步success：**1897 passed、0 skipped、93.23%、157.00秒**。
Python3.12.14、Ruff350/mypy150/uv88、源码/Linux平台包、真实服务和清理通过。
原日志106316字节，SHA256 `03926f13c34fb6dff757a782098295e4554260364d1d8ff1410cd917642c1e80`，
本地`.local/v4-ci-final-summary.json`及对应job日志保留。CI使用PR合成checkout
`7df4679a9d36ce37353ae18508ca7b0ec59f9e3f`，与下方最终实际merge SHA分开记录。

## 集成状态

- [Issue7](https://github.com/ZKshun/knowledge-hub-fastapi/issues/7)已closed completed；
  [PR8](https://github.com/ZKshun/knowledge-hub-fastapi/pull/8)以`Closes #7`关联，已合并。
- 先行映射d355729、实现9b143d2与最终资料4f4808e均已推送；最终CI后执行PR merge。
- 用户已授权持续自主完成、逐版提交/PR/验收合并及远端同步，无需逐步征询。
- 实际merge/main `da60d315e888c7ba800b0b0fda9c9bcc1d051889`；远端v4保留
  `4f4808e7d0b091f5230bc38a4969111a59b201b3`；两树均为
  `40b058722065634f0a7154bb137d1cf556d6c90a`，远端与本地已核。
- 原main四文件用户改动与study恢复、AST/字节/20增1删/无暂存无冲突审计通过；
  stash f6b91ca4及所有备份保留。没有为相同生产树重复全套业务测试。
- v5已严格从上述新main创建，Issue9已建立，当前仅正式映射；不得将v4验证当作v5通过。
