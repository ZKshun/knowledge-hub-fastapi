# 固定 v4 发布与删除证据

源提交 `3199525bd11e7ea78de1c20217bb0b2ebab44420`；Node 22.23.2、pnpm 12.5.1。
`build-manifest.json` 绑定46源/112编译文件。源 export 的 CRLF 与 Git blob LF 分别保存 hash；
采集器校验实际源码、编译产物及版本后才加载原 dist，没有将 v3 产物改名。

| 文件 | 原运行边界 | 数量 |
| --- | --- | --- |
| direct.json | 固定 Publisher + RabbitMqService + 锁定 ChannelWrapper JSON 编码；confirm channel 受控 | 47值、4并发屏障 |
| length.json | 固定 Publisher + 锁定 ChannelWrapper；BSON length/数组的原 JS 关系比较 | 18值 |
| http.json | 原 HTTP3105 + 真实PG/Mongo + 真实Rabbit交换机副本 | 55操作、88消息 |

每组独立 manifest 绑定原始 JSON、采集 recipe、build manifest；HTTP还绑定输入重建helper。
所有 golden 是原输出字节的直接复制，不能用 Python 结果重生成。记录有 UUID/日期/合成ID，
重采使用新路径，不要求第二次随机运行与第一次整份文件相同。

在已经按原锁构建并验证的独立源 export 上，从仓库根目录运行（输出必须是新文件）：

```powershell
node scripts/legacy_v4/publish_capture.cjs .local/legacy-v4 .local/v4-source-build-manifest.json .local/new-v4-publish-direct.json
node scripts/legacy_v4/publish_length_capture.cjs .local/legacy-v4 .local/v4-source-build-manifest.json .local/new-v4-publish-length.json
.venv/Scripts/python.exe -m scripts.legacy_v4.publish_http_capture --output .local/new-v4-publish-http.json
```

HTTP recipe 使用 `launch.py` 的专用合成库配置和 source verification，不读取实际 `.env`。
每次创建新文档；exclusive/autodelete queue 只观察本轮ID的交换机副本，不从业务队列消费，
不删共享索引或旧数据。HTTP原记录包含请求、响应bodyHex、PG/Mongo前后与MQ原bytes。

Python回放固定原 task UUID；HTTP回放对各运行自己生成的 `updatedAt` 做有界时间断言后，
仅在比较副本中替换该值。其余消息bytes/原HTTP形状/数据库字段仍比较；原文件不改。
PythonHTTP回放的消息端点是编码记录器，真实broker端到端由独立v4 E2E负责。

`delete-mongo-error` 明确保留已验收v1存储差异：原版PG已经提交删除，Python既有恢复协议
在Mongo错误后保持未删；该例分别断言预期PG状态、共同500和零新消息，不掩盖差异或改写v1。
直接采集初次字段name覆盖错误与HTTP初次坏content_id唯一约束冲突均未作golden；修正recipe
后重新运行全组，只归档成功完整记录。
