# v6 审核持久化实施记录

2026-12-01实施记录，2026-12-02同步状态：审核数据/用例限定范围完成并冻结，**独立实现审查及BIGINT限定修正复核已关闭，整版门禁未据此宣称通过**。先行映射提交 `0d7de5731011666a83a9fb8db8ff0a1a6455cf40`；固定原版 `95917a30f695cb8df97e1f7f0060aeba033b50ab`。这是移植不是重写，不顺便优化；先映射再代码，不确定先查固定原版。

## 原证据先行

已直接运行固定原版 DocumentReviewService，以真实 TypeORM/PostgreSQL、Mongoose/Mongo采集81顺序+3并发场景。证据与复现方式见[原记录](../../../tests/fixtures/contracts/v6/reviews/README.md)。正式原记录绑定完整52源/133编译、锁、两个collector及关键依赖hash，未用旧v5编译冒充。

逐方法SQL/独立commit、NULL默认与回读、原错误/状态优先级、rawID、rawBSON正文、条件COUNT、孤儿/多pending、两路并发决定均实际观测。真实PG trigger区分reject状态3的第二save失败与状态0的no-op save成功；后者确实不发UPDATE，不能把未触发故障当通过。

首次001仅collector读取TypeORM package元数据失败，无业务原记录；002初版原记录保留在.local；003补齐实际UPDATE故障/无变更控制和越界空页，并添加关键SQL/持久行断言后归档。每次新输出目录，未覆盖原始记录。

另以固定原TypeORM追加4项save补证：no-op不UPDATE、整快照覆盖并发字段、read后删除触发重插、部分新实体遇同ID只更新已赋值字段。补证单独recipe/manifest/output，未改81+3原记录。它们用于保存边界，没有增加冲突合并、业务重试或CAS。

这些是direct service及受控边界记录，不宣称HTTP或真实MQ全链路通过；B/root分别负责。原库为独立`knowledge_hub_legacy_v6_review`，先查不存在才创建并加明确owner comment；collector再次核库名/owner后才清理自己的表/集合。未动主HTTP库或既有样本；只使用合成资料。

## 实现与职责

| 文件 | 完成的职责与边界 |
| --- | --- |
| `modules/reviews/models.py` | 9字段ReviewRecord、ReviewTaskQuery/Page及七方法ReviewStore Protocol；raw smallint/未知status字符串不新增枚举约束 |
| `modules/reviews/storage_models.py` | ReviewRow原9列、PK与2非唯一索引；TIMESTAMP无时区，读取按原Node毫秒精度；不加FK、CHECK或唯一pending |
| `modules/reviews/store.py` | PostgresReviewStore复用app PG资源；PG自身处理文本BIGINT，整实体reload/diff及独立save，无变更无UPDATE；items先查，再按原lazyCount决定COUNT；未加锁/事务串联/重试 |
| `modules/reviews/service.py` | submit/approve/reject和四查询；组合documents三个公开metadata端口、共享IDs/Clock及publisher；review先保存，doc其次，approve再raw Mongo与MQ；reject先trim、无正文读取/消息 |
| `modules/reviews/errors.py` | ReviewNotFound原404文案与ReviewNotAllowed原400文案；文档缺失沿DocumentNotFound，根负责HTTP映射 |

submit的普通MQ错误只记录警告，review/doc已提交；approve同理。PG或Mongo错误仍传播。单独审批不校验doc必须3，reject不按beforeStatus回滚，也不清原publishTime。`CancelledError`作为Python资源适配继续传播，不被普通MQ异常捕获成成功；已经提交的行不补偿。

根确认的具体FQN为`reviews.models.ReviewStore`协议、`reviews.store.PostgresReviewStore(postgres)`、`reviews.service.ReviewService(*, store, documents, publisher, ids, clock)`。HTTP/factory可显式注入store，不因fake文档store暗建数据库。`node_utf8_string`由根移至core.text、旧路径显式重导出，算法不变；review写值复用它且不依赖documents私有存储表。

审批createdAt仍DB默认；approve的reviewedAt/publishTime使用两次Clock并按Node毫秒精度保存。新review没有journal、pending fence、恢复扫描、跨save事务或Outbox。既有documents CRUD恢复由C/root保留，本scope没有改写它。

## 验证证据

- 服务初轮：41项真实行为断言RED（尚未实现）→41GREEN，日志`.local/v6-review-red-001.log`、`.local/v6-review-green-001.log`。
- 仓储初轮：29项真实PG RED（尚未实现）→29GREEN，使用根正式0002迁移与独立schema；原始日志`.local/v6-review-store-red-001.log`、`.local/v6-review-store-green-001.log`。首GREEN出现pytest缓存ACL警告，测试通过；最终运行关闭共享cacheprovider。
- 原写入回放：63真实PG/Mongo场景通过，逐项核结果/业务错误或原PG错误码、SQL操作类型与表顺序、MQ参数/日志、Mongo不变和失败残留。日志`.local/v6-review-replay-001.log`，24.72秒。
- 最终限定集：**142 passed / 0 skipped / 38.87秒，五个自有生产文件覆盖95.65%**，`.local/v6-review-final-001.log`。包括42服务单元、1字节provenance、29PG仓储、63双库回放、3并发和4save补证。使用独立`.local/.coverage-v6-review-001`与fresh basetemp。
- 原版输出从未被归一化重写。比较层只注入原生成ID/应用Clock，另对新DB createdAt/updatedAt先断言实际请求时间窗，再比较相应动态字段；其余字段、旧时刻、正文及关联逐项比较。并发胜者由源无锁调度决定，测试保留两调用均成功/重复pending/消息数，不虚构唯一确定胜者。

