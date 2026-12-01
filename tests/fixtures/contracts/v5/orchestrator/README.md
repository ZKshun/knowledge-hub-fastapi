# v5 KG编排原trace

`original.json`为固定原v5 `bb867d5e75d1c62d0d25243dd2f636492663b0fa` 的68项实际PipelineOrchestrator调用。覆盖四类type与15种ids形状、DELETE中途失败、PG/Mongo/batch失败，以及未知type的bad-toString日志转换。数据库/Graph使用记录DI，观测完整load先于batch、顺序删除、重复/草稿/归档及错误传播；不冒充真实SQL/Bolt或收费模型。

```powershell
& D:/lxs-software/nodejs/node.exe scripts/legacy_v5/orchestrator_capture.cjs .local/legacy-v5 .local/v5-orchestrator-replay-new
```

manifest绑定固定Git LF/source export/compiled/原lock、recipe/guard与raw输出。`source-build-manifest.json`保持原CRLF。真实双库补充见[reader](../reader/README.md)，真实broker确认见[MQ](../mq/README.md)，原v3/v4证据未改。
