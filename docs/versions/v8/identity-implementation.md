# v8 身份、用户与角色存储实现记录

2026-12-02，A范围已完成限定验证并冻结，等待独立审查。固定原版`7c36ac86e3860f240c0dc9740177c6d505aaff52`；先行映射提交`2a982086a3a92a3eb6e936ae5c22b4c8663f9a61`、[Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)、[PR16](https://github.com/ZKshun/knowledge-hub-fastapi/pull/16)。本记录不表示v8整版已验收、CI成功或已合并。

## 1. 需求与原证据闭环

这是移植不是重写，不顺便优化；先映射再代码；不确定查固定原版。[身份映射](identity-storage-mapping.md)和[共享接口](interface-mapping.md)先提交，再对原85源/232编译、实际TypeORM0.3.27/pg8.22.0/bcryptjs3.0.3/JwtService执行真实采证。

[原归档](../../../tests/fixtures/contracts/v8/identity/README.md)包含352输入：140个v7同输入和212个v8新增输入；另6个原DDL/seed场景。执行exit0，187成功、165源业务/运行时/PG异常均原样保留。这里的352不是Python通过数。原库`knowledge_hub_legacy_v8_identity`、worker17、UTC，只有合成身份/文档；真实PG数据面和受控hash/故障/竞态、单项controlled大SUM值分别记录。未连接Redis/SMTP、Mongo、ES、图或收费模型。

| 需求 | A实际范围与关键原边界 | 证据 |
| --- | --- | --- |
| R8.1 用户管理 | 创建、修改、profile、软删除、分页、角色替换；不保护最后ADMIN、不做ownership、不清关系/文档 | IS8-04/05/06/07、原完整SQL/before/after与347非竞态+5竞态回放 |
| R8.2 角色CRUD | 启用角色列表、原code唯一冲突、宽status保存、关联计数后物理删除及FK竞态 | IS8-08、原roleCreate/Update/Delete和SQL边界 |
| R8.3 统计 | user读→author文档COUNT→独立SUM；无status/public过滤，deleted=false；JS Number舍入 | IS8-10六原记录；null ID的COUNT省谓词与SUM NULL绑定不合并 |
| R8.4/5 PG交界 | 注册truthy email查重；login在status后检查verified；激活/密码仅改PG，由root编排Redis/邮件 | IS8-02/03/09；激活已verified=1不强行启用status0账户 |
| R8.6 旧身份 | build/refresh不新增verified检查；保留raw sub/pg转换/旧token；UserService旧导入同class | 140同输入新原R及旧v7身份回归，旧golden未改 |
| R8.7 结构交界 | UserRow/Record新增email_verified，12/5/4列原schema供root迁移 | 原initialization/catalog/6seed；0004由root独占，本报告不代报迁移门禁 |

## 2. 文件与职责

以v8起点main为比较基准，A生产仅以下六文件；旧`identity/service.py`由root删除旧UserService定义并显式重导出同一个class，保留AuthService跨层编排。

```text
src/knowledge_hub/modules/identity/
  models.py           修改：verified、宽命令/VO/Page/Stats/flag及IdentityStore端口
  storage_models.py   修改：email_verified列与读取映射
  store.py            修改：同PG资源的用户/角色save/query/remove与两个统计查询
  errors.py           修改：IdentityBadRequest；HTTP映射由root提供
  user_service.py     新增：迁出旧UserService并按原v8逐await延展
  role_service.py     新增：固定源独立RoleService
```

采证四recipe位于`scripts/legacy_v8/identity_*`；正式原结果在`tests/fixtures/contracts/v8/identity`，包括12份raw/manifest文件和说明。新测试为`test_v8_identity_services.py`、`test_v8_identity_storage.py`、`test_v8_identity_interleavings.py`、`test_v8_identity_sql_boundaries.py`，辅助回放在`tests/support/v8_identity.py`。旧身份schema仅显式增加本版列，旧Auth构造显式注入must-not-call新端口；窄衔接依据[映射8.1](identity-storage-mapping.md#81-旧身份测试的已证衔接)。没有新增生产依赖或生产Node调用。

## 3. 从请求到保存和失败

以管理员创建用户并赋两个角色为例，B路由/DTO将原值交给CreateUserCommand。UserService先查用户名，分配ID并hash，然后完成一次用户save；之后才查启用角色、校验数量、删除旧关系、逐条分配ID/save关系。Controller最后再读UserVO。每一步的先后都有可观察结果：无效角色发生时用户已存在；第二条关系失败时第一条仍保留；最终VO读失败也不撤销前面的保存。

```mermaid
flowchart TD
    A[管理入口与原DTO] --> B[用户名检查→ID→hash]
    B --> C[用户save: 预读→diff或INSERT→提交]
    C --> D[角色查询与原长度检查]
    D --> E[删除关系→逐条save各自提交]
    E --> F[Controller二次读→UserVO角色查询→响应]
    C -->|失败| X[保留此前已提交动作并抛原错误]
    D -->|缺失或重复code| X
    E -->|第N条失败| X
    F -->|读取失败| X
```

修改/profile/软删/密码/激活使用同一源entity保存规则：先读取业务对象，save内部再读取当前PG，按字段严格比较。空DTO通常无UPDATE；若期间另一写入改了旧对象的字段，源会回写旧值，因此不能采用只比较初次快照的优化。若原行已被删，save重新INSERT。返回对象保留源的原字段类型：例如status字符串`"1"`入库为smallint1，成功响应仍可能是字符串。时间只合并原generated字段，不整体reload换掉返回对象。

分页保留created_at DESC且不加ID排序；非满页可省COUNT，满页或正offset空页另查COUNT。行的角色查询用并行gather，异常不取消已经发起的兄弟查询。原固定TypeORM在truthy roleCode与分页排序组合上，因`u.created_at`不是entity property而在SQL前抛databaseName TypeError；四原样本和Python均保留该错误，没有修成成功过滤。

角色替换保留输入数组与源查询顺序。重复有效code导致原404消息`角色不存在: `，包含尾空格；不set去重。真实PG竞态保持同用户名/同关系唯一冲突、不同用户名同email都成功、两次角色替换留下合并或部分关系。没有新增事务包裹、锁、重试、补偿或唯一邮箱。

统计只在同一个PostgresIdentityStore/engine查询kh_document。null ID在find-options COUNT中忽略author条件，在QueryBuilder SUM中仍绑定NULL；它们不是一套可合并的过滤。应用转换SUM采用已有JavaScript Number语义。SQL测试还检查查询种类/表/顺序与数量，不能只靠最终数值掩盖额外COUNT或省略第二次save读取。

## 4. 验证、审查与边界

| 实际执行 | 结果与范围 |
| --- | --- |
| 原collector静态门禁后执行R001 | 352输入+6seed，exit0，固定源/SDK/recipe/output hash归档 |
| 首批新业务RED | 11失败：邮箱/verified/8种direct flag/新增管理入口；之后11通过0.30s |
| 新仓储入口RED | 6失败、164未选中，缺RoleService/新增接口；原记录已先归档 |
| 第一轮170回放 | 156通过/14失败；失败是回放器null/void、配方密码literal、嵌套SUM追踪及Number输出比较；保留失败日志 |
| 扩为347非竞态回放 | 336通过/11失败；全部为普通Auth注册的UNDEFINED模型成员应按原省键，未改生产或golden |
| 修正后11失败case+5原竞态+1来源绑定 | 17通过/0skip，6.43s |
| 新旧身份联合scope001 | 525通过，A范围0skip，207.07s；目录并行新增的C Redis23项因未启Redis开关被收集为skip，**不计A通过，也不宣称整个目录0skip** |
| 后补12 SQL边界 | 首轮4比较器错误来自LEFT JOIN括号解析、8通过；修正观测器后12通过/0skip，4.14s，生产未改 |
| 精确A八测试文件收集 | 537项=前525+后12，不含C Redis；没有把两次重叠测试相加 |
| A五个有语句生产模块覆盖 | 96.09%（613/629行、99/112分支联合），为scope001实际覆盖；异常空类errors无语句。不是全仓覆盖率 |
| 静态 | 6生产strict mypy通过，owned源/测试Ruff format/check通过 |

可复跑范围：

```powershell
$env:KH_RUN_STORAGE_DB_TESTS='1'
$env:NO_PROXY='127.0.0.1,localhost'
$env:COVERAGE_FILE='.local/.coverage-v8-identity-review'
.venv/Scripts/python.exe -m pytest tests/unit/identity/test_v7_identity_services.py tests/unit/identity/test_v8_identity_services.py tests/integration/identity/test_v7_identity_interleavings.py tests/integration/identity/test_v7_identity_service_storage.py tests/integration/identity/test_v7_identity_store.py tests/integration/identity/test_v8_identity_interleavings.py tests/integration/identity/test_v8_identity_storage.py tests/integration/identity/test_v8_identity_sql_boundaries.py --no-cov -p no:cacheprovider --basetemp=.local/pytest-v8-identity-review -q
```

每例创建随机`kh_v8_identity_*`或旧`kh_identity_*`schema，仅清理自身schema；原专属库和所有原raw保留。密码/JWT端口在PG回放中重用原已经记录的实际结果并严格检查输入，其算法本版由root独立验证；不把受控hash回放称作重复运行原密码SDK。生成时间使用执行前后PG时钟界限，固定种子时间与其他列严格比较；竞争胜负只允许原并发实际可能的执行者变化，并核约束、成功者ID/关系和失败残留。

A独立审查尚待安排。HTTP498与DTO、Redis/SMTP、root配置/迁移/AuthService及全链路/CLI/全suite/最终CI由各自记录承接；本范围没有运行这些门禁。未声称穷举任意非DTO对象、所有网络故障或数据库版本；已归档输入的宽值、错误与旧行为不作额外优化。
