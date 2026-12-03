# v9 验收记录

2026-12-03，执行者/root及三路实现/审查agent；状态 **accepted：实现整版验收通过；最终资料CI与PR集成按下述门禁继续**。

最新两模式原完整流程、Python完整链路回放及各自独审已完成。Windows完整suite001已结束，104项同源历史测试装配失败已窄修并完成限定复测，实现head的两次完整Linux CI及平台包均已通过；正式CLI002已通过；最终资料提交CI与PR集成仍待核验。Windows包002已按修正后的helper及CLI文档实际重建，内容门禁与独审C0/I0/M0。

- Python分支v9，实现HEAD/origin为`0c13dd5d90c6516caaeeb296cdaa5a24dec1a2e1`；先行映射94c793a早于代码。PR CI47042478874与push47042471954均success，各8076 passed/0 skipped；覆盖率分别94.30%和94.34%。
- 固定Nest源`64dedb2f442aed9d54b15da9877f34f38a256081`；起点main`752fe61f583a9c6fabea8e863a879b7ad53d1dfe`。
- [规格](spec.md)、[先行映射](source-mapping.md)、[契约](../../contracts/v9.md)、[实施计划](../../superpowers/plans/2026-12-02-v9.md)、[学习讲义](implementation-flow-report.md)、[正式CLI](cli-verification.md)。
- Windows、Python3.12、锁定依赖；PostgreSQL16.15与原隔离多存储服务。模型和SMTP仅回环合成。

## 需求与实现对照

| 需求 | 入口→实现→存储/失败→响应 | 证据与当前结果 |
| --- | --- | --- |
| R9.1 权限CRUD/查询/树 | permission_router→PermissionService→PostgresPermissionStore；原DTO、save返回、软删唯一冲突、计数次序与树过滤 | 原402服务观察及新HTTP回放通过；[权限映射](permission-storage-mapping.md)、[HTTP映射](http-mapping.md) |
| R9.2 角色/用户授权 | role_router直接委托服务内角色前查；user_router先经UserService前查，再进入权限服务→权限校验→DELETE→逐save；局部写入不补偿，返回原数组 | 真实触发器、重复生成PK、并发、FK及原HTTP通过 |
| R9.3 身份权限与guard | UserService五次查询→AuthUser.permissions→JWT/角色/权限；JWT claims不变 | 身份查询顺序与原70 guard回放通过；另12源码边界测试修正两处兼容差异并独审关闭 |
| R9.4 团队CRUD/树/分页 | teams.router→TeamService→PG；保留无唯一/父负责人FK、软删后成员删除失败 | 原312团队观察及HTTP通过；[团队映射](team-storage-mapping.md) |
| R9.5 团队成员 | raw数组→用户数量核对→逐成员检查/save；count与list过滤不同 | 成员重复/等价ID、禁用或软删用户、局部失败真实对照通过 |
| R9.6 迁移/生命周期 | 0005追加5表30seed；旧迁移不改；同PG显式装配；未配置明确报错 | 39迁移回归、4装配unit、1共享PG所有权通过；[迁移映射](migration-mapping.md) |
| R9.7 历史与完整交付 | 旧41加新21操作；认证/邮件/权限/团队贯穿文档三管线与CLI | 历史8项真实流程通过；新版两模式原R和Python回放通过并独审关闭；正式CLI002、双平台包及完整实现CI已通过，最终资料CI/PR集成另核 |

## 已执行的限定验证

这些是各自范围的实际结果，存在覆盖重叠，不能相加作为完整suite。

