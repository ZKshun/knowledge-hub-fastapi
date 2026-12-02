# v7 历史 HTTP 契约衔接映射

2026-12-02；本表先于旧contract测试改动。固定原v7 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`、先行总映射48c65e96，沿[HTTP专题](http-mapping.md)第7节。**移植不是重写，不顺便优化；先映射再代码；不确定先查原项目。** 本轮只承接认证与已确认actor/DTO变化，原v1–v6金样和生产代码不改。

## 入口与原证据承接

| 旧测试与输入 | v7原行为 | 最小测试落点 / 原R要求 |
| --- | --- | --- |
| v1 documents/transport、75实库replay | parser/URI在认证之前；合法请求需真实JWT，当前用户默认author/createBy/updateBy；旧状态限制沿v6 | `tests/support/v7_contract_identity.py`显式上下文，真实guard与JwtCodec；75个同before/request重采原v7到独立regression档案，不手改原after |
| v6默认215、URI18、精确false18 | 认证后原DTO执行；旧reviewerId/name一律unknown，导致后续原工作流可能不同 | 新采集器读取冻结旧case输入，不删body字段；同一序列重新运行原v7，记录绑定和原响应。无生产v6模式、无skip |
| v2 upload/multipart/file-format | parser与原上传返回格式不变，guard先于multipart；持久化默认audit字段变为当前用户 | 原合成输入/解析字节保持，显式认证；依据原14条HTTP补证与C真实actor矩阵，只投影缺省/null的authorId及createBy，并保留updateBy与createBy相同的原创建规则，显式值保持。普通业务/完整存储断言保留 |
| streamed JSON / PG text encoding | JSON流断开/限制仍在guard前；有效请求在认证后执行同编码逻辑 | 限定测试显式登录上下文；原stream停止、UTF8替换、响应/读回差异断言不改 |
| 纯来源校验/内部journal diff | 不经过HTTP，不受认证影响 | 保留旧文件/断言，不因同目录批量改写 |

真实PG集成使用0003迁移的合成seed用户，并运行真实身份查库和JWT验证。内存文档测试可显式注入最小身份仓储，只替代DB端口；token仍由真实JwtCodec签发/验证，AuthService与guard均执行，没有autouse强行放行或生产旁路。上下文使用明确seed管理员，避免无关roles拒绝阻挡旧传输/DTO断言；另有已冻结438步HTTP验证匿名、USER、REVIEWER、ADMIN-only和空roles。

## 原运行隔离与预期比较

新原43115、`knowledge_hub_legacy_v7_regression`、worker29必须先核空闲/不存在并按原DDL创建，之后只有owner双marker一致才可按指定before重置该专属测试文档/审核/正文数据。身份seed保持，原43113/43114与其他scope库不写。原Mongo failCommand只允许 `appName=kh-v7-http-regression`、单次命令；先检查没有其他活动failpoint，清理仅在仍匹配该appName时执行，不停Mongo/PG。

采集器全部先format/check/strict mypy再运行；旧源recipe仅只读复用，绑定旧输入/recipe与固定v7build SHA。新增输出使用不存在的目录，原失败不覆盖。默认与false的历史序列需明确不同原配置；若重启，只允许停止本采集器记录并重新验证命令行的自有Node进程，不能停止其他实例。

HTTP比较继续JSON语义/严格字段类型、非JSON bytes与HEAD长度规则；ID和新时间仅按显式绑定，原before/未变时间不抹除。v1补偿/creationFence沿已验收D011并逐项核journal，不把原部分提交偷偷改成“相同”。原不变的DTO/编码/解析规则由旧golden加新认证上下文承接；确实变化的响应与存储只依据新原R，不按Python产物构造expected。

固定原`document.service.ts`创建处同时将`createBy`和`updateBy`设为`dto.createBy ?? actor?.userId`；上传最终调用此create。`additional-upload-missing`原真实HTTP后PG三个actor字段均为当前用户，显式meta补证则三字段保留原值。历史v2首轮1failed/1passed精确暴露测试投影漏了updateBy（实际seed管理员、旧expected null）；仅补齐此已证创建投影，不修改生产或金样。

## 实际原证据与限定验证

- [75同before/input原档案](../../../tests/fixtures/contracts/v7/http/regression/README.md)：读取冻结v1输入逐项重建原before，真实v7默认审核、真实seed管理员认证。首次候选在管理员角色前置断言失败（原seed有ADMIN和REVIEWER两个角色），未进入75项正文请求；保留失败recipe/log。全静态通过后002重新采完，正式manifest绑定原build、75旧输入/新输出及recipe。
- [三组251同case原档案](../../../tests/fixtures/contracts/v7/http/historical/README.md)：默认215、URI18、精确false18分别保留旧输入bytes。保留原响应、headers、raw及真实ID绑定；两个配置的startup/recipe另有校验。旧reviewerId/name导致400及后续业务变化，以原新输出为准。
- v1四文件限定：**186 passed/0 skipped/94.85秒**，`.local/v7-historical-v1-001.log`。真实JWT加入前旧创建请求401为有效RED；原75重采后仍沿旧before/after、Mongo故障与journal恢复断言。
- v6两文件限定：**8 passed/0 skipped/13.04秒**，`.local/v7-historical-v6-001.log`，包括三个真实HTTP序列共251步骤与旧/新来源校验；8个pytest条目不能写成8个HTTP样本。
- v2上传/格式/multipart、PG编码、stream五文件限定：首次**1 failed/1 passed**为上述updateBy投影遗漏；补映射后**214 passed/0 skipped/83.80秒**，`.local/v7-historical-v2-002.log`。上传返回、内容/文件字节、双库业务字段、计数、错误、stream断开/大小边界等原断言保留。
- 15个本轮Python文件Ruff格式/check通过，3个新采集器strict mypy通过；Git diff whitespace检查通过。三个限定命令分别记录，未把它们冒称一次完整suite。旧golden和生产文件均未为本衔接改动。

本轮修改10个旧contract入口、`tests/support/v1_replay.py`（仅显式header），新增独立`v7_contract_identity.py`与3个原采集/launcher recipe；根任务负责整版七开关/CLI/CI与最终验收。没有新增业务能力或弱化原认证校验，本记录不宣称v7已accepted。
