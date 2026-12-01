# v5 published reader真实双库原观测

固定原v5 `bb867d5e75d1c62d0d25243dd2f636492663b0fa`，真实TypeORM/Mongoose/原实体及PipelineOrchestrator的两个loader。原PG55432/Mongo57017新命名数据库`knowledge_hub_v5_reader_1796115021408`保留。`original.json`保存10行原seed、Mongo canonical EJSON、实际SQL/参数、每次Mongo查询和三个结果：ALL、IDs、第二Mongo失败。

ALL只published/nondeleted，不过滤isPublic，没有ORDER BY/LIMIT；原列表后顺序读Mongo。IDs包含草稿/归档/status9/重复及合法数值但缺失ID，不加强为published。Code、扩展Date、false、0保留rawBSON；null/缺正文归空串。未对无ORDER BY的数据库自然顺序作跨运行保证。

初次诊断用非数字`missing`触发PG bigint错误，原输出及当时recipe保留`.local/v5-reader-initial-invalid-id`；正式普通缺失样例改为合法但不存在的数值ID，另建库重新采集，非修改生产行为。Windows psycopg异步admin建库与Proactor不兼容的测试setup错误亦不计作有效RED；真正RED是缺list入口的2fail/1pass。

```powershell
# 仅专用回环双库；每次创建并保留knowledge_hub_v5_reader_<timestamp>新库
& D:/lxs-software/nodejs/node.exe scripts/legacy_v5/reader_capture.cjs .local/legacy-v5 .local/v5-reader-replay-new
```

Python `test_v5_reader_db.py`每例创建自己的`knowledge_hub_v5_reader_py_<uuid>`PG/Mongo库，只删除自身新库。以相同seed核对metadata/rawBSON/Mongo顺序及无排序查询。manifest绑定固定源码/原构建/lock/recipe/output；build清单原CRLF保持，未改旧reader golden。
