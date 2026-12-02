# v6 文档状态与发布审核规格

2026-12-02，阶段 **accepted / 实现Linux完整CI通过，待最终资料head CI与PR集成**。**这是移植不是重写，不许顺便优化；先产出映射表再写代码；不确定先查固定原项目。**

来源为 NestJS v6 `95917a30f695cb8df97e1f7f0060aeba033b50ab`，对比固定 v5 `bb867d5e75d1c62d0d25243dd2f636492663b0fa` 的最终树。Python v6 严格从已验收 main `97f4d5807c079c1028277f40914a3c4738c011ca` 创建；前版 [PR10](https://github.com/ZKshun/knowledge-hub-fastapi/pull/10) 已合并，[最终 Linux CI46619240043](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46619240043) 2401 passed / 0 skipped / 93.71%。本版 [Issue11](https://github.com/ZKshun/knowledge-hub-fastapi/issues/11)，[PR12](https://github.com/ZKshun/knowledge-hub-fastapi/pull/12)已在映射提交后创建并关联 `Closes #11`，现已标记ready，尚未合并。

## 需求与边界

| 编号 | 原版需求 | 本版出口 |
| --- | --- | --- |
| R6.1 | 草稿0、发布1、归档2、待审3；默认开启发布审核 | 创建、发布、归档、保存草稿、PATCH、删除逐状态/开关矩阵；保留原业务错误与操作顺序 |
| R6.2 | 提审、批准、驳回 | 提审先存审核后改文档；决策先存审核结果后查改文档；已处理、缺文档、意见校验及部分持久化符合原版 |
| R6.3 | 审核任务分页、待审计数、当前待审及历史 | 未知非空 status 不筛选、默认 pending、原分页及响应类型；不加文档存在/删除过滤 |
| R6.4 | PostgreSQL 审核表与两索引 | 等价迁移、9列、字符串 BIGINT、DB/应用时钟；无外键、pending 唯一约束或复合审核事务 |
| R6.5 | 文档状态驱动既有三路索引 | 按原入口调用 INDEX/DELETE，含免审创建/正文修改、提审、归档/草稿及删除提前投递；管线自身沿用 v5 |
| R6.6 | 9新 HTTP 与既有7操作、配置和装配 | 路由顺序、DTO/错误/状态码、metadata-only 与空/数字响应、大小写/HEAD/传输及全部旧版回归 |

完整映射：[总表](source-mapping.md)、[HTTP/DTO](http-dto-mapping.md)、[审核持久化](review-persistence-mapping.md)、[文档流程](document-flow-mapping.md)。[契约](../../contracts/v6.md) 与 [计划](../../superpowers/plans/2026-12-01-v6.md) 是实施入口。

## 必须保留的源事实

- `DOCUMENT_REQUIRE_APPROVAL` 缺省 true，只有精确字符串 `'false'` 关闭；原 `.env.example` 没声明该键。需审模式下 Draft/Published 的 publish 转提审，但 Archived 仍直接发布；不能修补此绕过。
- PendingReview 仅禁止传入 title/content，其他元数据仍可改；Archived 实际允许正文修改。PATCH 不允许任意改状态，仅兼容 Published→Draft 和同值。
- 发布返回文档及正文；新增 archive/save-draft/submit/approve/reject 返回文档元数据。原运行已确认当前待审无记录为200空body，待审数量为`text/html`数字，保留该序列化，不以FastAPI默认JSON替代。
- 审核人来自请求，无认证/权限。独立保存可以留下已处理审核和未变文档，普通并发也可能形成多个 pending；不加事务/锁/唯一约束/补偿来消除原现象。
- 新审核路径不套 v1 CRUD 的锁、pending、journal 或恢复；已有 CRUD 恢复保留。DELETE 提前投递和 PATCH 前置状态检查只作用正常请求，不在恢复扫描重发消息。
- 原 pipeline/MQ/解析/S3、包锁、Compose 不变；不新增检索、认证、通知、Outbox、独立 worker、DLQ、业务重试或自动索引恢复。

## 验收条件

所有新路由及状态/开关/DTO分支有固定原源与原运行依据；原 HTTP、SQL/Mongo、三路消息顺序及失败副作用分别对照。至少包含两种审核配置的完整业务链、孤立/已处理审核、无记录计数/当前、分页、非法 BIGINT、并发与第二次保存失败、MQ 失败、Mongo 读取失败；不得用成功响应推断无局部失败。

迁移新空库及从 v5 升级、旧 CRUD 恢复、全真实服务回归、Ruff/mypy/锁、覆盖率≥85%、源码/平台 wheel/第三方许可、独立审查、正式 CLI、Linux CI 全部通过后才 accepted。通过关联 PR 合并、核对 main/v6 远端同树、保护用户改动后从新 main 进入 v7，持续执行至 v21。

映射提交时尚未运行 v6；此后已完成固定原版采证、最小移植、限定回放与正式CLI002独审。Windows完整003为2964项通过/0失败/0跳过/93.49%/984.76秒；其后历史helper两处比较调整另经真实4项通过，CLI143文件指纹仍一致，这些本地运行的时间范围不合并。实现`50a04a80ef899ff56cc006285ce96b229b1bccb2`已提交推送，随后[实现Linux CI46798694652](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46798694652)完整2964项通过/0跳过/94.05%/226.33秒，已覆盖最新helper；静态、锁、源码/Linux wheel、服务关闭及独审全部通过，未关闭问题为0。完整001/002失败记录保留；本版已accepted，最终资料head CI与PR合并仍待完成。各项证据与剩余集成步骤见[验收记录](acceptance.md)，不以源码推导代替运行证据。D039 仍是唯一授权原缺陷修复。