| 范围 | 实际结果 | 本地原始报告 |
| --- | --- | --- |
| 权限真实PG与相关unit/契约 | 450 passed/0 skip/exit0；跨夜墙钟55622.70秒，不作性能结论 | `.local/v9-task-2-report.md/json` |
| root权限独立关键PG | 28 passed/385 deselected/19.63秒；20文件hash匹配，C0/I0/M0 | `.local/v9-task-2-independent-review.md/json` |
| HTTP/DTO/原档案/metadata与边界 | 1888 passed/45.88秒；真实HTTP3测试覆盖1379观察/258.37秒 | `.local/v9-task-3-report.md` |
| 旧v8HTTP入口 | 3 passed，498同输入前缀，97.81秒 | `.local/v9-task-3-old-http-prefix-001.log` |
| guard窄修回归 | 修前6 failed/6 passed；修后1900 passed/56.84秒 | `.local/v9-guard-review-red-001.log`、`green-001.log` |
| HTTP独审与关闭 | 首194项及ASGI/控制器核验通过；关闭后独立82 passed/0.98秒，C0/I0/M0 | `.local/v9-task-3-independent-review.md/json` |
| 团队 | 319 passed/0 skip/67.28秒；root独立30 passed/8.36秒，C0/I0/M0 | `.local/v9-task-4-report.md`、`independent-review.md/json` |
| 迁移与装配 | 39迁移/16.98秒、4装配/3.66秒、1真实PG资源/3.94秒；独审C0/I0/M0 | `.local/v9-task-5-report.md/json`、`independent-review.md/json` |
| 历史v7HTTP及v7/v8完整管线 | 同一命令8 passed/0 skip/118.55秒；五新表原seed及前后不变 | `.local/v9-historical-flow-adaptation-report.md/json` |
| 历史fixture/许可/迁移字节 | 1631旧Git blob全部相同：1558fixture、69许可目录文件、4迁移 | `.local/v9-old-bytes-audit-001.json` |
| 默认原版完整流程R002 | 14身份+31管理+20文档HTTP、18MQ、模型3+3、SMTP2；raw/逐请求状态/source+SDK独审通过，provenance缺口已关闭；不是Python完整回放结果 | `tests/fixtures/contracts/v9/pipeline/default-002/`、`.local/v9-pipeline-default-provenance-root-review-001.json` |
| 当前两模式原版完整流程 | default003与no-review002均success；各14身份+31管理；默认20文档HTTP/18MQ/模型3+3，免审14文档HTTP+2消息重放/35MQ/模型6+6；各SMTP2 | `tests/fixtures/contracts/v9/pipeline/default-003/`、`no-review-002/` |
| C独立原R审查 | C0/I0/M0；124HTTP、252全状态快照、53MQ、18模型调用、24JWT、4SMTP；155档案始末hash一致 | `.local/v9-pipeline-original-independent-review-004.md/json` |
| 身份/JWT/邮件比较器 | 作者23纯测试通过；root独立23通过及原10个身份JWT真v9签名核验，C0/I0/M0 | `.local/v9-pipeline-auth-report.md/json`、`v9-pipeline-auth-root-review-001.json` |
| 十表/Mongo/Redis比较器 | 作者50纯测试通过；A独立50 passed/0 skip/23.14秒，首次TTL下界、固定seed bcrypt与免审replay shape问题均关闭，C0/I0/M0 | `.local/v9-pipeline-state-report.md/json`、`v9-pipeline-state-independent-review-003.md/json` |
| Python完整链路与档案校验 | 作者3 passed/0 skip/48.49秒；两种真实模式加第三项provenance测试，5关键文件始末相同 | `.local/v9-pipeline-e2e-run-003.log`、`v9-pipeline-e2e-run-003-bindings.json` |
| A独立完整链路复核 | 3 passed/0 skip/44.77秒；160输入/比较器始末相同；另6个纯响应正反探针通过，主编排C0/I0/M0 | `.local/v9-pipeline-orchestration-independent-review.md/json` |
| 历史发布辅助适配 | 四文件真实PG/Mongo107 passed/0skip/93.47秒；2127绑定始末同；root独立2真实trace passed/37 deselected/2.57秒，C0/I0/M0 | [先行适配映射](historical-publication-mapping.md)、`.local/v9-historical-publication-root-review-001.json` |
| 正式CLI002真实TCP | harness0；72 raw HTTP、31管理/20文档/18MQ、7管理命令、2SMTP/3embedding3chat；429绑定始末同，实际CTRL_BREAK/server3/完整关闭日志/无forced | [CLI验证](cli-verification.md)、`.local/v9-cli-actual-002-root-summary.json` |
| 项目版本及锁 | 0.9.0；94外部依赖记录不变；离线锁校验通过 | `.local/v9-lock-version-update.json` |

