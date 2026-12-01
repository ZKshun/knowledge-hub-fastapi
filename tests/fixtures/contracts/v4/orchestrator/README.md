# v4 编排原版证据

固定源 `3199525bd11e7ea78de1c20217bb0b2ebab44420`，原build指纹为相邻`../mq/source-build-manifest.json`。使用未修改的原compiled PipelineOrchestrator，DI只提供记录/失败端口；不以这些trace代替真实数据库、broker或ES测试。

`original.json`保存99例新RAG DELETE及Search INDEX/DELETE/unknown输入、JS真值、undefined/null、坏length/不可迭代值、重复/顺序及异常传播。`warnings.json`是后续独立审查M1补充的7例direct协议日志插值失败；原99不改。包括未知type或缺snapshot分支中bad-toString值，即使Logger关闭，模板求值仍先抛TypeError；这不等于新增HTTP差异。

采集器为`scripts/legacy_v4/orchestrator_capture.cjs`和`orchestrator_warnings.cjs`，共享`mq_source.cjs`固定源码/runtime/build guard。运行`node <采集器> .local/legacy-v4 <新目录>`，拒绝已有输出；每份manifest绑定原export/compiled/锁、build manifest、harness和输出hash。Python在`tests/unit/pipeline/test_v4_orchestrator.py`回放，元证据由`test_v4_mq.py`校验；旧v3 original不覆盖。
