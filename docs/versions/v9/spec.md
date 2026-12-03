# v9 规格：权限管理与团队管理

2026-12-03，状态为 **accepted：实现、完整Linux8076项、正式CLI及双平台包已验收；最终资料CI/PR集成继续按门禁核验**。先行映射94c793a已提交推送，[PR18](https://github.com/ZKshun/knowledge-hub-fastapi/pull/18)以Closes #17关联。权限402项、团队312项和迁移catalog原R已完成，HTTP/SDK三模式采证及独立证据复核已完成；完成情况以[状态](../../refactor/status.md)为准，不将原版观察数当Python通过数。分支 v9 从已验收 main `752fe61f583a9c6fabea8e863a879b7ad53d1dfe` 派生。[Issue17](https://github.com/ZKshun/knowledge-hub-fastapi/issues/17)记录本版用途。固定 Nest v9 `64dedb2f442aed9d54b15da9877f34f38a256081`，对照 v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`，27个变化路径。

**这是移植不是重写，不许顺便优化。先产出映射表再写代码。不确定先查固定原项目，仍无答案的关键问题才询问。** 用户已授权持续完成 v1–v21、MIT公开仓库和每版 Issue/PR/验收合并推送；只有 D039 PDF共享图片挂起是获准的源缺陷修复。不在小阶段询问继续。

## 范围与依据

S=固定应用、DDL、锁文件事实；D=同版本SDK与已接受Python架构；R=真实运行证据。以下是S/D映射，不把源码推导冒称已通过。入口：[总映射](source-mapping.md)、[权限存储](permission-storage-mapping.md)、[团队存储](team-storage-mapping.md)、[HTTP](http-mapping.md)、[迁移](migration-mapping.md)、[接口](interface-mapping.md)、[契约](../../contracts/v9.md)、[计划](../../superpowers/plans/2026-12-02-v9.md)、[完整链路验证映射](pipeline-verification-mapping.md)。

| 编号 | 原需求 | 必须完成的链路及证据 |
| --- | --- | --- |
| R9.1 | 权限CRUD、分页、列表、子级及树 | 原DTO/guard→PermissionService→同PG；软删/唯一冲突、排序、孤儿/循环、自父级、missing/null/raw值、items-first分页差分 |
| R9.2 | 角色权限与用户直接权限分配 | 原角色/用户边界→校验权限→删除全部旧关联→逐条保存；重复ID、禁用权限、缺用户/角色、并发及部分失败真实对照 |
| R9.3 | 当前身份权限与全局guard | UserService先读取角色，再独立读取直接权限/角色权限/管理员角色；JWT→Roles→Permissions，保留管理员隐式18码、ANY规则与各查询窗口 |
| R9.4 | 团队CRUD、分页、树与详情人数 | TeamService→同PG；无team_code唯一/父级和leader FK；启用树与所有非删除子级阻删的不同过滤，保存后成员删除失败 |
| R9.5 | 团队成员增删与列表 | 原raw数组→用户IN查询/数量判断→逐成员检查保存；重复、已在组、软删/禁用用户、缺团队、竞态/部分写入；列表和count过滤差异 |
| R9.6 | 0005迁移与生命周期 | 新5表38列/6FK/11索引/30seed；保留旧表数据和0001–0004；同PG显式注入、未配置边界、关闭所有权、无新依赖 |
| R9.7 | 历史路径与完整交付 | 原41操作保留，新21操作候选总62；旧认证/激活/文档审核/真实模型合成全链，正式CLI、包/许可、完整CI、独审、教学讲义和PR |

## 必须保持的边界

- 权限与角色是两个连续guard，拥有所需权限不会绕过ROLE_ADMIN限制。Public仅跳过JWT；TeamController的Roles仍生效，`GET /teams/tree`实际可能一直403，必须先原R，不依据curl说明改开放接口。
- AuthUser增加permissions，但JWT claims与签发/刷新机制不增加权限字段。身份查询不得缓存或合并：已有启用角色读取与PermissionService的管理员角色查询分别执行；经角色取得权限的SQL不筛role.status。
- 权限全量替换没有用例级事务、回滚、去重或用户存在性补查；团队添加逐条保存，删除先软删团队再删成员。保留原局部状态，不新增补偿、outbox、重试、锁或幂等设施。
- `permission_code`数据库全局唯一覆盖软删行；team_code不唯一；parent/leader不是外键；permission_type/status/member_role不新增CHECK。对原已有角色删除带来的新FK失败保持原异常，不补清理。
- 原DTO默认、转换、验证顺序以及undefined/null、JS truthiness、Number/字符串比较按源/SDK/R。成员raw数组不先转换为受限 `list[str]`；ID继续字符串对外、真实PG决定BIGINT输入合法性。
- 原无文档团队可见性、自动加入leader、全局权限过滤或新增MQ业务，不提前引入后版功能。v1已接受CRUD journal/CAS恢复保持，新的权限和团队不接入该机制。
- 原package及lock无变更，沿用Python已锁定依赖；生产不依赖Node。模型/SMTP验证仅用回环合成，原参考仓库与用户main改动保持只读。

## 验收定义

完成全部R9项并保存“需求→入口→服务→存储/失败顺序→响应→证据”记录；范围内新旧协议、真实PG/Mongo/Redis/SMTP及文档三管线验证通过。全仓Ruff format/check（check使用 `--no-cache`）、strict mypy、锁检查、完整suite（不得以限定次数相加替代）、覆盖率≥85%、Windows/Linux包内容与许可验证、正式CLI绑定和独立审查均通过，才可 accepted。

映射必须先独审、提交并推送，PR以 `Closes #17` 关联，之后才导出/安装/运行原v9和实现；此前置已完成。最终精确head CI通过再merge；核Issue关闭、远端main/v9保留且同树，保护用户四文件和study后同步本地主分支，再从新main继续v10。Python实现及限定验证已完成；正式CLI002已通过；修后完整Linux CI与双平台包均已通过；最终资料CI和PR集成尚待核验。
