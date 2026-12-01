# v4 MQ 原版证据

固定源 `3199525bd11e7ea78de1c20217bb0b2ebab44420`，Node22.23.2，原锁及编译产物由`source-build-manifest.json`的原始bytes绑定；其内容与根任务`.local/v4-source-build-manifest.json`相同。该文件记录实际导出hash、固定Git blob hash及compiled hash，两者不混用。没有复制真实.env或运行卷。

- `consumer.json`：未修改原consumer的58个输入/双入口观测及原assertTopology的8次声明调用。只替换DI端口并记录输出，不以此声称broker运行等价。
- `broker.json`：原Rabbit服务、consumer、orchestrator、Search与Vector服务，通过真实Rabbit3.13和本地合成HTTP ES端点运行13条消息；记录四binding、实际ack/nack方法/flags与请求。另以门闩证明两个队列和同队列多个delivery在释放前均已开始。HTTP是受控错误端点，不是真实ES存储验证。
- 每份`*-manifest.json`绑定输出、原export/compiled、完整build manifest及采集器hash。broker另绑定原Search/Vector及字节代理源码。代理复用已验收`legacy_v3/mq_proxy.cjs`，只转发/暂存帧或断开自身连接，不记录认证帧，不停止broker。

采集命令为`node scripts/legacy_v4/mq_capture.cjs .local/legacy-v4 <新目录>`及`node scripts/legacy_v4/mq_broker_capture.cjs .local/legacy-v4 <新目录>`。两者先验证固定v4源码构建manifest，拒绝v3目录、错误runtime/字节及已有输出。broker凭据仅由`KH_MQ_MANAGEMENT_USER`/`KH_MQ_MANAGEMENT_PASSWORD`接收，固定回环55672/55673；创建新`mq-probe-v4-original-*` vhost，不改旧vhost。应另将原build manifest逐字节保留到新证据目录；归档不能覆盖本目录golden。

Python回放：`tests/unit/pipeline/test_v4_mq.py`及`tests/integration/pipeline/test_v4_mq_broker.py`。真实回放显式开启`KH_RUN_MQ_TESTS=1`并提供上述合成凭据，使用新`mq-probe-v4-python-*` vhost，测试结束关闭自身连接/代理/HTTP，保留测试vhost。未宣称穷尽网络时序或跨平台调度。
