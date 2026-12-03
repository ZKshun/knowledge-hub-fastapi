# v9 历史 publication 测试适配映射（先映射、后代码）

实施状态：单文件适配已完成。以下“当前/未修改/候选”描述映射创建时状态；创建时公开映射SHA为`b5ad780c2f2e16401e3be4ee7f9046560c900296716c7525f144cb7f0751da43`，先于helper修改。最新验证见末节。

2026-12-03。当前为先行适配映射，已从本地审查记录固化到版本文档；fullsuite001仍由root继续采完整终态。未修改helper/tests/production，未连接DB或任何共享服务。移植不是重写，不优化，不改变原publication行为或golden。

## 已确认缺口与范围

历史 `tests/support/v7_storage_identity.py:18` 的真实身份装配漏了v9新增必填keyword `permission_store`。root已有无DB真实RED：`.local/v9-publication-constructor-red-001.json`，TypeError明确缺该参数；helper修前SHA为 `927edc4fa915b18be0e62975005fca44f72f8076c666b6e61cab1040b162bba0`。

同helper81–101行的 `publication_after_identity_prefix` 仍只验/剥离2条身份SQL；v9正常Bearer身份构建必须为5次独立读取。只补构造参数后，两个publication顺序测试预期仍会因额外3条SELECT失败。这是历史测试装配和观察前缀的适配遗漏，现有证据不支持修改生产权限/发布逻辑。

全仓 `src/`、`tests/`、`scripts/` 的Python AST及名称/alias检索只找到2处真实 `build_identity_services` 调用：

| 调用点 | 当前情况 | 最小动作 |
| --- | --- | --- |
| src/knowledge_hub/app/lifespan.py:96–105 | 第99行已传permission_store | 不改 |
| tests/support/v7_storage_identity.py:18–28 | 唯一遗漏 | 增加permission_store=None |

函数定义在 `src/knowledge_hub/app/identity.py:212–257`；permission_store=None会在230–235行从传入的真实PostgresMongoDocumentStore.postgres派生PostgresPermissionStore，随后同一PermissionService同时注入users及容器。保持此正式装配行为；不传空reader、禁止guard override，也不为兼容旧测试把生产参数改成可省略。

## 固定原版 → 当前生产 → 严格trace前缀

固定源commit `64dedb2f442aed9d54b15da9877f34f38a256081`，本轮用git show只读复核：

- src/user/user.service.ts，blob `51e736b37e1da273171890e2535fe83a0ab55c86`：findByIdOrThrow50–58/getRoleCodes60–68；buildAuthUser102–110先user/status，后roles，再await permissions。
- src/user/permission.service.ts，blob `e1e7f549c69600bdeccaf4774da7756db3c8eff5`：208–252，direct210–217 → viaRole219–227 → 有序Set → 独立enabled roles234–240 → ADMIN隐式码。角色权限查询不join角色表、不筛role.status；第2和第5条roles不能合并。
- 当前对应 UserService.build_auth_user77–83；PermissionService.get_user_permission_codes195–202；identity/store.py107–109及207起；permission_store.py390–437。

| trace序号 | 当前生产查询 | 最小严格断言 |
| --- | --- | --- |
| 1 | kh_user + identity_parameter.id_0；未删除、LIMIT1 | 保留现有用户SQL前缀、outer join、deleted及LIMIT检查 |
| 2 | kh_user_role JOIN kh_role；identity_parameter.user_id，role.status=1 | 保留现有roles断言 |
| 3 | kh_user_permission JOIN kh_permission；permission_parameter.id，permission.status=1、deleted=false | SELECT kh_permission.permission_code + anchor.id；正确join/user谓词/status/deleted，无宽泛SELECT过滤 |
| 4 | kh_user_role JOIN kh_role_permission JOIN kh_permission；同permission筛选 | SELECT DISTINCT；正确两join和user谓词；不接受额外kh_role join或role.status过滤 |
| 5 | kh_user_role JOIN kh_role；permission_parameter.id，role.status=1 | 独立最后enabled-role SELECT；不能复用第2条结果或提前执行 |

