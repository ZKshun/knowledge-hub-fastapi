# v4 Search 原版证据

原版固定 `3199525bd11e7ea78de1c20217bb0b2ebab44420`，运行导出副本的原编译
SearchIndexService；Node22.23.2 / @elastic/elasticsearch8.19.2 / @elastic/transport8.10.2。
不是 Python 生成的预期，也没有修改原 SDK 或原应用分支。

| 数据 | 范围 | 绑定 |
| --- | --- | --- |
| `manifest.json`列出的50个JSON | 初始化/降级/错误/ID/URI/spread；逐请求method、原URL、UTF8与base64 body、headers；步骤错误和日志 | 固定source、实际export/compiled/lock及recipe SHA256，每文件SHA256 |
| `real-es.json` | 真实ES59200：初始→写→完整替换→重复写→删除→重复删→晚到旧INDEX→清理 | `real-manifest.json` |
| `independence.json` | 同进程分别让Search/Vector health失败，确认另一Client继续请求 | `independence-manifest.json` |
| `error-shape.json` | 原ResponseError.message原样保留object/false，及caused_by字符串组合；index抛出和delete catch分界 | `error-shape-manifest.json` |
| `transport-edges.json` | 初始化/后续请求产品头缺失，299/302成功状态 | `transport-edges-manifest.json` |
| `review-regressions.json` | 独审I1–I3：HEAD302不误建索引、PUT302+Location不跟随、caused_by数组使message转为字符串后的index/delete分界 | `review-regressions-manifest.json` |

本批所有输入均为纯合成数据；没有使用原test-files、真实.env、远程模型或个人数据。
真实ES仅拥有 `v4-search-contract-replace`，首次观测时kh_document不存在，由原服务创建；
结束后只删除该ID，不删除共享索引。真实mapping保存的是首次写入前的9字段mapping；
后续共享实例可增加动态字段，Python测试仍逐字段核对这9个定义，完整文档结果逐值比对。

主50组与独立状态/真实ES固定new Date默认值为 `2026-12-01T00:00:00.123Z`；Date.now继续
走真实时间，不改变SDK重试调度。主50组的日志仅将随机loopback地址替换`<NODE>`，请求headers
仍保留原始地址与SDK身份。Python逐项比较method/path/body原字节、Accept/Content-Type、
异常类型/message及日志；不比较Python与Node运行时身份headers，不将编码路径解码后比较。
补充error/transport探针不对indexedAt断言，保存原错误值及实际请求method/path；其源代码
也没有生成Python预期。

固定原版导出/原锁安装/构建并核对根source-build manifest之后，可在仓库根运行：

```powershell
node scripts/legacy_v4/search_capture.cjs .local/legacy-v4 .local/search-recapture/wire
node scripts/legacy_v4/search_real.cjs .local/legacy-v4 .local/search-recapture/real
node scripts/legacy_v4/search_independence.cjs .local/legacy-v4 .local/search-recapture/independence
node scripts/legacy_v4/search_error_shape.cjs .local/legacy-v4 .local/search-recapture/error
node scripts/legacy_v4/search_transport_edges.cjs .local/legacy-v4 .local/search-recapture/transport
node scripts/legacy_v4/search_review_capture.cjs .local/legacy-v4 .local/search-recapture/review-regressions.json
```

新采集必须写新目录，不覆盖此处原golden。再次真实ES运行时existed会变true、动态mapping
可能扩展，这是环境观测，不得冒充第一次创建证据；脚本会拒绝覆盖已占用的自有ID。
步骤异常来自源调用；日志捕获仅替换Logger方法，不绕过原调用参数中的字符串转换。

Python回放：

```powershell
$env:KH_RUN_VECTOR_ES_TESTS='1'
.venv/Scripts/python.exe -m pytest tests/unit/pipeline/test_v4_search_index.py tests/unit/pipeline/test_v4_search_review_regressions.py tests/integration/pipeline/test_v4_search_es.py -q
```

真实服务为专用ES59201。初始化缺失/create竞态/不合法mapping由真实loopback HTTP控制，
不通过删除共享kh_document制造竞态。Rabbit ack/nack、应用完整生命周期及发布快照由
v4其他专题联合覆盖；直接Search调用记录不冒称consumer已确认。

独审补证由新采集脚本再次运行固定原服务，输出与审查者原Node记录逐字节一致，SHA256为
`cbf8b07e33b9e7c0eed7a66b2705b3ad40c56f8847c65730084740067b8338dc`。三组正式Python
loopback回放先得到3失败、1来源hash校验通过；修正后与既有Search及Vector联合96项通过。
补证比较完整请求序列、原异常类型/message和日志，保留随机节点地址的既有替换；不比较
该探针未固定的indexedAt，也不以最终成功结果掩盖额外请求。原50组及此前补证均未改写。
