# v7 actor/reviewer 实施记录

2026-12-02；范围为 [actor映射](actor-mapping.md) 与 [共享接口](interface-mapping.md) 的文档/上传actor及审核身份传递。先行映射head `48c65e96cc4fa5eb9b26eaab790d853156e57cf5`；固定原 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`。**本范围生产冻结，最终限定239通过/0skip；独审闭环与整版验收由root另记。**

这是移植不是重写，不许顺便优化；先映射再代码；不确定先查固定原项目。

## 原证据与边界

[actor原归档](../../../tests/fixtures/contracts/v7/actor/README.md) 保留69个真实TypeORM/PostgreSQL/Mongoose/Mongo服务观察与8个direct DocumentController转发观察。Node22.23.2、原锁、68source/181compiled、关键Git blob/SDK/3recipe hash、每例before/result/after/SQL/trace/log均绑定。新原库 `knowledge_hub_legacy_v7_actor_002`、worker37保留；publisher/parser/S3为受控端口，不冒充授权HTTP或实际broker/模型/对象存储。

001采集器误判txt/错误supportedList形状，7upload无效；该raw/DB保留.local，不入golden。修recipe后统一Ruff485/check/mypy193再通过，新_002完整真实重采，不手改原期望。原002之后3actor recipe冻结。8Controller转发对照由HTTP专题负责；不能用本范围直接调用替代JWT/角色/DTO证明。

## 实现路径

| 需求/触发 | 最小入口与行为 | 存储/副作用边界 |
| --- | --- | --- |
| create actor | `documents.service.create_document(...,actor=None)`；author_id与create_by独立nullish fallback，update_by跟create_by | 原状态拒绝先于ID/Mongo；正文/PG/create补偿沿已接受v1，成功才走原publisher |
| PATCH actor | `update_document(...,actor=None)`；仅update_by未提供时且actor ID JS truthy才fallback，显式null/空串保留 | Pending/title/content规则、正文provided_fields、metadata-only postread、journal/CAS/失败恢复不新增分支 |
| upload actor | `ingestion.service.upload_and_create_document(...,actor=None)`逐层透传 | parser→S3→create顺序、错误和上传对象留存不改；身份不是parser/S3职责 |
| reviewer省参/null | `ReviewService.approve/reject` 默认 `UNDEFINED`；null清空、空name保留，不补旧审核员 | 先review save，再document read/save，approve再Mongo/safePublisher；部分提交不补偿 |
| reviewer undefined保存列 | `ReviewStore.save_review(...,provided_fields=None)`；显式mask只排除未定义reviewer列 | 保留既有fresh reload/diff；UPDATE与缺行INSERT均省略列，保护原两个并发样本；不增加SQL/锁/事务/日志 |

普通AuthUser六字段由identity模块提供；actor不是所有权过滤，publish/archive/save-draft/submit/delete/worker/recovery不加actor。B路由只从request当前身份传递，不信任review body身份字段。

## RED与限定验证（阶段记录）

- 新原驱动unit51：有效RED002为45失败/6通过；最小实现后51通过/1.62秒。001另含测试构造器/条件表达式问题，保留但不冒充完整有效RED。
- 初次真实69回放001为21通过/48失败，多数为测试UTC/字符串ID投影问题；另真实发现数值actor0送asyncpg text bind提前失败。先补映射再按原pg数值规则适配；69回放002为69通过/41.74秒（仅pytestcache写权限warning）。
- 旧reviewservice新51联合93通过/1.94秒；旧integration/interleavings70首次28失败/42通过，28均仅v7移除审核员默认名。按映射§7.2仅深拷贝已保存review且原输入省略/null的单列期望；原fixture、SQL调用顺序、其余存储/时间/log/rawBSON均保留。
- 增强完整result及缺行INSERT两条后，联合新/旧review和既有v6恢复为235通过/1失败/81.07秒；唯一失败发现数值actor0 **原返回仍是number0、PG读回为string0**，服务级提前转字符串不能作为最终适配。随后先补映射、根窄授权`documents/storage_models.py::_bigint`按原pg数值绑定；业务实体/首次response/publisher保留raw值，完整create0单项通过/2.86秒。
- 独审I1发现truthy Number actor的PATCH边界；先正式补采[Number原2R](../../../tests/fixtures/contracts/v7/actor/number/README.md)，全Ruff537/check/mypy216后真实新001，原69不改。原1成功/raw number+PG string，1.5进入PG才22P02。正式2有效RED/3.68秒→仅transform完成DTO metadata后注入raw actor、provided_fields加audit→2GREEN/2.44秒。通用_text/command/shared BIGINT helper不放宽，不声称所有宽值穷尽。

## 最终限定结果与复现

真实命令（PowerShell，仅专用合成服务；NO_PROXY避免宿主代理）：

```powershell
$env:KH_RUN_STORAGE_DB_TESTS='1'
$env:NO_PROXY='127.0.0.1,localhost'
.venv/Scripts/python.exe -m pytest tests/unit/test_v7_actor.py tests/unit/reviews/test_v6_review_service.py tests/integration/documents/test_v7_actor_storage.py tests/integration/reviews/test_v6_review_service_storage.py tests/integration/reviews/test_v6_review_interleavings.py tests/integration/documents/test_v6_document_recovery.py -q --override-ini addopts= -p no:cacheprovider --basetemp=.local/v7-actor-final-temp-002
```

实际**239 passed / 0 skipped / 95.12秒**，日志`.local/v7-actor-final-002.log`：新52unit（含两组provenance门禁）+69原双库回放+2缺行INSERT SDK补充+2Number原R回放，旧review42unit/70真实持久化及并发、既有v6恢复2。数据库case使用全新schema/Mongo集合，finally只清理自有资源；不写共享图/ES或原库。

新69对完整result、PG/document/review所有列与Mongo正文/version/summary/时间作对照；动态时间有真实调用窗口，静态PG时间保持原值。source与Python两种业务数值类型不合并。两个source reviewer并发样本保留外部新值；缺行INSERT另基于TypeORM已证重插/undefined省列组合规则验证，不冒称新的原运行。失败检查400/404消息与PG22P02阶段；review先写后doc/Mongo失败仍保留。create tombstone/PG失败正文恢复按已接受v1显式断言，其他Mongo业务字段不泛化排除。

B另以[8Controller转发回归](../../../tests/unit/identity/test_v7_review_controller.py)逐项对原8参数观察，联合旧DTO133+provenance共142通过/1.18秒；这是路由直接调用，不冒称授权HTTP。真实授权HTTP/guard/DTO与三管线由对应专题记录。

独立reviewer随后复核原Number2/source/hash、原69未变及全部6生产，独立125 passed / 0skip / 57.18秒（52unit+73真实PG/Mongo），生产SHA前后一致；原I1已关闭，C0/I0/M0。报告`.local/v7-actor-independent-review.md`；这与实施者239限定运行是两次不同验证，不相加冒充整版通过。

静态：当前6个生产文件Ruff format/check和strict mypy通过；原3actor recipe未变，另新增Number recipe已Node check，两个采证阶段全仓静态门禁实际记录分别为485/193与537/216（不把采证前静态数当最终全版数）。本scope未执行全套、未提交Git、未改旧golden或共享图/ES数据；整版门禁和独审由root单独记录。旧235/1失败与所有原采集失败均保留，不冒充最终239运行。

## 历史五文件的身份上下文衔接（不改生产）

先追加actor映射第8节后，C仅修改旧privacy、v3/v4 publish integration、document/upload lifecycle五文件及独有`tests/support/v7_storage_identity.py`。原四个代表请求先实际4RED（v7新增guard使其401）；随后为PG/publish/E2E核已迁移的真实三张身份表、真实seed reviewer，实际HTTP login再用真实JWT与PostgresIdentityStore走guard。隐私测试保留原无DB显式store边界，使用已有UnitIdentityStore和实际token verifier，不注入request actor或覆写guard。

首次登录helper误用了`user`键，实际schema/原HTTP为`userInfo`；该测试setup失败保留，不报为生产差异。修正后五文件首次联合109通过/2失败/125.23秒：仅测试把原两个400 PATCH也投影成写audit；按原policy-before-audit与保存成功条件窄修，两个400继续保留原审计字段，两个200才引入reviewer。此次源/生产/golden/消息字节均未修改。

断言AST审计：privacy原6/6、v4原15/15、document原17/17全部保留，document新增actor两条；publish原40条中39条AST原样，唯一trace左侧先严格验证用户/角色两条SELECT及绑定reviewer参数，再逐条比原完整业务SQL/commit/Mongo/publisher序列，不泛忽略SELECT；upload原41条中40条原样，唯一detail期望仅按原nullish fallback投影三个audit列，仍逐字段严格比较。文件`.local/v7-prior-http-assert-audit.json`保留替换的完整AST。所有文件hash/解析正文/UTF16/object MIME与留存/双库count/version/删除/journal原断言仍在。

上述窄修后，在root建议只复核受影响项之前已启动的五文件联合002随后正常完成：**111 passed / 0skip / 99.29秒**，日志`.local/v7-prior-http-final-002.log`，独立basetemp002、NO_PROXY及两个真实存储开关。实际包含全部五文件；不是用首轮109通过加修后2项推算。六测试/helper文件Ruff format/check通过，无后续重复或扩大验证；完整七开关门禁另由root负责。源与六个冻结actor生产SHA另核不变，待独审后与整版记录关联。
