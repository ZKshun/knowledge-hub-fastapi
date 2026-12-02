# v7 共享接口与文件所有权映射

2026-12-02；固定源 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`。Python v7从已验收并合并v6的main `a9d9a55862e87528975fe3196a04bd644fda6c46`创建，关联[Issue13](https://github.com/ZKshun/knowledge-hub-fastapi/issues/13)。这是移植不是重写，不顺便优化；先正式映射再代码；不确定查原版。
依据[身份存储](identity-storage-mapping.md)、[密码/JWT](security-mapping.md)、[actor](actor-mapping.md)、[HTTP](http-mapping.md)四专题；B/C已确认候选无冲突。总范围见[总映射](source-mapping.md)与[规格](spec.md)。
**S**=固定应用事实；**P**=本稿目标接口建议；**R待证**=原运行未执行。下列 Python 注解只表示正常输入，不新增运行时校验。
本映射先明确文件唯一写权与接口候选。映射已先行提交48c65e9；2026-12-02固定原构建及身份140/seed6、密码JWT原采证已运行，下列标明已R的接口据此冻结，其余待证项仍保留。该更新不代表Python实现或整版验收通过。

## 1. 唯一模型与错误边界（P，A先交付接口，其他人只导入）

| 公开位置/形状 | 最小合同 |
| --- | --- |
| `modules/identity/models.py:AuthUser` | `user_id:str, username:str, real_name:str\|None, email:str\|None, avatar:str\|None, roles:list[str]`；JSON为原六个camelCase字段，角色保持原序/重复，不含密码或status |
| 同模块 `UserRecord/RoleRecord/UserRoleRecord` | 原11/5/4列；ID读出为str，status原int，日期保留PG值；不把原表列/default变成新业务规则 |
| 同模块 `RegisterCommand` | username/password及可选email/real_name；missing/null先保留到源对应阶段，不能用Pydantic默认值提前抹平 |
| 同模块响应值 | `RegisteredUser(user_id)`；`RegistrationResult(user_id,message)`；`LoginResult(access_token,refresh_token,token_type,expires_in,user_info:AuthUser)`，HTTP层映射原camelCase |
| `identity/errors.py` | 候选 `IdentityNotFound/IdentityUnauthorized/IdentityForbidden/IdentityConflict(message)`；A唯一写类，root映404/401/403/409，B/C只导入；原label/header/error.message按R收敛 |

AuthUser来自实时数据库查询；源optional属性的省略/null输出、direct畸形值仍待R，不把类型注解当schema。业务层不依赖Request/JWT库。
已有 `core.json_values.UNDEFINED` 若R确需表示missing则复用，禁止再造一套sentinel或用`None`代替所有undefined。

## 2. 密码/JWT端口（P，root唯一写；具体Python库/版本待D/R）

| 端口候选 | 调用与边界 |
| --- | --- |
| `PasswordCodec.async hash(password:str, rounds:int)->str` | UserService显式传10；ID先分配再await hash。UTF16/72bytes/坏输入与取消边界待固定bcryptjs3.0.3 R |
| `PasswordCodec.async compare(password:str, encoded:str)->bool` | 禁用检查之后调用；false与原异常分别保留，不预定线程、重试或库默认行为 |
| `JwtCodec.sign(payload:dict[str,object], *, expires_in:object)->str` | 同步边界，对应原sign；payload插入序sub/username/type，传原配置值；先access再refresh，不以响应expiresIn替代SDK expiry |
| `JwtCodec.verify(token:object)->object` | 同步、宽返回；root原83个verify场景的JwtService/Passport结果逐项相同，删除候选context参数；caller按源读取type/sub，不把返回预定为dict |

端口候选可放已预留`core/security.py`；签名实现的secret/Clock由root构造注入，服务不读环境、不在JWT工具查询用户表。
JWT算法/secret空值/iat-exp-nbf/非对象payload由root原security001的45password/37expiry/12signing/83verify收敛；sub的PG宽度由身份140观测收敛，Bearer抽取另属B HTTP R。不得强制str(sub)。
root公开`core.security.access_expires_seconds(value:object)->int|float`，独立执行原响应expiry规则，不匹配7200；签名解析是另一合同，不能合并。

## 3. IdentityStore 与服务（P，A唯一写models/storage_models/store/service）

`PostgresIdentityStore(postgres:PostgresDatabase)`实现`IdentityStore`，复用现资源；以下均async、每动作保留原独立查询/save边界：

| 方法候选 | 返回/参数边界 |
| --- | --- |
| `find_user_by_username(username:str)` | `UserRecord\|None`；仅username+deleted=false，不trim/lower |
| `find_user_by_id(raw_id:object)` | `UserRecord\|None`；仅ID+deleted=false，missing/null/宽sub的TypeORM谓词及BIGINT参数待R |
| `role_codes(user_id:object)` | `list[str]`；已R：保留buildAuthUser原raw ID，missing/null在where.id被忽略后角色JOIN仍传NULL并返回空；不得换成前次读出的canonical user.id。r.status=1，无sort/distinct |
| `save_new_user(values:NewUserValues)` | `None`业务返回；输入仅源create明确字段，数据库默认列留ORM处理，不省掉源save内部查询/reload |
| `find_role_by_code(code:str)` | `RoleRecord\|None`；不筛role.status |
| `find_user_role(user_id:str,role_id:str)` | `UserRoleRecord\|None`；已有关系不分配新ID |
| `save_new_link(values:NewLinkValues)` | `None`业务返回；输入id/user_id/role_id，created_at留DB默认；不把两次save包成事务 |
| `touch_last_login(raw_id:object,now:datetime)` | `None`；原update，不新增deleted/status谓词或affected==0拒绝；ORM updated_at细节待R |
| `user_ids_by_role_code(code:str)` | `list[str]`；用户status1/deleted=false，**不筛role.status**，不sort/distinct |

NewUserValues/NewLinkValues为A局部保存输入，不另造公共HTTP DTO；完整字段/default/TypeORM冲突行为随IS矩阵R后冻结。
`UserService(*,store:IdentityStore,passwords:PasswordCodec,ids:IdGenerator,clock:Clock)`；复用既有`ids.next_id()`/`clock.now()`。
公开async候选：`register(command)->RegisteredUser`、`build_auth_user(raw_id:object)->AuthUser`、`validate_credentials(username,password)->AuthUser`、`assign_role(user_id,role_code)->None`、`touch_last_login(raw_id)->None`、`get_user_ids_by_role_code(code)->list[str]`。
`AuthService(*,users:UserService,tokens:JwtCodec,access_expires:object,refresh_expires:object)`；配置读取由root负责。
公开async候选：`register(command)->RegistrationResult`、`login(username,password)->LoginResult`、`refresh(refresh_token)->LoginResult`、`get_me(raw_id)->AuthUser`、`build_auth_user(raw_id)->AuthUser`、`get_reviewer_ids()->list[str]`。
register保持查重→ID→hash→save user→查role/pair→linkID→save link；login保持验证→touch→access sign→refresh sign；失败不回滚已提交部分。
refresh仅verify阶段捕获并转换401，type检查/用户查库/后续签名在catch外；get_me保留guard之外第二轮查库，角色不缓存。

## 4. HTTP、actor 与reviewer（P，B/C按文件分工）

| 所有者/入口 | 共享签名或不变边界 |
| --- | --- |
| B `identity/guards.py` | `authenticate_request(request)->AuthUser`（async）、`require_any_role(user,roles:Sequence[str])->None`；具体wrapper结构待HTTP R，不预设Depends顺序 |
| B router/DTO | Public坏token不先校验；parser/URI→JWT→Roles→DTO→handler；guard实时调用AuthService.build_auth_user。Auth、documents/reviews路由/DTO及现有`modules/ingestion/router.py`由B独写 |
| C `create_document(..., *, actor:AuthUser\|None=None)` | 保留全部现依赖；authorId/createBy按nullish回退，updateBy随createBy；不强制等于当前用户 |
| C `update_document(..., *, actor:AuthUser\|None=None)` | updateBy显式null/空串保留；仅缺失且actor.userId为JS真值时补。不得改变正文provided标记或旧journal/CAS/postread |
| C `upload_and_create_document(..., *, actor:AuthUser\|None=None)` | 原参数/parse→S3→create顺序不变，只透传actor；B HTTP调用处同步 |
| C `ReviewService.approve(review_id,reviewer_id,reviewer_name,review_comment=None)` | 正常认证候选；reviewer来自actor，name=`realName ?? username`；去掉v6默认审核员，但direct省参/undefined/null先R再定Python默认/sentinel |
| C `ReviewService.reject(review_id,review_comment,reviewer_id,reviewer_name)` | 保留先trim判空和原参数次序；reviewer同上。B只留body reviewComment，身份字段未知400 |

其他publish/archive/save-draft/delete/submit、store、publisher、worker、恢复端口不加actor；不添加所有权筛选、logout/撤销表或“管理员全局豁免”。
只有原五操作加ADMIN/REVIEWER角色要求；其余document HTTP仅JWT。原`GET /`只作为源旁证，是否移植及OpenAPI入口由正式mapping明确。

## 5. app装配与并行冻结顺序（P，root协调唯一写权）

1. root冻结Password/Jwt端口；A冻结identity公开模型/Store/服务签名；B/C仅依这些接口准备各自原采证，不能先用stub声称R。
2. root唯一写config、app/factory/lifespan/transport/error_handlers及显式迁移；复用同一PG/IDs/Clock，不自动建表/seed/另开身份业务池。
3. 候选`IdentityServices(auth:AuthService,tokens:JwtCodec)`由B声明HTTP依赖容器、root构造注入；请求actor仅request-local，容器不存当前用户。
4. factory新增显式`identity_store:IdentityStore|None`注入点；真实数据库模式复用现PG；自定义docstore且无PG时明确未配置，禁止偷偷连默认库或返回假用户。
5. A定义identity错误类，root统一HTTP映射；B不得对整个认证流程blanket401，C不向review store引入identity私表依赖。
6. root/A先约定0003 schema+原seed交付；每次save/显式迁移事务与原独立init.sql不同的工程边界需正式映射和R，不能声称原seed已执行。
7. 各scope源证据→RED→实现→冻结后再装配；改共享签名前先更新唯一mapping并通知消费者，单文件只一名writer。

已R身份公开模型正常六字段与nullable列不变；register的ID/hash/user save/role/link save、login的touch/access/refresh顺序和两save独立事务均已有原SQL依据。证据见[身份归档](../../../tests/fixtures/contracts/v7/identity/README.md)。本版余HTTP中间件顺序、actor/reviewer direct宽度、Python泛型计划/迁移/整版门禁由各scope继续验证；不以本轮原采证提前通过。


## 6. C reviewer 原R后的保存mask收敛

actor原69服务/双库+8Controller观察见[actor补证](actor-mapping.md#7-固定原运行补证与-reviewer-保存列边界先于-python-red实现)及[原证据](../../../tests/fixtures/contracts/v7/actor/README.md)。
reviewer省参/undefined跳过列，null清空、空name保留；pending读取后有并发reviewer改写时，原TypeORM保持该新值，不能复制旧字段模拟undefined。
C在本版窄拥有reviews/service.py及reviews/models.py、reviews/store.py仅本项必要改动（A的identity模型/仓储所有权不变），B仍独写reviews路由/DTO。
ReviewService.approve(review_id,reviewer_id:object=UNDEFINED,reviewer_name:object=UNDEFINED,review_comment=None)；reject(review_id,review_comment,reviewer_id:object=UNDEFINED,reviewer_name:object=UNDEFINED)。正常HTTP身份仍Actor派生字符串，object/默认sentinel为已证JS直接调用宽度，不添加HTTP输入或新业务默认。
ReviewStore.save_review(current,target,*,provided_fields:frozenset[str]|None=None)：None保留v6完整save；集合只排除source undefined的reviewer字段，UPDATE与缺行INSERT均不写未提供列，无额外读取/事务/补偿。
ReviewRecord nullable读字段保持；mask不从body前置猜测，controller仍拒reviewerId/name未知键。共享接口变更先于RED/生产，所有旧golden保持。
