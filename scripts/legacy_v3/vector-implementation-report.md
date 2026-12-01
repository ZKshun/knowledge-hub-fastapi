# v3 Elasticsearch 限定实现记录

2026-12-01；先映射提交 `cf7b5bf`，后固定原证据与RED，随后实现。未提交、未切分支、未跑全套。写入仅本任务拥有的ES integration、pipeline/vector_index.py、vector测试/recipe/合成证据；根任务同时改动的其他文件不属于本报告。

## 实现与来源

- 原应用 `96707be645ed649dbf306b2c8585016dbb4f7ebc:src/pipeline/vector-index.service.ts`，原bytes SHA256 `5d9a6b4915fad186b293b46a5c101c91fee99ed8efbb41b86d2a77334dea6ab2`。
- 原固定 Client8.19.2 / transport8.10.2；Python锁定 Client8.19.0 / transport8.17.1 / aiohttp3.14.5，由根安装/锁定。
- `modules/pipeline/vector_index.py` 保留 kh_chunk 业务mapping/字段/null/embedding省略/每块时刻、health→exists→create、既有mapping不更新、删除吞错、非空bulk前再次ensure、refresh=true、部分成功不回滚和精确N条异常。实现models.VectorIndex协议；不增加后台恢复、检索、任务表或补偿。
- `integrations/elasticsearch/client.py` 管基础客户端/JSON编码/transport：600秒有效期限、3retry、timeout不retry、只502/503/504 retry、单node连接错误equal-jitter、原POST bulk。关闭aiohttp单session的内部幂等断线重试，防止4次变8次；不修改全局库状态。
- ES disabled/init降级只跳过ES方法，上游Embedding由既有管线继续。Client构造在try外；health/index错误置空不恢复。Python被丢弃的失败client会显式close，释放aiohttp资源，close错误只日志；这是Python资源生命周期适配，原源丢弃client时并未显式close，不伪称该处源已清理。CancelledError不被异常降级吞掉。

公开构造为 `ElasticsearchVectorIndex(*, enabled:bool, node:str, embedding_dimension:float, clock:Clock|None=None)`；公开异步 `initialize/close/delete_by_doc_id(DocumentId)/index_chunks(Sequence[DocumentChunk])`。Clock复用core/clock.py，数据类只读导入另一任务的models.py。

## 原观测与RED→GREEN

1. `vector_capture.cjs`执行原service+真实原SDK，17份HTTP观测保存完整method/URL/headers/body/步骤/时间。只有合成loopback server；固定时钟已声明。正常/缺索引/race/create失败/delete失败与missing/bulk部分与空错误列表/非有限向量/429/500/502/503/504/socketreset/timeout均有原记录。
2. 先前只读映射误把Transport自身30秒当应用值；30秒后仍等待的真实probe促使追查Client8.19.2覆盖为600000ms。effective-options.json同时保存有效symbol与Client源码hash；原timeout最终自然结束，elapsed约613.3秒，**仅一次请求**。已立即通知根修正正式映射；没有缩短源期限冒充原行为。
3. 测试fixture路径修正后，10项明确断言VectorIndex尚未实现而RED；实现后又发现Python bulk PUT而原POST，源wire RED驱动最小transport改method。16项应用/状态重试测试GREEN。
4. 真实socketreset RED出现8次请求而原4次，另numeric RED出现1e-06而原0.000001；最小禁用aiohttp隐藏retry、实现原equal-jitter、按原数值/代理字符观测编码后GREEN。numbers.json含12项原Serializer输出，编码字节逐项一致。
5. 原service直接接收5组受控bulk返回：error={}须计1、index=null须跳过、errors=[]进入失败分支。Python先RED计0，按JS JSON值truthiness修正后GREEN。
6. 原真实ES59200按唯一UUID合成doc写2块，再1合法/1错维partial，成功块覆盖、失败块旧值保留，抛精确1条；随后按该ID删到0。Python59201原样重放mapping/settings/每阶段hits通过，另验证不同配置维度不会更新既有mapping。两端均不删除索引/其他文档，保留kh_chunk供根任务继续。

## 最终限定验证

```powershell
$env:KH_RUN_VECTOR_ES_TESTS='1'
.venv/Scripts/python.exe -m pytest tests/unit/pipeline/test_vector_index.py tests/integration/pipeline/test_vector_es.py -q -p no:cacheprovider --tb=short --cov=knowledge_hub.integrations.elasticsearch --cov=knowledge_hub.modules.pipeline.vector_index --cov-report=term-missing --cov-fail-under=85
```

**23 passed，0 skipped，11.91秒；限定模块分支覆盖95.98%。** 包括原archive/hash、原HTTP结构/应用异常、状态retry/断线退避、数值字节、600秒有效选项/缩短单次timeout不retry、真实初始化取消与释放、真实ES结果。

Ruff format/check：本任务6个Python文件通过；strict mypy：ES integration两文件+vector_index.py共3source通过；git diff --check通过；vector_verify.py验证27份原观测/recipe artifact hash。AsyncTransport继承的同步Transport类型签名导致上游同样使用override抑制；本适配仅在该async override处保留窄 `type: ignore[override]`，不全局放宽mypy。

