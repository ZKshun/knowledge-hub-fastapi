# v8 规格：用户角色管理、邮箱激活与密码重置

2026-12-02，状态为merged，最终资料CI5279项/0skip/94.29%通过并已由PR16合并main752fe61f；原v8已固定构建采证，0.8.0完整Linux5279项/94.32%、正式CLI和双平台包门禁通过，详见[验收记录](acceptance.md)。v8从已验收main `bad3e047b8635bb67f32628c6b695a2be0f2ca91` 创建，[Issue15](https://github.com/ZKshun/knowledge-hub-fastapi/issues/15)。固定Nest v8 `7c36ac86e3860f240c0dc9740177c6d505aaff52`，比较v7 `84bc6b1054354b3b5bdff9a24e11f82fdbf07160`。

**这是移植不是重写，不许顺便优化；先产出映射表再写代码；不确定先查固定原项目，仍无答案的关键问题才询问。** 用户已授权持续完成v1–v21、MIT公开仓库和逐版Issue/PR合并推送，不在小阶段询问继续。

## 目标与证据

v7已通过PR14合并，最终CI46817983629为3726pass/0skip/94.17%/352.02秒，main与保留v7同树。v8源增量31路径，新增16项用户/角色操作及4项auth操作，旧21项继续保留；41项业务操作已完成固定原R与Python回放，不因统计补造路由；实际498HTTP证据与完整CLI集合核验见验收记录。

S=固定应用/DDL/锁事实；D=实际同版本SDK或既有Python架构；R=真实运行证据。原映射阶段仅S/D；当前原R及限定Python结果见[验收记录](acceptance.md)，未运行范围不计通过。[总映射](source-mapping.md)、[身份仓储](identity-storage-mapping.md)、[HTTP](http-mapping.md)、[基础设施](infrastructure-mapping.md)、[认证编排](auth-flow-mapping.md)、[迁移](migration-mapping.md)、[共享接口](interface-mapping.md)、[契约](../../contracts/v8.md)共同约束实现。

| 编号 | 原需求 | 必须完成的链路和证据 |
| --- | --- | --- |
| R8.1 | 用户资料/改密、管理员增改删/分页/重置/角色分配 | HTTP/DTO/当前身份→原service/PG逐调用→UserVO；错误竞争、原顺序、部分写入、并发真实差分 |
| R8.2 | 角色列表/详情/创建/修改/删除 | ADMIN边界、list/create省status与get/update含status、关系count后remove、软删用户关系仍阻止删除、raw status错误 |
| R8.3 | 用户统计 | 查user→文档count→独立SUM；按author而非createBy、排除deleted且包含各状态，JS Number精度和并发差异 |
| R8.4 | 注册邮箱激活 | strict开关及有邮箱时user/link先保存→Redis双键→回环SMTP→提示；消费先删键后PG激活，原残留与cleanup错误 |
| R8.5 | 邮箱验证码与密码重置 | 精确PG邮箱查询→Redis lowercase键TTL冷却→6位随机码→邮件；验证→PG改密→DEL，过期/重复/并发/旧token边界 |
| R8.6 | logout和旧身份边界 | 原受保护POST仅返回提示，无撤销；login先status再verified，buildAuthUser/refresh不加邮箱检查 |
| R8.7 | Redis/SMTP/配置/迁移 | 12源配置、实际SDK连接/关闭/错误，仅email_verified增列；旧v7数据/seed/journal、原许可与平台产物 |
| R8.8 | 完整路径与交付 | 真实PG/Mongo/Redis/回环SMTP及既有七服务，正式CLI、完整门禁、验收/教学讲义、关联PR与分支 |

## 保留边界

保留无事务的角色全替换、注册身份残留、Redis双键非原子写删、邮件失败cleanup可能覆盖原错误、重置并发与最后写获胜。不新增outbox、补偿/恢复表、GETDEL/Lua、多步事务、邮件业务重试、token黑名单、邮箱唯一索引、管理员保护或权限扩大。

email_verified为SMALLINT而非bool；源CREATE TABLE IF NOT EXISTS不能升级既有表。Python沿已接受显式Alembic机制新增0004，只增此列默认1；不改0003、不auto-stamp或启动改表。AuthUser与JWT字段不随UserVO扩展；UpdateRole.status仅Optional，不能套用用户status验证。

资料改邮箱不清验证状态、不发新邮件；邮件原text/html/链接拼接保持，不顺便模板化、转义或规范化。模型和SMTP仅回环合成服务，不读真实.env、不调用付费模型或向实际外部收件人发信。已接受v1 CRUD恢复及D039唯一批准的源缺陷修复保留，不扩展到identity/Redis/邮件。

## 退出门禁

映射独审并提交后，才固定原锁隔离构建、绑定source/compiled/SDK/recipe并采R；各scope有意义RED→最小实现→限定验证→独审。recipe原采集前全静态通过，变化后真实重采，旧golden和失败记录不覆写。

完整真实服务suite、0关键skip、覆盖≥85%、Ruff/mypy/锁、许可/RECORD/双平台构建、正式CLI生产与实际比较器三时刻指纹、逐项验收及四部分教学讲义均需真实输出。实现和最终资料精确head CI通过后由关联PR合并，保留main/v8，再从更新main开始v9。
