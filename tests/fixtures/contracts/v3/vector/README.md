# v3 VectorIndex 原版证据

固定 Nest 提交 `96707be645ed649dbf306b2c8585016dbb4f7ebc`；输入仅代码内合成数据，未读取真实环境或文档。`manifest.json` 保存源 TypeScript 原始 hash、原 SDK 版本、recipe hash，以及17份受控HTTP观测的原始JSON hash。`supplement-manifest.json` 覆盖所有JSON与5份Node recipe；`scripts/legacy_v3/vector_verify.py` 独立验证字节完整性，不导入Python实现。

- `vector_capture.cjs`：从已固定的 `.local/legacy-v3` 读取原 TS、用其锁定 TypeScript即时编译，只替换配置与时钟，执行原 service 和真实 Node SDK。每case使用自身随机loopback HTTP端口；原请求method/URL/headers、UTF-8与base64 body、步骤返回/异常及时间原样记录。服务响应定义完整保留在recipe。平台 User-Agent、随机端口和计时是观测，不宣称跨平台恒定。默认16例；`--timeout` 第17例真实等待600秒（只有一次请求），不会缩短原超时。
- `effective-options.json` / `vector_options.cjs`：直接读固定Client实例的有效symbol选项；Client8.19.2覆盖Transport的30秒默认为600秒，maxRetries3/retryOnTimeout=false/compression=false。保存Client源hash；不发HTTP。
- `numbers.json` / `vector_numbers.cjs`：固定原Transport Serializer真实输出，含科学计数阈值、负零、非有限数及未配对代理字符；12项，不是Python生成的golden。
- `bulk-errors.json` / `vector_bulk_errors.cjs`：原VectorIndexService接收5组受控client返回，验证JS truthiness、只计index.error与精确应用异常。此组不是broker/真实ES运行，不冒充真实ES错误响应。
- `real-es.json` / `vector_real.cjs`：独立原ES8.17 `127.0.0.1:59200`，源service原mapping/4维向量。仅写随机 `v3-vector-probe-<UUID>` 文档：0→2块→部分失败（1成功覆盖、1旧块保留）→按该ID删到0。保留完整mapping/settings及各阶段hits，不删除索引或他人文档。所有时间固定为 `2026-12-01T00:00:00.123Z`，其余ES服务端metadata保留原值。

重放命令（需要已导出并安装原锁；不由脚本安装依赖）：

```powershell
node scripts/legacy_v3/vector_capture.cjs .local/legacy-v3 <全新归档目录> --timeout
node scripts/legacy_v3/vector_options.cjs
node scripts/legacy_v3/vector_numbers.cjs
node scripts/legacy_v3/vector_bulk_errors.cjs
node scripts/legacy_v3/vector_real.cjs
.venv/Scripts/python.exe scripts/legacy_v3/vector_verify.py
```

options/numbers/bulk/real recipes写本目录；不要用重采结果覆盖既有golden。需要更新时先使用新的独立归档目标或保留旧观测并审查差异。真实ESrecipe拒绝非4维既有mapping，并在finally仅按自己生成的ID清理。

Python限定测试比较HTTP method/path/完整JSON或NDJSON结构、应用异常与真实ES持久结果；数字/代理字符12例比较编码字节。不声称17份带平台headers/计时的JSON逐字节可重现，也不声称穷举所有IEEE754最短表示、损坏响应/代理/TLS/多node故障。

## 响应体超时与连接数补证

`timeout-shapes.json` 是固定原SDK的3份新真实loopback HTTP观测，使用
`scripts/legacy_v3/vector_timeout_shapes.cjs`，由独立 `timeout-shapes-manifest.json`
绑定JSON与recipe字节。原记录另保存Node版本、固定v3提交、Client/Transport/
UndiciConnection三个实际依赖文件hash。原17份HTTP及此前supplement字节保持不变。

```powershell
node scripts/legacy_v3/vector_timeout_shapes.cjs .local/legacy-v3 <全新JSON目标>
```

recipe拒绝覆盖已有目标，也不安装依赖。前两例明确仅把Client构造的requestTimeout
缩短为80ms：每30ms传一段、总长约210ms的body成功1次；第一次body停滞、第二次正常
则按ConnectionError重试后成功2次。第三例保留600000ms默认，对同一node并发16次，
原最大并发16。elapsedMs保留真实观测，不作为精确时间golden；这组不冒充自然600秒
超时的新采证。原自然headers timeout仍在既有17例内。

`test_vector_timeout_shapes.py` 比较响应值、请求数和最大并发，并核对原固定源码的
每node256连接配置（含aiohttp connector全局上限），另验证client/node均600秒与
响应体读取中取消只发1次、直接传播并释放session。新manifest/recipe有独立hash回归；
`vector_verify.py` 仍验证此前27份原artifact，不把新增补证伪称已由旧manifest覆盖。
