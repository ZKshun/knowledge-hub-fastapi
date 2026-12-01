# v5 三路发布原观测

固定源 `bb867d5e75d1c62d0d25243dd2f636492663b0fa`，Node22.23.2，原锁构建后的真实 Publisher/RabbitMqService/ChannelWrapper 编码。`direct.json` 含65输入与4并发场景；未连接broker，confirm边界受控，不把此记录当真实MQ或HTTP证据。

输入来自未改字节的v4 direct47与length18记录。UUID由真实crypto.randomUUID生成并逐一记录；包括Search构造失败之前生成但未投递的UUID。比较副本只固定UUID，不改golden。真实v5原RAG/Search子消息另与v4逐字节比较，仅替换对应taskId，65项一致。

EJSON严格解析会把原生数值与RegExp还原成不同BSON对象。首次诊断发现这一采集器输入差异，原始失败记录/manifest保留在本地`.local/v5-invalid-publish-001`，不列入正式golden；修正recipe仅恢复原声明的primitive/RegExp身份后，用固定原版重新采集。没有据此修改生产snapshot算法或旧v4golden。

重放到全新空目录，拒绝覆盖任何记录：

```powershell
& D:/lxs-software/nodejs/node.exe scripts/legacy_v5/publish_capture.cjs .local/legacy-v5 .local/v5-publish-replay-new
```

[采集器](../../../../../scripts/legacy_v5/publish_capture.cjs)、共用guard `mq_source.cjs`、输入文件、固定源Git LF hash和实际export/compiled/lock由`direct-manifest.json`与原字节`source-build-manifest.json`绑定。后者保持原CRLF，目录Git属性禁止归一化。SDK补充清单见[MQ说明](../mq/README.md)。
