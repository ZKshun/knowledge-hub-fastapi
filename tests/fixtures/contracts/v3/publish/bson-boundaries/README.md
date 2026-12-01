# 发布/reader BSON 边界补证

独立审查发现两项差异后新增，原 `bson-values.json` 的17样本及其他旧证据保持不变。固定源 `96707be645ed649dbf306b2c8585016dbb4f7ebc`；`manifest.json` 绑定9个真实原HTTP响应bytes、9个原reader/reindexOne输出bytes、输入recipe、采集脚本和原编译JS hash。

所有数据为新建合成文档，限定原3104、PG55432/Mongo57017的`knowledge_hub_legacy_v3`。原publish通过真实服务执行；reader探针使用真实PG/Mongo及原`loadDocumentsByIds`/`reindexOne`，下游记录器只观察delete/chunk是否可达，不伪造加载/分块判断。没有改原源、驱动或持久数据的全局配置。

- 非空/空 BSON Code 都是原JS对象，`content?.trim()`抛错；均未删除旧块或分块。Python Code虽然继承str，也必须遵循此语义。
- Date 10000年、0年、-1年、JS有效上/下限仍返回200与原扩展年ISO字符串；刚超过JS范围的正/负日期返回200/null。
- 原reader能读取所有日期，随后因正文是Date对象而在delete前抛trim错误；不能让Python Mongo解码先抛错而改变整消息加载阶段的确认边界。

`publish_bson_boundaries_capture.py --output <新的空目录>` 是可重跑入口（以`python -m scripts.legacy_v3.publish_bson_boundaries_capture`执行）。它先验证固定原构建，拒绝覆盖已有输出，调用旁边`.cjs`进行原reader探针；UUID/时间是新运行结果，不要求与旧响应字节恒等。

正式真实双库回放为`tests/integration/pipeline/test_publish_bson_boundaries.py`。修复前9行为RED/1hashGREEN；修复后10GREEN。修复只在新publish与reader派生`DATETIME_AUTO`查询codec，保留超范围DatetimeMS用于发布JSON转换；测试显式验证旧collection仍为`DATETIME`。原审查报告和最初3个RED保留在本地`.local/v3-publish-reader-review.md`、`.local/v3-publish-review/`，不覆盖golden。