全版回归、Linux CI、HTTP/MQ→Embedding→ES完整集成及独立审查未由本任务执行。未覆盖全部IEEE754最短表示、损坏响应/多node/TLS/代理故障，不宣称通用客户端完全复刻或跨平台已验收。尚未执行的恢复/close二次异常注入是覆盖未达100%的主要边界；没有为凑覆盖添加生产分支。

## 许可移交根任务

equal-jitter公式与触发条件按固定 `@elastic/transport8.10.2 src/Transport.ts` 改写（Apache-2.0）；代码已有来源注释。需根统一在THIRD_PARTY_NOTICES与许可manifest登记，本文不改全局许可文件。

原npm包完整LICENSE路径：`.local/legacy-v3/node_modules/.pnpm/@elastic+transport@8.10.2/node_modules/@elastic/transport/LICENSE`，SHA256 `152e37978dea1cb80edfeea42558a8a6b70c87b7fef86aca12cf0f04af399bb4`；包根另有NOTICE.txt（根任务已确认，将按原字节统一归档）。版权源头为Elasticsearch B.V. and contributors，源标记SPDX Apache-2.0。官方固定源：[Transport.ts](https://github.com/elastic/elastic-transport-js/blob/v8.10.2/src/Transport.ts)。Python SDK依赖自身许可随发行包保留；本任务未复制其完整transport实现。

## 独立审查 I1/I2 修复（2026-12-01，后于上方初始记录）

审查报告 `.local/v3-es-app-orchestrator-review.md` 给出2项Important，根任务随后授权
原审查者转实施者，仅修ES传输。先追加 `docs/versions/v3/mq-vector-mapping.md`
的固定原源码/实际HTTP证据，再补RED和实现；app、编排、日期、MQ、Embedding及
documents均未在本轮修改。修复待另一代理独立复审，不由实施者自行关闭发现。

- I1：固定UndiciConnection.js:45–49/106–129/174–211区分headers deadline与
  body idle timeout，body错误进入ConnectionError重试。新增局部 `http_node.py`
  以固定Python SDK的TLS/headers/日志/资源骨架适配这两阶段；600秒同时绑定client
  与node，headers timeout仍不重试，body读取错误进入现有单层retry，取消不吞掉。
- I2：同一源pool明确connections=256/pipelining=1。client显式256，且每node独立
  aiohttp connector的总上限从默认100绑定到256，避免只改per-host仍被100截断。

正式 `vector_timeout_shapes.cjs` 对真实固定原SDK重新采3个随机loopback端口case：
持续body成功1次、第一次body停滞后成功2次、16并发最大16；前两例仅诊断构造参数
缩放到80ms，第三例仍600000ms。归档 `timeout-shapes.json`（SHA256
`74c3250ab43badc19aeeae1887a2b46d6af7c15d28833ae0427f8bd034e1a5f6`）
与独立manifest。recipe hash为
`d7219843d44a1a44200a2a3b1a27baeb3f8e40e0953c5b37e5a9dbff0397aac3`；
3个实际SDK源hash重新核对一致。没有改此前17份HTTP及27份supplement artifact。

新5项初跑 **4 failed/1 passed，1.68秒**：持续body和停滞body均误报单次
ConnectionTimeout，16并发被限为10，node期限仍10秒。修复后新5项+旧22单元
27 passed，12.26秒。另补响应体读取中取消回归，最终联合真实ES命令：

```powershell
$env:KH_RUN_VECTOR_ES_TESTS='1'
.venv/Scripts/python.exe -m pytest tests/unit/pipeline/test_vector_index.py tests/unit/pipeline/test_vector_timeout_shapes.py tests/integration/pipeline/test_vector_es.py -q --cov=knowledge_hub.integrations.elasticsearch --cov=knowledge_hub.modules.pipeline.vector_index --cov-report=term-missing --cov-fail-under=85
```

**29 passed、0 skipped、14.03秒，限定分支覆盖92.80%。** 日志
`.local/v3-es-fixes-final.log`；Ruff format/check共7文件通过，strict mypy共4source
通过，旧vector_verify.py验证27份artifact；新manifest/recipe在新测试内独立验证。
mapping唯一Python代码围栏已单独通过Ruff格式化，git diff --check通过。
本轮未跑整套/CI，未扩大到TLS/代理/多node等未验证SDK路径；固定600秒自然header
hang仍引用此前原记录，不宣称本轮重新等待600秒。

新增局部request adapter确实派生自 elastic-transport-python8.17.1 的
`_node/_http_aiohttp.py`，文件已标原版本/Apache-2.0/修改日期/总notice路径。
Python包LICENSE SHA256
`5df2a0d87d6c562f0ea11c688ac52532aa28d744cabc7994ff0537f64b3b3320`，
NOTICE SHA256 `d018ed16600a32cad3d8b84916df83efe903550aab2f5ebbea4f0aabd4ad283d`；
根任务已接收并按原bytes登记许可/NOTICE，本轮未改根许可文件。
