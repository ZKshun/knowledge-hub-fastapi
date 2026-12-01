# v3 原版到Python总映射

日期：2026-12-01；固定来源`96707be645ed649dbf306b2c8585016dbb4f7ebc`。**映射先于生产实现，已在cf7b5bf提交。** 下表保留先行职责对应；后续原版实测、补证修订和实现结果见专题映射及[验收记录](acceptance.md)，当前为verifying。

| 原入口/文件 | Python职责与实际位置 | 必须保持的顺序/副作用 | 验证出口 |
| --- | --- | --- | --- |
| document.controller.ts::publish | documents/router.py新增PUT；既有response/transport | 无新body DTO/guard；路径、默认200、原400/404/500外形 | 原HTTP+SQL/Mongo对比 |
| document.service.ts::publish | documents/service.py::publish_document；DocumentStore专用publish方法 | PG查/状态→提交→Mongo读→尝试投递→原saved快照与正文；不走v1跨库mutation恢复 | PG/Mongo故障顺序、重复发布与消息 |
| document-pipeline.publisher.ts | workers/document_pipeline/publisher.py；documents/models.py的DocumentPipelinePublisher协议 | UUID taskId、BY_DOC_IDS、单ID数组；只有publish调用 | 原消息字段与确认/失败 |
| mq.constants.ts/messages | workers/document_pipeline/topology.py、publisher.py及consumer.py | 固定三字段消息与原拓扑名称；不加版本/任务字段 | 拓扑/API读取与消息字节语义 |
| rabbitmq.service.ts | integrations/rabbitmq/适配与生命周期 | 原初始化超时、5秒重连、confirm等待/排队；无prefetch/DLQ；异常nack(false,false) | 真实broker/断线/确认/并发 |
| document-pipeline.consumer.ts | workers/document_pipeline/consumer.py，同进程调用orchestrator | UTF8 replacement→JSON.parse→原宽松type/length检查；成功ack | 原坏JSON、错误shape及ack/nack |
| pipeline.orchestrator.ts | modules/pipeline/orchestrator.py及公开DocumentReader协议 | 先加载全部ID，再逐文档；空正文保留；删旧→分块→Embedding→bulk；每文档catch | 真实双库/MQ/ES副作用及失败 |
| chunking.service.ts + textsplitters1.0.1 | modules/pipeline/chunking.py纯分块算法/async边界 | UTF16 code units、固定分隔符、overlap、首标题继承、SHA256(docId:index) | 固定原JS合成golden |
| embedding.service.ts +锁定SDK | integrations/llm/embeddings.py及同目录HTTP/SDK兼容模块 | key优先级、batch上限10但不取整、并发2、base64、响应数组顺序、原重试 | 受控真实HTTP上游及原SDK记录 |
| vector-index.service.ts | integrations/elasticsearch/客户端与modules/pipeline/vector_index.py | health→ensure；失败降级；删除吞错；bulk部分失败保留已写；不改已有mapping | ES8.17真实mapping/对象/错误 |
| AppModule/PipelineModule/MqModule | app/lifespan.py与现create_app装配 | 不在import联网；key必需；MQ失败阻断启动，ES不可用降级；共用同进程消费 | 正式CLI启动/停止/失败 |
| .env.example/compose/lock | core/config.py、锁、deploy隔离服务 | 新环境名/default/大小写/Number语义；PG/Mongo schema不变 | 原配置运行、安装与CI |

细节分为[HTTP与存储](http-storage-mapping.md)、[处理管线](pipeline-mapping.md)、[MQ/ES](mq-vector-mapping.md)。候选客户端的默认行为不是契约；原SDK与Python不同处需明确适配并以运行证据判定。

## 与既有v1/v2的边界

`DocumentStore.mutate`会先读取Mongo并使用操作日志/补偿，不能直接复用为v3发布。新增专用发布存储路径不继承v1文档锁或pending门禁，只在源规定的阶段操作PG和Mongo，保留当次saved内容引用，不在提交后再次读PG替换响应快照。既有CRUD的已验收恢复协议继续保留。

Pipeline不跨模块访问私有仓储；documents提供公开的只读投影适配。它按源读取元数据及正文，不自动继承v1 get的pending/锁行为或强化Mongo完整性校验。异常和坏记录边界已按专题补证实现；不能用Pydantic预清洗改写原宽松消息形状。

不读取真实`.env`，不调用收费远程模型，不使用原参考仓库运行卷。原版与Python的DB、MQ vhost和ES实例隔离；固定exchange/queue/index名在独立服务范围内保留。后续证据必须记录source、依赖、环境、输入/输出hash和实际副作用，源码推导不当作运行通过。
