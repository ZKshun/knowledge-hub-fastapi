# v2 上传解析与 RustFS 规格

日期：2026-12-01。状态：planned，已完成源码映射和52份原版HTTP/双库采集，Python实现未开始。

**这是移植不是重写，不许顺便优化；先映射再代码；不确定先查原项目。**

## 固定来源与前置状态

- NestJS v2：`4e4610079bf9fe43d7ee3bf9e2765996556a91e1`，v1：`f9dfce20ffe798dc35ede0a74219f06bf3d6980f`。
- Python v2 从已验收 main `c5ba6c2e6d48bab68596debd65ece58ab53e17f3` 派生；前置维护 [PR #2](https://github.com/ZKshun/knowledge-hub-fastapi/pull/2) 已合并，[CI](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46556619792) success。
- 本版 [Issue #3](https://github.com/ZKshun/knowledge-hub-fastapi/issues/3)。开发工作树 `../knowledge-hub-fastapi-port`，分支 `v2`。
- 先读[上传/存储映射](source-mapping.md)、[解析器映射](parser-mapping.md)、[契约](../../contracts/v2.md)、[计划](../../superpowers/plans/2026-12-01-v2.md)。这些映射先于任何v2生产实现提交。

## 本版需求

1. `POST /documents/upload/parse`：multipart单文件 `file`，六种扩展名 `pdf, docx, xlsx, pptx, txt, md`；按原字段、校验顺序和错误响应适配。
2. 文件解析为Markdown/原文本，继承各原库的格式与fallback行为。PDF图片经RustFS上传；DOCX图片为内联data URI；PPTX不抽图。
3. 可选RustFS原文件上传。保留七个RUSTFS配置、S3 path style、bucket确认、日期/UUID键名、ContentType/Length、URL。
4. 解析→原文件上传→复用既有create_document创建DRAFT；保存完整正文至Mongo、元数据至PG；保留v1内部恢复。
5. 成功201，仅返回 `documentId/title/fileUrl/fileSize/fileExtension/contentLength/contentPreview/status`；长度和预览按UTF-16。
6. 保留v1五接口、迁移、故障恢复和契约回归；所有新客户端生命周期可关闭，同步解析/SDK不得阻塞事件循环。

## 明确边界

- 不增加数据库字段、附件表、持久fileUrl、异步队列、权限或后续版本功能。
- 元数据只接受 categoryId/teamId/authorId/tags/remark/createBy/isPublic；不允许上传覆盖title/status/content/summary。
- 原版对象上传后若后续失败不会删除对象，不擅自引入对象补偿；PDF单图失败跳过、批量提取失败降级文字。
- 未验证的替代库默认结果不是契约；正文/错误存在差异时先回到原版验证，不能放宽比较器。
- 测试仅用合成内容、独立PG/Mongo数据库和RustFS bucket/卷，不使用参考项目volumes或个人样例。

## 验收出口

上传→解析→原文件/图片→草稿→详情/列表的真实PG/Mongo/S3链路；六格式和损坏/空输入；文件名/Unicode；原multipart/文件大小/字段边界；源证据逐项差分；v1全回归；Ruff/mypy/锁/覆盖≥85%；README正式运行；独立审查；需求实现链路报告；CI成功后关联PR合并并保留远端v2/main。

目前只完成准备，不可称v2 accepted。RustFS开启证据、解析器完整基线、Python实现与本版测试待完成。