本轮用当前真实5个store方法构造查询，通过capture-only session截获SQLAlchemy对象并以实际asyncpg dialect离线编译；未创建PostgresDatabase/engine、未执行SQL。完整SQL及AST调用清单在 `.local/v9-historical-publication-query-mapping.json`。五条绑定参数均为 `(REVIEWER_ID, 1)`，REVIEWER_ID=`1000000000000000002`；身份表anchor名字与权限表anchor名字如上。该JSON是离线代码证据，不冒称本轮已经看到真实DB trace。

## 最小改动与待执行验证

只需修改 `tests/support/v7_storage_identity.py` 两处：构造显式permission_store=None；前缀函数要求至少5项且每项为sql，按上表验证顺序/内容/绑定参数，然后仅把 `trace[5:]` 交给原publication oracle。不能统一忽略SELECT、弱化参数/顺序、缓存两次roles，或更改历史golden/发布后commit→Mongo→publisher期望。原 `test_publish_http.py:206–210` 的业务顺序应原样保留。

影响入口链为 `test_publish_http.py:104–127 publish_app` → configure_storage_identity；它被以下4文件直接或间接使用，因此root放行后的限定实库验证范围为：

```text
tests/integration/pipeline/test_publish_http.py
tests/integration/pipeline/test_publish_bson_boundaries.py
tests/integration/pipeline/test_publish_interleavings.py
tests/integration/pipeline/test_publish_v4_http.py
```

先保留fullsuite001完整失败终态与构造RED。root释放冻结后窄修；优先运行两个 `test_publication_commits_before_mongo_without_post_commit_sql_reload` 实际trace案例，再执行上述四文件（现有KH_RUN_STORAGE_DB_TESTS=1、独占时段），验证正常/PG保存失败均只剥离5条鉴权读，BSON边界、并发交错、v4原输入及失败副作用不变。无需改原Nest、collector或重采原数据；不需要ES/Neo测试。跑必要helper Ruff检查后，root重新冻结绑定并执行新全套编号；旧fullsuite001不得标成通过。

本映射先于实际helper修正；验证完成情况另见[验收记录](acceptance.md)。任何真实后续错误按实际trace继续诊断。

## 待root审阅候选（尚未应用）

root已确认后续唯一writer为A，仍等fullsuite001终态再落地。候选仅保存 `.local/v9-historical-publication-candidate.txt`（SHA `ba7f4e5d5f16d5200177116bd6362484fb9146b8a2ec07a96c815010f603ea59`）和同前缀 `.patch`（SHA `5f3651d26d32e0eb75a857bf0379f77a28e62fa711c60d0a12c1d00a18146bcb`）。只改一个helper的两个位置，已按现有Ruff格式生成。

候选AST函数离线纯探针：原2条前缀实际多漏出3条SELECT；候选精确保留完整业务尾部，缺direct/交换direct与via-role/擅加role.status/错误用户参数4个反例均拒绝。证据 `.local/v9-historical-publication-candidate-probe.json`。实际helper仍原SHA `927edc4fa915b18be0e62975005fca44f72f8076c666b6e61cab1040b162bba0`；这不是已应用修复，也不是DB测试通过。

## 实施与验证

helper按候选原bytes应用，SHA`ba7f4e5d5f16d5200177116bd6362484fb9146b8a2ec07a96c815010f603ea59`；只有显式依赖和5查询前缀改变。四文件真实PG/Mongo：107 passed、0 fail/error/skip、93.47秒；2127绑定始末相同。root独立重跑两个真实SQL/提交顺序用例：2 passed、37 deselected、2.57秒；独审C0/I0/M0。全静态008通过，381生产/采证绑定未变；原fullsuite001的2563绑定中仅此helper变化，生产/原证据不变。

证据`.local/v9-historical-publication-adaptation-report.md/json`、`v9-historical-publication-verify-001.log/xml`、`v9-historical-publication-root-review-001.json`与`v9-publication-root-001.log/xml`。首Windows全套仍记录7972pass/104fail/0skip，不能改称通过；修后整版由精确提交的Linux完整CI再次验证。
