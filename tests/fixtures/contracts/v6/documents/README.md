# 固定v6文档状态/副作用原证据

固定NestJS源 `95917a30f695cb8df97e1f7f0060aeba033b50ab`，Node22.23.2/pnpm12.5.1原锁构建52源/133compiled。S映射先以0d7de573提交，以下为随后实际运行记录。原仓库未修改；无收费模型/图写入。

| 档案 | 实际边界/数量 |
| --- | --- |
| direct.json | 未改DocumentService、Publisher/Rabbit/ChannelWrapper，受控PG/Mongo/review/confirm端口187条观测；非HTTP/SQL证明。181条用于方法回放/精确三路bytes与日志，余6条见下方限制 |
| metadata.json | TypeORM/PostgreSQL+Mongoose/Mongo真实新库4条：非规范ID/raw状态9、缺失metadata、raw Code、整entity差分save及commit |
| storage.json | 真实原DocumentService/TypeORM/Mongoose双库28条状态/失败观测，原Publisher三路编码；pg-save/mongo-get/mongo-update故障显式局部proxy注入，不是全服务断电 |
| gates.json | 实际原DocumentService/Publisher/Rabbit/ChannelWrapper四个三confirm边界gate：删除写前、归档写后、直接发布/免审创建保存后等待；持久化/confirm端口受控，不冒充真实AMQP确认或Node取消语义 |

每份manifest绑定原输出、recipe、document_source guard、固定Git LF hash及完整原export/compiled/package/lock构建清单。source-build-manifest.json保留真实原CRLF，目录.gitattributes明确-text，不能stage时归一化再改hash。输出append-only，脚本拒绝已有记录；重新采集须选择全新目录。

## 两个层级的限制

直接em.save替身不模拟真实PG的NOT NULL约束，title:null且原状态0/1/2的双配置6条观察是该受控边界的真实结果，**不作为真实SQL成功oracle**；它们仍原样保留/hash绑定。storage.json另以真实PG补齐这6条500，Python对照真实约束结果；不改原direct记录或把原错误重写成推导expected。Pending状态的title:null仍属于状态检查先于PG的真实应用分支，在181回放中严格验证。

Direct时钟比较使用record中PG保存前捕获的publishTime，包含保存随后失败的情况；UUID比较副本固定为原已记录的UUID。普通400/404的message严格比较，未知500的原name/message完整保留在原档，Python对照公开500分类及副作用，不要求Python模拟Node内部异常类。三路wire完整bytes另严格比较；metadata raw BSON属性tag与真正MQ/HTTP序列化阶段区分。

真实双库与受控trace互补。metadata-only PATCH保留PG提交后读取；summary/content写在Python继续已验收v1 journal/CAS/补偿，公开body/version严格核对。remove Mongo失败的源PG已删而Python回滚、SQL失败后源正文可能已改而Python保留/恢复是D011/D025既有接受边界，测试分别断言，不归一成同一结果。私有operationId只在验证对应operation UUID/rollback屏障后剥离，未忽略正文或公开版本。

## 隔离资源与复放

真实原库均保留：metadata用knowledge_hub_legacy_v6_document_1796120604865；storage用knowledge_hub_legacy_v6_document_1796120956935，同名PG/Mongo，回环55432/57017。storage脚本只在自己新建timestamp库重置自身seed；不触主HTTP/A审核库或旧volumes。Python每例新knowledge_hub_v6_document_py_<uuid>库并只清理自身新库。根的真实broker/完整HTTP/图/CLI另有证据，不能从本目录推断。

```powershell
& D:/lxs-software/nodejs/node.exe scripts/legacy_v6/document_capture.cjs .local/legacy-v6 .local/v6-document-direct-new
& D:/lxs-software/nodejs/node.exe scripts/legacy_v6/document_metadata_capture.cjs .local/legacy-v6 .local/v6-document-metadata-new
& D:/lxs-software/nodejs/node.exe scripts/legacy_v6/document_storage_capture.cjs .local/legacy-v6 .local/v6-document-storage-new
& D:/lxs-software/nodejs/node.exe scripts/legacy_v6/document_gates_capture.cjs .local/legacy-v6 .local/v6-document-gates-new
```

真实双库两脚本需专用回环服务与synthetic kh_test/local-contract-only角色；无隐式.env。源recipe不能改用v5 dist。source guard先核全部52源/133编译与固定commit/runtime，才运行应用代码。