最终限定命令如下；不包含B的HTTP/schema或C的文档流程测试，也不代替整版门禁：

```powershell
$env:KH_RUN_STORAGE_DB_TESTS='1'
$env:COVERAGE_FILE='.local/.coverage-v6-review-001'
.venv/Scripts/python.exe -m pytest tests/unit/reviews/test_v6_review_service.py tests/unit/reviews/test_v6_review_evidence.py tests/integration/reviews/test_v6_review_store.py tests/integration/reviews/test_v6_review_service_storage.py tests/integration/reviews/test_v6_review_interleavings.py -q -p no:cacheprovider --cov=knowledge_hub.modules.reviews.models --cov=knowledge_hub.modules.reviews.storage_models --cov=knowledge_hub.modules.reviews.store --cov=knowledge_hub.modules.reviews.service --cov=knowledge_hub.modules.reviews.errors --cov-report=term-missing --basetemp .local/pytest-v6-review-final-001
```

静态门禁为自有五生产文件strict mypy与自有脚本/测试Ruff；Node collector语法、recipe/output/DDL字节绑定另查。TypeORM归因沿现有固定0.3.27 MIT notice，store添加来源头，根同步总许可映射，不新增/改动许可原文。

## 范围外与待完成

HTTP原采证/DTO/路由由B、documents状态与CRUD接点由C、config/app/迁移/完整E2E与CLI/全套/CI由root负责。审核范围独立审查已关闭，见[验收记录](acceptance.md)；这里的完成只覆盖审核数据和用例，不宣称最终CI或PR合并已经完成。不增加原版不存在的身份验证、唯一待审、自动恢复或补偿。

## 独立 HTTP 回放发现的 BIGINT 通用计划差异

B 的完整原 HTTP 回放发现 `GET /documents/a%2Fb/reviews/current` 在已有查询预热后，
Python 返回空 200，固定原版仍 500。真实诊断确认 asyncpg 预备语句从 custom 5 切换为
generic plan 后，空 pending 索引扫描可跳过 WHERE 中的文本 BIGINT cast；旧独立空库
URI 观察只覆盖 custom plan，不能据此关闭问题。

先追加[映射第8节](review-persistence-mapping.md)，再以固定原 TypeORM/PG 采集 80
真实读观测和 7 次 UPDATE 前由其他连接删除的观测，归档 `bigint.json` 与独立 manifest。
原 BIGINT 参数即使零行 UPDATE 仍校验，非法语法 `22P02`、越界 `22003`、NUL `22021`，
孤立 UTF16 先变替换字符再报 PG 错误。原其他证据及其配方 bytes 不变。

最小生产修正只在 `reviews/store.py`：ID 读查询使用一行参数锚点 LEFT JOIN，并投影参数
让 PG 在空实体时仍求值；UPDATE 用数据修改 CTE 加同参数外层投影。两者都保留一次 SQL
执行，不禁用预备语句，不改共享 bigint helper/连接 codec，不增加业务事务或重试。
读出的空实体仍映射 None/空历史；COUNT/分页无外部 ID 参数，保持原查询。ID 文本复用
既有 `node_utf8_string`。原 63 项双库回放仍逐次核 SQL 操作顺序，比较器明确把该 CTE
识别为单次逻辑 UPDATE；没有宣称改写后的 SQL bytes 等于 TypeORM 原文。

有效回归 `.local/v6-review-bigint-red-003.log` 为 **8 failed / 4 passed**，修复后新 12 项
通过；首次 RED 的三条 trace 长度失败来自采集器别名，修正采集器后重新原采证再得到有效
RED，未算作行为缺陷。完整限定审核 scope（原142+新12）最终 **154 passed / 0 skipped /
49.90秒 / 96.41%**，日志 `.local/v6-review-bigint-final-001.log`，独立 coverage 为
`.local/.coverage-v6-review-bigint-final-001`。新增测试对照全部87原观测的结果/PG码/原文案，
并核 current 实际发生 custom 5 → generic，查询仍单次；UPDATE 预热后保留原并发删除结果。

该轮生产/测试再次冻结后，B已完成完整HTTP回放，根限定独审已关闭BIGINT差异，见[验收记录](acceptance.md)；这些仍不代表整版门禁通过。

## 2026-12-02 采集器类型门禁与真实重采

全仓 strict mypy 发现原 Python wrapper 的 `verify()` 将 `json.loads` 的 Any 直接返回。此前自有 mypy 只检查五生产文件，不能把该遗漏归因于 uv sync。最小修正是 `return cast(dict[str, object], manifest)`，不改运行值/验证或 CJS 原采集逻辑。修正前完整保留两旧 recipe、capture-003 全目录及旧公开候选到 `.local/v6-review-pre-typecheck/`，`audit.json` 逐文件记录 bytes/hash。

Ruff 单配方通过后，全仓 `mypy src scripts migrations tests/contract/comparison.py` **186文件通过**（`.local/v6-review-typecheck-full.log`）。随后真实运行新 wrapper 产生 `.local/v6-review-capture-004` 的81顺序+3并发，配方列表与003一致；新 `direct.json` / 自动生成manifest替换尚未提交候选，原DDL、4save和BIGINT原证据及其配方不改。新原输出SHA256 `d530f9ba0d33b94c1161789620e5e5115d1e029ddef0283028c6da5a009da341`，新recipe `64071dd0ffb9f658758640872536657b55cbfd1af1ac582717de53241131299b`。旧原记录与旧hash完整保留，不把旧输出重新标成新recipe来源。

新004原记录替换后，审核限定回放再次 **154 passed / 0 skipped / 40.16秒**（`.local/v6-review-typecheck-004.log`，本轮未采新coverage）。生产五文件指纹仍等于BIGINT冻结，未因类型修正变动。