公开原版证据位于`tests/fixtures/contracts/v9`；各映射记录其来源、哈希与作用。本地`.local`保存过程日志、独审和失败诊断，不随包发布，不假称它们是公开链接。完整Linux实现验证及平台包证据已列于本页末节，最终资料CI/PR集成按门禁核验。

## 已完成的整版检查

Windows首轮于2026-12-03 03:35:13–04:35:03 UTC执行全部8076项：7972 passed、104 failed、0 errors、0 skipped，3579.71秒，覆盖93.940431%。2563输入前后相同、无后检错误。root逐JUnit确认104失败全为`build_identity_services()`缺少必填`permission_store`，分布BSON9/发布HTTP38/交错2/v4HTTP55；业务入口前失败。证据`.local/v9-full-suite-001/{report.json,pytest.xml,coverage.json,pytest.log}`及`v9-full-suite-001-root-summary.json`。这是失败轮，不声明Windows整版通过。最小测试辅助修正后，Windows重跑全部受影响用例，整版由精确提交的Linux全套CI再次验证；保持0skip/85%及八真实开关要求。


全静态007及修正后的008实际通过：Ruff format/check均使用无缓存、strict mypy、9份Node语法及锁校验，381绑定前后相同；原始命令/退出码见`.local/v9-static-gate-007.json`及`008.json`。

Windows在2026-12-03 03:40:32–03:42:20 UTC实际执行`uv build --out-dir .local/v9-dist-001`，退出0；2828个候选输入前后无变化。随后逐字提取当前CI的包检查代码实际执行，退出0：wheel包含179个生产Python文件、67许可证、251条完整RECORD，平台标记`py3-none-win_amd64`；sdist共2827文件（2825显式输入、146docs、1940契约fixture），0005与旧迁移、许可及排除规则均符合预期。两包SHA256分别为`98de3b4e964d0cc4cbaeee8b03e109370882bb80692af4618d9f4ecf562d1e8d`、`23820d43cafa32bfa2bc8eda2cadf99c274ed511a4eb96a9c372b6c822bae700`。

证据为`.local/v9-package-build001-{before,after,result}.json`、`v9-package-ci-gate001.log`与`-result.json`。当时HEAD是先行映射94c793a加未提交实现，不冒称已提交实现；包快照后更新的验收Markdown单独记录，最终Linux精确head CI再验证最终树。Windows包通过不替代完整suite、正式CLI或Linux验证。 C另独立核对两产物hash、完整RECORD、生产文件与构建前快照、sdist全部输入和67许可证，C0/I0/M0，记录`.local/v9-package-result-independent-review-001.md/json`。

## 完整链路证据与验证边界

当前输入为[默认canonical](../../../tests/fixtures/contracts/v9/pipeline/default.json)与[免审canonical](../../../tests/fixtures/contracts/v9/pipeline/no-review.json)，分别逐字节对应`default-003/observed.json`和`no-review-002/observed.json`。默认SHA256为`6f88c5d23f9e04ecb5eac9575205a559ceb775d9c5b1b30fdb50dea5d1df1320`，免审为`d7b68edb8146d155b70c65ae4d71501c073526950eb3c575563bbcad4084f475`。[外层manifest](../../../tests/fixtures/contracts/v9/pipeline/manifest.json)覆盖155文件/27,418,219bytes，SHA256为`2420b5f6129c029d249daa5a22f29f130d482fb7ca9200b63c4f8d60378eaea1`。旧成功默认R002仍在`default-r002.json`及原档案目录，旧外manifest和旧recipe快照未改写。

每个模式以固定构建manifest `f64ee27dc2d3afbd9fa9cfb910d346a35e92702fc13cb005240a5343e49260d0`运行，核377源/构建文件、4307实际加载SDK文件和15实际recipe始末相同；启动命令、runtime-start、模型ready与19份recipe/test快照一并归档。第三项测试核外manifest、canonical、source/runtime与HTTP/MQ/model/SMTP原bytes哈希；历史R002按当时快照核验，当前两R还核当前recipe。该测试不依赖`.local`、原Nest目录、node_modules或私有环境。

