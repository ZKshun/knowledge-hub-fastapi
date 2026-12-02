# v7 身份模型、仓储与服务实施记录

2026-12-02；固定源 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`，先行映射48c65e9提交后实施，关联[Issue13](https://github.com/ZKshun/knowledge-hub-fastapi/issues/13)/[PR14](https://github.com/ZKshun/knowledge-hub-fastapi/pull/14)。这是移植不是重写，不顺便优化；先映射再代码；不确定查原版。

本scope已完成原采证、最小实现与限定验证并冻结，**独立代码审查已完成，C0/I0/M0；整版验收仍待完成**。对应[身份映射](identity-storage-mapping.md)、[共享接口](interface-mapping.md)；密码/JWT、HTTP、actor、迁移及app由其他scope负责，不用本报告代替其验证。

## 1. 原始证据及已确认合同

[归档](../../../tests/fixtures/contracts/v7/identity/README.md)包含固定原编译UserService/AuthService的140场服务观测、6场seed、真实PG20列/7索引/2FK。Node22.23.2/pnpm12.5.1，TypeORM0.3.27/pg8.22.0/bcryptjs3.0.3/@nestjs-jwt11.0.2；专用新库knowledge_hub_legacy_v7_identity与worker17。原代码和SDK未修改，采集器仅注入明确标注的故障、两个屏障和指定ID碰撞。原12条初始化SQL逐条执行，没有外加事务。

原始before/input/outcome/SQL trace/after、随机ID/时间/密码哈希/JWT、逐项NDJSON及进程输出逐字节归档，manifest绑定68源/181编译与所有recipe/SDK/output。manifest SHA256 `490a4502d6e6c2ba909521ac8a000d058469abfaae09a95feeabb5723208dda5`，observed SHA256 `ed9104e54093d5d48a128bb0e3ba5a7821f373195b1a1a9ba002d6bef1653c16`。

- missing/null ID在TypeORM查用户时省略谓词，角色查询继续传原NULL；因此可取得首非删用户而roles为空。me第二次用canonical ID读出实时角色。number101成功，bool/list/object原pg转换后22P02，越界22003；不强制str、不提前UUID/int校验。
- 注册查重后分配ID，再hash；user save独立commit后才查role/pair及link save。第二段失败保留用户。两种ID碰撞均会触发TypeORM save更新已有行；并发同username/同pair各一成功一23505，不转换为409、不重试。
- 登录先状态检查，再compare/role/touch/access sign/refresh sign；签名失败不回滚已写登录时间。验证后用户被删除，touch affected0仍返回旧快照，不增加重读或拒绝。
- refresh只捕获verify错误，之后的type/PG/签名错误保持原边界；不touch。正常AuthUser仅六字段，不带密码/status。原种子密码123456三项实测true；seed唯一冲突的逐批残留另供显式迁移对照。

## 2. 文件与最小实现

| 文件 | 职责 |
| --- | --- |
| `modules/identity/models.py`、`errors.py` | AuthUser、三记录、注册/保存输入、三响应、九动作IdentityStore协议及四应用错误；正常字段按源，direct缺失用既有UNDEFINED保留 |
| `identity/storage_models.py` | 三表20列与原索引/FK/默认；PG返回ID转str，日期按Node毫秒视图，不改数据库存储时间精度 |
| `identity/store.py` | 复用注入PG；独立查询/save、按ID先load再insert或diff-update、touch与两种role过滤差异；局部pg宽值参数与单SQL投影保留无匹配/泛型计划的BIGINT输入校验 |
| `identity/service.py` | UserService/AuthService，注入共享IDs/Clock/PasswordCodec/JwtCodec；没有框架Request、环境读取、额外池、注册事务、journal、补偿或缓存 |
| `scripts/legacy_v7/identity_capture.py/.cjs`、`identity_cases.cjs` | 拒绝已有库/输出；固定源/编译/SDK验证，原直接服务采证。Node只用于采证，不是Python生产依赖 |
| `tests/unit/identity/test_v7_identity_{services,evidence}.py` | 原业务顺序/错误与原输出和采集器哈希绑定 |
| `tests/integration/identity/` | 自有随机schema真实PG查询、保存、140原场景分层回放、两并发；本地仅identity专用库，CI沿已有KH_RUN_STORAGE_DB_TESTS标准库 |

root已R证明JwtService/Passport的90场verify结果一致，公开JwtCodec.verify无context且返回object；API响应expiresIn复用root `access_expires_seconds`，与签名parser分开。B使用公开AuthService/模型；C使用AuthUser。v1文档CRUD/恢复、review保存及其他模块均不由本scope修改。

## 3. RED、修正与定向验证

| 门槛 | 实际结果 |
| --- | --- |
| 原采证前统一门槛 | root Ruff483/check、mypy193、uv90通过后才放行采集；原进程exit0 |
| 首服务RED | 14个行为测试因身份模块缺失失败，`.local/v7-identity-red-001.log`；随后14GREEN/0.21秒 |
| 首仓储RED历史 | 6失败中3个空表宽ID场景因store缺失构成有效RED；另3个被测试seed字符串ID→asyncpg整数绑定错误阻断，不能算业务RED；原日志保留 |
| 仓储首轮历史 | 62个测试seed绑定错误、3个泛型计划项通过；仅把已知原DB canonical ID在测试准备时转int，生产raw输入路径不变，随后65GREEN/15.39秒 |
| 服务真实PG | 80GREEN/29.76秒，原响应/错误、调用顺序、ID消耗、三表完整快照；SDK端口重放独立原SDK输出，并核输入，实际密码/JWT适配由root另行原向量验证 |
| 最终限定范围 | **162 passed/0 skipped/97.44%/51.78秒**；14服务单元、1来源绑定、65仓储、80服务实库、2真实并发，未运行全仓 |
| 独立审查 | B只读审查C0/I0/M0；独立160 passed/0skip/52.98秒/97.44%，另2个真实并发passed/0skip/0.84秒；`.local/v7-identity-independent-review.md`，六生产SHA前后保持冻结，不将两次运行合并时间 |
| 最终静态 | 13个自有文件Ruff format/check通过，5生产模块+采集器 strict mypy6通过；没有修改已绑定recipe |

最终日志/JUnit `.local/v7-identity-final-001.log/.xml`，独立coverage `.local/v7-identity-coverage`。本地测试使用 `KH_RUN_STORAGE_DB_TESTS=1`、`KH_TEST_IDENTITY_DB=knowledge_hub_legacy_v7_identity`，随机schema只用于本次用例并自行回收；原public采证表和其他服务数据库不改。

对照不修改原golden：输入/角色顺序/字段/null/ID/错误SQLSTATE/外部调用严格；原已存在且未变的时间严格；新DB生成created_at/updated_at必须落在对应操作的数据库时钟窗口，Node视图取毫秒。两个并发允许哪一调用获胜变化，但必须恰一成功一原唯一约束23505、ID消耗相同、数据库仅一新增有效关系，无恢复/重试。

## 4. 冻结边界与后续

本scope生产和tests已冻结，独立审查已完成且无未关闭项。原任意自定义对象/未采并发窗口不泛化声明覆盖；本轮没有调用HTTP、Mongo、ES/Graph或收费模型，也未执行全仓/CI。seed与schema原证据交root用于0003显式迁移；HTTP guard/DTO、actor/reviewer、app装配和整版CLI/七服务门槛由对应任务收口。没有Git提交或切分支。
