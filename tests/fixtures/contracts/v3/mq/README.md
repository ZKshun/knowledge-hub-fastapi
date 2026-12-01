# v3 MQ 原版运行证据

固定 Nest SHA `96707be645ed649dbf306b2c8585016dbb4f7ebc`，Node `22.23.2`，原锁 `amqp-connection-manager 5.0.0` / `amqplib 2.0.1`。所有消息、ID 和故障均为合成；原库和 Python 各用 `mq-probe-original`、`mq-probe-python`，不关闭 broker 或修改其他 vhost。

| 归档 | 证据边界 |
| --- | --- |
| `messages.json` | 30 个原 consumer callback 输入、2 个原 publisher 调用、15 个真实 ChannelWrapper JSON 编码；业务 DI 仅记录调用，不由此推导 broker 行为 |
| `broker-002/broker.json` | 正式 broker 对照：完整 body/properties、confirm 等待、不可路由、broker nack、断线与重连、晚注册/替换闭包、消费并发/ack/nack/no-QoS、close/channel error、5 个初始超时参数 |
| `initial.json` | 真实 TCP 首次拒绝/全部拒绝：5 秒重试、总期限、close 时仍未确认的 publish |
| `heartbeat.json` | 8 个 URL heartbeat 值的真实原版 tune-ok/初始化结果，含 0、空、超过服务器值、parseInt 后缀、非法/负值 |
| `provenance.json` | 原导出源/编译 JS/锁文件和被使用依赖实现的 SHA256 |

每组 `*-manifest.json` 绑定证据 bytes、采集脚本和可用的源/编译 hash。Git blob 中源 TS 的 LF hash 见正式映射；本机 `git archive` 导出的 CRLF bytes 是另一组 hash，不冒称二者相等。Python 正式实现不读取这些 expected 输出，也不调用 Node。

根目录 `broker.json`/`broker-manifest.json` 是保留的首次诊断记录，**不作为回归期望**：该版 harness 把 `afterReconnect` 数组按引用保存，随后又追加元素，且对超时 URL 做了端口替换。原首次脚本原文及其 hash 可在 `diagnostics/mq_broker_capture_first.cjs.txt` 核对。正式 `broker-002` 用数组快照并保留原安全错误字符串重新运行采集；没有修改首次记录来制造期望。

## 重跑原版

先按本版源构建记录准备只包含固定原版的隔离目录，并运行其原构建命令。向 shell 注入合成 `KH_MQ_MANAGEMENT_USER` / `KH_MQ_MANAGEMENT_PASSWORD`；可选 management URL（默认 `http://127.0.0.1:55673`）和 `KH_MQ_PORT`（默认 `55672`）。不要把真实凭据写进归档或命令日志。以下从 Python 项目根运行，所有输出使用**新的空目录**，采集器拒绝覆盖已有证据：

```text
node scripts/legacy_v3/mq_messages_capture.cjs .local/legacy-v3 .local/mq-recapture/messages
node scripts/legacy_v3/mq_broker_capture.cjs .local/legacy-v3 .local/mq-recapture/broker
node scripts/legacy_v3/mq_initial_capture.cjs .local/legacy-v3 .local/mq-recapture/initial
node scripts/legacy_v3/mq_heartbeat_capture.cjs .local/legacy-v3 .local/mq-recapture/heartbeat
```

broker 脚本建立专属原版 vhost；后两项在它完成后执行。代理只暂存 confirm 或关闭自己的 TCP 连接；不篡改原应用/SDK，不记录 AMQP SASL/auth 帧。初始拒绝探针有本地 TCP gate；源返回值与代理注入条件分别记录。时间/UUID 不求重跑字节恒等，正文、消息字段、结果、顺序以及约 5 秒重连窗口按专门断言核对。

## Python 回放与限制

设置 `KH_RUN_MQ_TESTS=1` 及上述合成凭据，然后运行：

```text
python -m pytest tests/unit/pipeline/test_pipeline_messages.py tests/unit/pipeline/test_mq_client.py tests/integration/pipeline/test_mq_transport.py -q
```

其中消息测试直接以原版 bytes/callback 观测作 expected，broker 测试使用真实 RabbitMQ 与同类 TCP 故障屏障。SDK 默认的额外 priority/message_id 已经完整属性 RED 检出后适配；heartbeat 5 项 RED 也经原版 8 样本回放核对。普通 channel 加单重连 loop，不使用 robust 的额外 QoS/自动 channel 恢复。

未把本组范围扩大为任意故障保证：原 wrapper 在其他错误回调顺序下的条件重排、操作系统 TCP 黑洞/心跳失联的精确发现时间、所有可能的浮点数最短十进制格式，以及关闭时正在运行的复杂业务处理，均不由这些样本宣称穷尽等价。未确认已到 broker 的消息在本次 TCP 断线观测返回 false；断线后才排队的消息等待重连，二者不同。进程崩溃不会持久保存内存等待消息，没有 Outbox/DLQ/去重/补偿。