Python每次身份、管理或文档操作都比较十张PG表全列、Mongo、Redis前后状态，并保留动态ID关系、原数组顺序、真实bcrypt/JWT、host/PG时钟分类及既有2ms窗口。免审两次`replay-index`发布前一次实际收到的INDEX原bytes，比较重放后的消息、索引和完整状态，未伪造HTTP请求。31个管理请求中包含权限403、绑定权限删除400、角色外键500、Public团队树403和raw `true` HTML；原失败与部分写入没有被跳过。A额外6探针确认权限缺项/调序/额外字段被拒绝，raw `true` HTML通过，字符串`"true"`和JSON content-type替代被拒绝。

两模式真实比较了PG/Mongo/Redis、RabbitMQ三消息管线、ES双索引、Neo4j、回环模型请求和邮件。完整流程测试中RustFS明确关闭，不能据此声称上传链已覆盖；上传已由正式CLI002的真实37byte TXT/RustFS GET单独验证；相应完整Linux suite已在实现head通过。3项作者结果与3项独立结果范围相同，不与auth23/state50或此前逐域数量相加作为整版测试数。

## 差异与尚未完成项

完整suite001已结束；历史publication公共装配遗漏已最小复现并先形成[补充适配映射](historical-publication-mapping.md)：显式权限存储依赖与五次身份查询前缀。helper已按映射修正且四文件107项真实回归及root两关键trace通过；不改生产、原业务oracle或golden。


原版缺陷只有已授权D039例外；v9保留Public团队树403、角色关联权限时删除FK500、逐条保存的局部失败及独立身份读取。没有新增权限缓存、业务事务、补偿、token撤销或文档团队可见性。

原始guard的JS falsy和Set(string)差异为Python移植错误，已按固定源修正；不是修原版。其他首轮失败包括比较器的数据库char字节类型与并发调度假设，均保留失败日志后据原行为窄修。Windows默认临时目录ACL错误曾使限定测试未进入业务场景，改用新的工作区basetemp后通过，没有将环境错误计作业务RED。

默认原R001及免审原R001因Windows本地证据文件替换WinError5失败；默认原R002完整成功保留，免审已成功的请求副作用没有重做或清库。实际Win32持锁实验后，仅采证文件替换增加Windows5/32最多1秒/40次的有限等待与诊断，实际持锁者仍未知；业务/HTTP/SQL/MQ没有重试或修改。ready004经root独审34项安全测试和真实锁探针、全仓006通过后，新scope默认R003和免审R002实际成功，各2条瞬时文件替换失败诊断后恢复。失败及旧成功配方快照保留。两原Node结束时为强制退出4294967295，launcher末检无漂移但缺runtime-ending，档案如实保存，不能称为优雅关闭。

Python首轮完整默认通过；免审在状态比较器初始化时发现两条消息重放没有request。修正仅按真实shape处理非HTTP步骤，原状态比较仍保留；普通HTTP缺request仍拒绝。比较器早前首次TTL只判上界和固定seed密码可被重盐归一的问题也已用反例修正并独审关闭。这些是测试比较器缺口，不是生产TTL或密码行为失败，未修改原证据或生产语义。

尚待完成的是最终资料提交CI及PR集成；修后完整无跳过suite、覆盖率、Linux包内容门禁和独审均已通过。正式CLI002已通过，独立产物复核C0/I0/M0。Windows首轮8076项中7972通过/104失败/0skip/0error，104项全部缺少同一必需依赖；修后限定结果及精确head Linux完整8076项均已通过；完整结论取自实际全套日志，不从限定回放推断。先行映射的5279项CI仅验证旧实现，不能用于本版验收。

## 集成

