# v7 规格：认证、身份存储与文档操作者

2026-12-02，先行映射已提交，实现与限定验证完成，实现完整Linux3726项已通过，最终资料CI与集成待完成；实际结果见[验收记录](acceptance.md)。Python起点 a9d9a55862e87528975fe3196a04bd644fda6c46，Issue #13。
固定Nest v7：84bc6b1054354b3b5bdff9a24e11f82fdbf07160；比较v6：95917a30f695cb8df97e1f7f0060aeba033b50ab。
v6已验收合并，活动v7从该main创建；先提交映射48c65e96，再按授权导出、采证和实现。
这是移植不是重写，不顺便优化；先映射再代码；不确定先查固定原项目。
专题映射：[身份存储](identity-storage-mapping.md)、[HTTP与守卫](http-mapping.md)、[文档actor](actor-mapping.md)、[密码/JWT](security-mapping.md)。
共享接口由本版独立interface-mapping.md统一；专题中的候选签名与待R门禁不代表已实现。

## 目标与证据层

移植五个auth操作、用户/角色/关系存储、JWT与五路角色限制，并在既有文档流程传递当前操作者。
S=固定应用/DDL/锁源码；D=固定SDK源码与既有Python工程边界；R=固定原真实运行和Python差分。
先行映射时只有S及部分同锁D；随后已完成原构建、R/RED、scope实现与验证。CLI、完整回归与CI等出口以验收记录的实际执行状态为准。
28路径树增量与16新增TS是源码盘点，不是完成度；隔离原构建实际归档68source/181compiled。

## 需求与验收出口

| ID | 必须实现的源行为 | 出口与证据 |
| --- | --- | --- |
| R7.1 | register/login/refresh/me；注册先user.save后assign USER/link.save；login先touch再签access与refresh；me两轮当前用户/角色读取 | 固定原真实HTTP字段/状态/错误、PG阶段、部分保存、token可验证性；不得合并事务/缓存读或添加logout |
| R7.2 | JWT保护既有16文档与me；三个Public auth；恰好五路ADMIN或REVIEWER；当前DB角色而非JWT roles | JSON/URI/JWT/Roles/multipart/DTO交叉失败；token类型、实时删/禁用/撤角色；保留非空err而非统一401 |
| R7.3 | 三表20列、原长度/default/null、partial username unique、pair unique、两FK、原10条seed | 独立PG catalog/约束/SQL/save差分；显式增量迁移、旧v6数据/恢复日志保留、down/up、无版本拒绝接管 |
| R7.4 | bcryptjs3.0.3 hash10/compare；JWT固定锁行为；API expiresIn与SDK expiry分开 | 原SDK源码/版本/hash、固定clock/salt token与密码向量、Unicode/72byte/错误/claims/expiry；之后锁成熟Python库与许可 |
| R7.5 | create/upload作者与审计nullish fallback；PATCH updateBy键存在优先；approve/reject身份取当前用户，body删除两个身份字段 | direct/HTTP/真实PG-Mongo时序与失败；raw/null/空值及source TypeScript注解宽度；保留journal/CAS/恢复 |
| R7.6 | reviewer-ids仅ROLE_REVIEWER关系且user启用未删；权限允许ADMIN/REVIEWER但查询不并ADMIN-only、不筛role.status | 原数组类型/ID/无排序、role禁用差异，与getRoleCodes的r.status1过滤分别证明 |
| R7.7 | 同PG/IDs/Clock与auth配置/装配；历史输入/三管线/包/许可/运维衔接 | 独审、完整回归与≥85%生产覆盖、静态/锁、平台构建、真实TCP登录CLI、exact-head LinuxCI及Issue/PR闭环 |

## HTTP与业务边界

五新操作：POST /auth/register、/auth/login、/auth/refresh，GET /auth/me、/auth/reviewer-ids。
原16文档路径、JSON camelCase和外部字符串ID保留；guard与身份变化按新R承接，不把旧无token成功当新合同。
Public仅放过JWT解析，不免除全局body parser/DTO；具体错误竞争顺序须真实HTTP，不能按Python依赖执行顺序猜。
角色限制仅reviewer-ids、tasks、pending-count、approve、reject；submit/current/history仍只JWT。
不新增作者/团队/公开性/所有权过滤；显式authorId/createBy/updateBy按源优先，不强制当前用户覆盖。
其他publish/archive/save-draft/delete/submit/worker不追加actor，不自动盖Document.updateBy。
ReviewDecision只留可选reviewComment；controller从user传userId和realName??username，空realName保留。
source reviewer参数TS必需不等于JS运行时校验，direct省参/undefined/null边界先原R，不留v6“审核员”默认也不凭注解早拒。

## 存储、原语与工程落点

候选identity模块公开AuthUser六字段与应用用例/store；HTTP负责request actor/guard/DTO，业务不依赖FastAPI/JWT SDK。
复用PostgresDatabase与共享Snowflake/Clock；不得新增身份pool、用户journal、注册补偿/锁/CAS/业务重试。
原SQL三批seed不等于运行时register；原初始化与显式Alembic事务残留分开采证，候选同增量迁移须正式明确。
无启动DDL/seed修复、auto-stamp；已有未版本业务表的拒绝接管范围扩三identity表。
新增JWT_SECRET/JWT_ACCESS_EXPIRES/JWT_REFRESH_EXPIRES；代码默认secret为dev-secret-change-me，非env示例值。
默认access2h/refresh7d；返回expiresIn独立正则计算，签名仍接原配置值，不合并parser或新增配置校验。
JWT/password适配使用成熟库，不手写密码学核心；不把已有Node PG字符串替换无证套入密码/JWT输入。
生产不依赖Node；固定Node/SDK仅隔离采证，原源码/依赖/编译/recipe指纹和许可原bytes完整归档。

## 明确不做与保留边界

无logout、token撤销/黑名单/一次性refresh、session表、Redis、邮箱激活、密码复杂度或大小写归一化。
原注册后role/link失败可残留user，用户名并发最终unique错误不伪装首次409；不修复这些源边界。
保留getRoleCodes与reviewer-ids角色状态筛选差异、角色无额外ADMIN超级通行、JWT verify catch宽度。
保留弱代码默认secret与原seed文本，注释密码需实测，不擅自换hash；不因“安全更好”加入issuer/audience/jti等原无条件。
已接受v1恢复、原v6审核部分保存/Archived直发绕审、三消息/乱序快照/错误吞吐、解析器与对象留存继续保留。
原GET / Hello World只新增Public注解，沿已接受Python文档API范围排除；没有单独D条目，不虚构。
OpenAPI/docs/redoc保持当前Python工程入口行为，不因Nest全局业务guard擅自新增保护或demo健康接口。

## 实施与退出门禁

1. 正式映射与共享签名先提交；固定v7隔离导出/原锁构建，不读真实.env/volumes，原记录绑定source/compiled/SDK/recipe。
2. 每scope原R→有意义RED→最小移植→限定unit/HTTP/实库验证；recipe静态先过，修改后真实重采，旧golden不可覆写。
3. 新授权HTTP覆盖旧body/输入变化，未变消费者历史39消息/40步继续回放；不全局bypass认证掩盖业务断言。
4. 新登录/角色/actor→审核→RAG/Search/KG真实服务链与合成模型；失败/取消/旧恢复、token实时用户变化分别取证。
5. 正式CLI新资源登录并核双库/对象/索引/图/消息/正常关闭，生产与比较器三时刻指纹一致；变更后按指纹重验证。
6. 明确报告所有未测边界；实现与最终资料exact-head CI通过后才验收合并，不预写成功或依靠文件存在推断。
