# v2 原版契约证据与重采集

固定 Nest SHA：`4e4610079bf9fe43d7ee3bf9e2765996556a91e1`。这是移植不是重写，不许顺便优化；先映射再代码；不确定先查原项目。此记录只描述原版观测和采集工具，不代表 Python v2 已验收。

## 已保存的证据

`tests/fixtures/contracts/v2/http/` 的52例均来自真实原版 HTTP、GET、PostgreSQL/MongoDB。状态分布为201×20、400×28、500×2、413×2。每例请求通过base64或repeat-byte规则恢复后逐字节长度/SHA256核验；成功关联上传documentId、GET id/contentId、PG id/content_id和Mongo documentId/_id，正文按UTF8 surrogatepass SHA256、UTF16单元长度与200单元预览核验；失败双库计数净变化为0。只对生成ID和时间作后续差分绑定，不能放宽错误消息/数组顺序。

`tests/support/v2_evidence.py` 提供 `load_http_cases(root=None)`、`build_request_body(case)` 和 `content_facts(text)`。加载器拒绝文件hash错误、Windows大小写折叠后重名、非法生成规则、源SHA或lock关联错误。multipart构造保留字段/文件顺序、UTF8字段名、原始filename字节、boundary、CRLF与末尾是否存在。它不调用生产实现产生期望。

`tests/fixtures/contracts/v2/compiled-tree.json` 是独立补证：2026-12-01 review后，使用固定源码与原锁，在独立outDir运行manifest记录的TypeScript命令，将全部24份JavaScript与采证时保留的原dist逐字节比较，结果相同。它覆盖controller/service/DTO/storage等完整执行树；这是当前独立重编译与原dist的一致性证据，**不是宣称首次采证时已经记录了完整dist hash**。冻结HTTP/parser观测未改写。启动和重采均核验完整JS路径集合及每个SHA256，缺失、额外、变更模块都拒绝；新采集manifest另记录此补证文件hash。source map和.d.ts不是Node执行模块，不列入JS集合。

`tests/fixtures/contracts/v2/parser/` 是原采集archive的逐字节副本：37份合成输入、92份原版parser/service观测、12份PNG回调。75次返回正文、13次原版异常；另有**4次PDF harness超时尚未解决**，来自跨页复用Image XObject的image模式。它们不能作为正常parser错误或要求Python挂起的预期。归档README记录模式、特性、生成方式和未覆盖边界；JSON/office/PDF/PNG字节及脚本均由原manifest校验。该目录 `.gitattributes` 禁止换行转换，避免合成TXT/MD的有意CRLF及归档hash在Windows fresh clone时失真。不要对归档脚本运行格式化器。

## 离线验证

在Python仓库根目录，使用已锁定Python3.12环境：

```powershell
.venv/Scripts/python.exe -m scripts.legacy_v2.verify
.venv/Scripts/python.exe -m pytest tests/contract/test_v2_evidence.py --basetemp=.local/pytest-runs/v2-evidence-new
```

离线验证不需要Node、DB或S3。原始HTTP请求/响应仍在 `.local/v2-http-evidence-002`，不改写原观测。紧凑版本保留原始观察/request/response hash；GET完整正文压缩后无法单靠该JSON恢复其原始HTTP字节，故原GET body hash只作为来源记录，正文事实与请求重建是可执行核验。

## 从fresh clone重采HTTP

1. 准备Node22.23.2、原pnpm版本/锁和独立PG/Mongo测试容器。保留原参考仓库只读，不使用其volumes或真实 `.env`。以下命令从固定Git对象导出，不能复制当前工作区源码代替：

```powershell
New-Item -ItemType Directory .local/legacy-v2-recapture
git -C ../knowledge-hub-backend archive --format=tar --output="$PWD/.local/legacy-v2-recapture.tar" 4e4610079bf9fe43d7ee3bf9e2765996556a91e1
tar -xf .local/legacy-v2-recapture.tar -C .local/legacy-v2-recapture
pnpm --dir .local/legacy-v2-recapture install --frozen-lockfile
pnpm --dir .local/legacy-v2-recapture build
```

2. 在专用回环PG `127.0.0.1:55432`建立 `knowledge_hub_legacy_v2` 数据库，owner为 `kh_test`，仅用合成测试凭据 `local-contract-only`；只向这个新库执行导出中的 `init-scripts/postgresql/init.sql`。Mongo使用 `127.0.0.1:57017/knowledge_hub_legacy_v2`；原Mongoose按schema建集合。工具不创建/清空/删除数据库、表、集合或现存数据；重复采集只新增合成草稿。计数观测要求采集期间没有其他写入该专用库的进程。

3. 一个终端从Python仓库根启动原版，启动器逐项核验源文件、package/lock、完整24份编译JS路径集合/哈希及Node版本，拒绝额外/缺失/变更模块和导出目录中存在 `.env`，只传专用DB、3102端口和RustFS关闭配置：

```powershell
.venv/Scripts/python.exe -m scripts.legacy_v2.launch --source-export .local/legacy-v2-recapture
```

4. 另一个终端重放已存52例请求recipe，保存全新原始request/response/GET/SQL/Mongo观测：

```powershell
.venv/Scripts/python.exe -m scripts.legacy_v2.capture_http --source-export .local/legacy-v2-recapture --output .local/v2-http-recapture-new
```

输出必须是本仓库 `.local` 下不存在的新目录。base URL和DB URI仅接受上述专用回环地址/端口/库名。脚本读取原版而不调用Python生产实现；不会用新结果覆盖已承诺证据。停止原版使用启动终端Ctrl+C。

## 重采parser与未完成项

归档的 `README.md` 给出 `LEGACY_V2_DIR`、UTC环境和 `node capture-original.cjs evidence-NNN` 命令；使用保存的合成输入，输出到全新目录，不覆盖archive。确认新的source/compiled parser/lock hash与保存manifest一致，再比较结果。输入重生的ZIP时间戳可能变化，不能覆盖已存权威字节。

RustFS开启/真实S3对象、Python差分、复杂PDF字体/加密/旋转/CMYK和4次PDF超时原因仍未完成。本任务没有把这些项标成通过。
