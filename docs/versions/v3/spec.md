# v3 发布与向量索引规格

日期：2026-12-01。状态：**merged，PR6 已合并为 main 27015aee；最终 v3 head43e401f 的 CI46593340215 1516项/0skip/92.90%通过**。

**这是移植不是重写，不许顺便优化；先映射再写代码；不确定先查原项目。压缩上下文必须保留。**

## 固定来源与版本起点

- NestJS v3：`96707be645ed649dbf306b2c8585016dbb4f7ebc`；前版固定v2：`4e4610079bf9fe43d7ee3bf9e2765996556a91e1`。
- 原v3父提交`bb4a0625`与固定v2仅`.env.example`有tree差异，业务源码相同；本版增量以两个固定版本文件树比较。
- Python v3从已合并main `4470019085ff7a713eb7d89c6b75994b6db0c7a2`派生。v2 [PR4](https://github.com/ZKshun/knowledge-hub-fastapi/pull/4)已合并、Issue3关闭，远端v2保留`270a873`；[最终CI](https://github.com/ZKshun/knowledge-hub-fastapi/actions/runs/46573837512)1006 passed/0skip/92.82%。
- 本版[Issue5](https://github.com/ZKshun/knowledge-hub-fastapi/issues/5)；工作树`../knowledge-hub-fastapi-port`，分支`v3`。不改原参考仓库或原main用户未提交资料。
- 先读[总映射](source-mapping.md)、[HTTP/存储映射](http-storage-mapping.md)、[处理管线映射](pipeline-mapping.md)、[MQ/ES映射](mq-vector-mapping.md)、[契约](../../contracts/v3.md)和[计划](../../superpowers/plans/2026-12-01-v3.md)。

## 源码范围

1. 新增`PUT /documents/:id/publish`；仅Draft/Published可发布，重复发布也更新时间并投递。保存PG后读Mongo，再尝试MQ，返回完整文档与正文，不返回任务结果。
2. 同一应用进程初始化RabbitMQ publisher/consumer，保留固定topic exchange、durable queue、routing key、确认发布、内存排队重连及ack/nack规则。
3. 消费ID列表时先按顺序加载整个列表，随后逐文档执行：空正文跳过；非空删旧块→Markdown分块→Embedding→ES bulk。
4. 分块保留原LangChain字面分隔符、JS UTF-16长度、overlap、标题继承及稳定chunkId；不替换为tokenizer。
5. Embedding保留key优先级、默认兼容URL/model/dimensions、分批与并发2、base64 float32响应、原异常/重试分类。
6. ES保留`kh_chunk` mapping、snake_case字段、稳定ID、refresh规则及原失败/部分成功语义。启动health/index失败后降级，不自行后台恢复。
7. 保留v1/v2接口、解析与存储；实际新增配置集中管理，资源在应用生命周期建立/释放。新公开HTTP操作共七项。

## 不增加的行为

原v3没有Outbox、任务表/状态接口、独立Worker进程、DLQ、业务重试队列、消费者幂等记录、向量检索API、Neo4j或全文`kh_document`实现。旧设计的这些扩展不适用于本版，见D040。

发布PG提交后Mongo读取失败不回滚；MQ失败不撤销发布。仅publish触发消息，create/PATCH状态变化/DELETE不自动触发索引或清理。消费不额外过滤Published，不去重IDs。空正文保留旧块；删除后Embedding失败不恢复；逐文档索引失败被捕获后消息仍ack，加载/JSON失败才nack且不重入队。

Embedding key即使MQ/ES都关闭也在应用构造阶段必需。不能为了旧测试方便改变生产默认；旧版测试应明确隔离新增外部资源。

## 验收出口

原版真实HTTP/双库/MQ/ES及本地受控Embedding HTTP采证；Python逐项对比并完成发布→broker→消费→分块→向量→真实ES的闭环。覆盖重复、状态/ID错误、Mongo失败、断线等待、空正文、部分bulk失败、ack/nack及启动差异。模型服务用受控HTTP端点验证协议与重试，不调用收费远程模型，也不将其称为真实模型效果验证。

全部前版回归、Ruff/strict mypy/锁/覆盖≥85%、真实集成/CLI、独立审查、实现学习讲义和云端CI通过后，以关联Issue5的PR合并并保留远端main/v3。本地1516项/92.16%、最终Linux1516项/92.90%、正式CLI与独立审查均通过；PR6已合并、Issue5已关闭，完整记录见验收记录。