[Issue17](https://github.com/ZKshun/knowledge-hub-fastapi/issues/17)为open；[草稿PR18](https://github.com/ZKshun/knowledge-hub-fastapi/pull/18)以`Closes #17`关联，实现0c13dd5d已推送，两次精确head完整CI均success。v9尚未合并或发布完成。用户已授权验收后的提交、推送与PR合并；验收完成后保留远端v9，保护用户四文件与学习资料，同步main，再从更新后的已验收main继续v10。


## Windows最终候选包002

05:07:19–05:08:41 UTC实际build exit0，2830个Git可见输入始末相同。与CI完全相同的内容门禁exit0，C独立产物审查C0/I0/M0。wheel含179个生产Python文件、67份许可证、251个RECORD，SHA256 `98de3b4e964d0cc4cbaeee8b03e109370882bb80692af4618d9f4ecf562d1e8d`，与001生产包原bytes相同。sdist2829文件/2827显式输入/148docs/1940契约fixture，SHA256 `4be05d3d46652efab4a86c62222eb85c4bad58596f3a9a422be5f70b20d72083`；已包含历史测试helper修正与CLI报告。

证据为`.local/v9-package-build002-{before,after,result}.json`、`v9-package-ci-gate002-result.json`及`v9-package-result-independent-review-002.md/json`。本节等构建后结果文案不在002冻结快照，最后的精确head Linux构建包含最新文案；不将旧001或002称作后来文案的原始包。许可、RECORD、生产源码、迁移、完整sdist集合和排除规则均实检，不把仅构建成功当内容通过。

发布范围增量独审C0/I0/M0（`.local/v9-publication-delta-review-001.md/json`），CLI表行的免审场景夸大已改为实际默认发布/替换/归档/删除并独立关闭；Windows全套失败轮及限定修正仍分别列示。完整Linux实现CI及实现验收已通过；最终资料CI与PR合并尚待核验。


## Linux完整实现CI与包

实现提交`0c13dd5d90c6516caaeeb296cdaa5a24dec1a2e1`的两次独立完整CI均success。每次均执行全部8076项，不合并两次计数，也不拿先行映射CI的5279项代替本版。

| 运行 | 实际checkout与结果 |
| --- | --- |
| [PR实现CI47042478874](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/47042478874) / job144034006710 | merge-preview `58de36875bd457e4da62fcc8ddb7df426cd8863d`；8076 passed、0 failed/error/skipped，1545.68秒，coverage94.30% |
| [push实现CI47042471954](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/47042471954) / job144033984537 | 直接checkout实现`0c13dd5d`；8076 passed、0 failed/error/skipped，1603.71秒，coverage94.34% |

两个checkout树均为`02188eb9db50aab7dc6c71a24f623599e7f69e2d`。各17步骤全部success，包括完整测试与服务正常停止；八真实开关全部启用，85%门槛保留，没有改变原30分钟workflow时限。Ruff723文件、strict mypy286源文件、锁95包（项目自身+94外部）通过。Linux实际Python3.12.14；模型/SMTP仍仅回环合成。

两次Linux包原bytes相同：wheel179生产Python、67许可、252个RECORD，较Windows多一个预期`knowledge_hub/integrations/png_codec/_chromium_zlib.so`，SHA256 `96360c226a6fbd966c7bde7954b7b3c066d7ee649e87a6b56e96b8b3ba8e956b`；sdist2829文件/2827输入/148docs/1940fixture，SHA256 `1070a408e0c0fc0b5c4d3607cb40e0ed5bf00e454a201704f71a0ee83e09dcd9`。完整RECORD、源码、许可原bytes、0005及旧迁移、排除规则均由实际CI内容门禁验证。

完整原日志在`.local/v9-implementation-ci-pr.log`与`push.log`，监控与独立GitHub树核对见`.local/v9-implementation-ci-monitor.md/json`；root另核日志摘要和两job终态。PR日志SHA256 `a27e09a1ded1e00f08c8d9284272c83f40d9819b95932c9ae00b81fe152e5751`。Windows失败轮与107限定修正记录保留，Linux全套现已覆盖最终helper。最终资料只是Markdown更新，生产、测试、原夹具和429 CLI绑定没有变化；该资料提交仍按原workflow接受精确head完整CI，成功后才合并PR18、核Issue17关闭、远端main/v9同树并保护用户文件同步main。
