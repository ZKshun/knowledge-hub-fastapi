# v5 三队列原观测

固定源 `bb867d5e75d1c62d0d25243dd2f636492663b0fa`、Node22.23.2、pnpm12.5.1固定锁构建。`consumer.json`：原消费者96种原始字节/回调/日志结果，以及三组声明的12次调用。`broker.json`：真实隔离RabbitMQ管理面6binding、12KG投递的ack/nack及flags、三队列4个delivery在gate释放前同时进入。没有QoS/prefetch；拒绝的delivery不重入队。

源broker vhost为`mq-probe-v5-original-1796114584143`，Python每次新建`mq-probe-v5-python-<uuid>`。测试仅使用专用回环55672/55673和合成凭据，保留vhost；不操作其他vhost/容器。broker证据使用真实原Rabbit/consumer/orchestrator，但数据库和Graph是记录DI端口，不能宣称Neo4j或完整发布链路已验证。Python相同边界回放另在`test_v5_mq_broker.py`。

```powershell
& D:/lxs-software/nodejs/node.exe scripts/legacy_v5/mq_capture.cjs .local/legacy-v5 .local/v5-consumer-replay-new
# 仅专用回环broker；须显式设置KH_MQ_MANAGEMENT_USER/PASSWORD合成凭据
& D:/lxs-software/nodejs/node.exe scripts/legacy_v5/mq_broker_capture.cjs .local/legacy-v5 .local/v5-broker-replay-new
```

每个manifest绑定raw输出、Git LF源码hash、实际原构建/lock、guard/recipe及consumer的v4输入字节；broker另绑定原AMQP代理。`source-build-manifest.json`保留原CRLF，目录Git属性禁止归一化。

`dependencies.json`是采集后对同一固定安装的补充SDK字节盘点，明确不是采集当时额外日志：amqp-connection-manager5.0.0、amqplib2.0.1、typeorm0.3.27、mongoose9.7.4的JS/包元数据hash，recipe与输出hash由证据测试绑定。固定锁/构建绑定与正式原始记录分别保留；未改SDK或生产依赖。SDK许可沿用前版既有归档，应用衍生代码许可由版本公共notice统一更新。
