# v2 上传与对象存储源码映射

日期：2026-12-01。原版 v2 固定提交 `4e4610079bf9fe43d7ee3bf9e2765996556a91e1`；v1 `f9dfce20ffe798dc35ede0a74219f06bf3d6980f`。初稿在生产实现前按原源码归档；下表已结合真实原版证据与最终Python入口核对。实现验收通过，PR集成待完成，未合并；完整CI及证据见[验收记录](acceptance.md)。

第一性原则：这是移植不是重写，不许顺便优化；先映射再写代码；不确定先查原项目。

| 源文件/入口 | Python 入口 | 存储/副作用与保留行为 | 验证 |
| --- | --- | --- | --- |
| document.controller.ts uploadAndParse | modules/ingestion/router.py::upload | POST /documents/upload/parse，file 单文件，50 MiB；原 POST 201 | multipart 成功/缺文件/重复/超限/大小写路径 |
| document/dto/upload-parse.dto.ts | ingestion/schemas.py UploadParseRequest | categoryId/teamId/authorId/tags/remark/createBy/isPublic；未知字段拒绝；IsOptional null；窄 bool 转换 | 原版错误数组/顺序对比 |
| document.service.ts uploadAndCreateDocument | ingestion/service.py upload_and_create_document | 空文件→文件名解码→扩展名→解析→可选原文件上传→复用 create_document；始终草稿 | HTTP→GET→SQL/Mongo关联 |
| src/document/parser/file-parser.service.ts | ingestion/dispatcher.py::FileParser.parse | pdf, docx, xlsx, pptx, txt, md 严格顺序，按扩展名而非 MIME；结果只 trim 判空 | 六格式原版样例、HTTP/双库及S3闭环 |
| src/document/parser/utils/markdown.util.ts | ingestion/markdown.py；core/text.py共享JS trim/UTF16原语 | JS trim/文件名/表格；UTF-16 contentLength 与 preview；v1仅导入原值相同的共享空白常量 | Unicode/换行/空白边界 |
| document.service.ts create | 复用 documents/service.py create_document | 既有双库、雪花 ID、摘要/词数/恢复；不增字段或附件表 | v1 全回归 |
| storage/rustfs.service.ts | integrations/object_storage/client.py RustfsStorage | 每次 HEAD→必要时 CREATE→PUT；path style；原文件与PDF图片；URL直接拼接 | 真实 S3 对象字节与元数据 |
| StorageModule/onModuleInit | app/lifespan.py | 客户端共享、bucket后台初始化失败不阻断启动、上传时再试 | 缺服务启动/上传失败 |
| .env.example | core/config.py / .env.example | RUSTFS_* 七项名字/默认语义保留 | 配置单元测试 |

## 输入与输出

上传仅七个 meta 字段。isPublic 仅 true/'true'/'1'→true、false/'false'/'0'→false，其他值继续验证，不用 Pydantic 宽 bool。ID 不提前验证数字，遵循后续 PG 的原失败顺序。

成功仅包含 documentId/title/fileUrl/fileSize/fileExtension/contentLength/contentPreview/status。documentId 为字符串；fileUrl 禁用时 null，不持久化；contentLength 计 UTF-16 单元，contentPreview 原正文前200单元、不压缩空白、不加省略号；status=0。

缺文件400：`请上传文件（form-data 字段名: file）`。空文件400：`文件不能为空`。不支持400：`不支持的文件格式: ${extension}，支持的格式: pdf, docx, xlsx, pptx, txt, md`。解析非 BadRequest 错误包成 `文件解析失败: ${message}`；空解析400：`文件解析结果为空，请确认文件包含可提取的文本内容`。原文件上传失败400：`原文件上传失败: ${message}`。

文件名按 Multer Latin-1→UTF-8 恢复，无效转换保留原值。扩展名取最后一个点后 lower；title 只有点下标>0才移除后缀；空名为未命名文档。需要原 multipart 证据确定 Python multipart 解码边界。

## RustFS

默认 ENABLED=true，ENDPOINT=http://localhost:9000，PUBLIC_URL为空时 endpoint，ACCESS_KEY/SECRET_KEY=rustfsadmin，BUCKET=knowledge-hub，REGION=us-east-1。只有 ENABLED.lower()=='false' 关闭，空串和0仍开启。

对象键 `<prefix>/<服务器本地YYYY/MM/DD>/<safeBase>-<UUID><ext>`；prefix默认documents，PDF为pdf-images，仅去首尾斜杠。safeBase 去最后 `\.[^.]+$` 后缀（空用file），非ASCII字母数字下划线/U+4E00–9FFF/点/连字符连续替换下划线，截64个UTF-16单元。ext用Node path.extname，保留大小写；无ext仅按png/jpeg/webp/pdf MIME补后缀。公共URL只移除一个末尾斜杠，不URL encode。

HEAD任何错误后尝试CREATE；CREATE错误消息匹配BucketAlreadyOwnedByYou/BucketAlreadyExists/already exists忽略，其余抛出。PUT保留原字节、ContentType和ContentLength。

原版对象不会在后续解析/SQL失败时补偿删除。PDF单张图片上传失败跳过，整批提取失败回退文字；原文件上传失败整个请求失败。不得顺便增加对象回收协议。

## 全部验收边界

六格式成功；空/损坏/无文本；中文/Latin-1/emoji/隐藏文件/无后缀；七字段及未知/重复/嵌套字段；bool窄转换；50MiB边界；原版multipart异常；200 UTF-16截断；开启/关闭RustFS及对象上传失败；真实SQL/Mongo/S3关联；已有v1契约、恢复、并发全部回归。非确定字段仅归一化ID/UUID/时间，保留类型、格式和跨对象关联。

# Multipart 补充映射（2026-12-01，先于兼容修正）

固定来源 Busboy 1.6.0 `lib/types/multipart.js`/`lib/utils.js` 与 Multer 2.2.0。
原服务3102真实30请求补证位于 `tests/fixtures/contracts/v2/multipart-supplement/`。

| 原规则 | Python 对应 | 已归档观测与回归 |
| --- | --- | --- |
| Busboy StreamSearch 从 CRLF--boundary 搜索，允许 MIME preamble 和超过200字节的 boundary | ingestion multipart 流读取 | preamble/long-boundary；已增加逐字节分块重放 |
| HeaderParser 16KiB按状态计数，折叠行保留空白；只保留前1999对，继续验证其余头 | multipart header parser | headers-16380..16385、header-count-before-1998..2001、folded-disposition |
| disposition参数首值优先，filename*先于filename，UTF8百分号解码 | multipart parameter parser | duplicate-name、filename-star 两例 |
| Multer无/空name先报Field name missing；basename点/双点变空并忽略文件 | multipart Parts | empty-name/no-name、filename-dot/dotdot |
| 非法头字段/控制字符和空header报Malformed part header | multipart header parser | header-lf、empty-header |
| getDecoder仅显式UTF8/Latin1别名/UTF16LE/base64有效；other箭头函数的this使TextDecoder失败而返回undefined | multipart_headers.decode_field仅原白名单，其余None | charsets.json固定源码24条原Node观测；12RED后兼容修正，不修原依赖缺陷 |
| 顶层Content-Type与disposition参数同样取首值；filename* raw字符按EXTENDED_VALUE，不接受raw括号但允许%28/%29 | read_upload复用严格参数规则、_extended原字符集 | parameters.json原工具3条；实路由重复boundary额外回归 |
| append-field1.0.0 parsePath中[]仅允许结尾，否则完整键名按literal保存 | _append_field无效中间[]不截根 | fields.json原DTO三条；新增4RED后限定修正 |

python-multipart默认解析在上述已实证边界不同，改为按原规则的局部解析适配；
保持文件50MiB/字段1MiB原临界值、DTO顺序、原52条HTTP合同和存储编排。

原HTTP/双库52例、原S3直连22例和完整HTTP/三存储7例，以及新增multipart、六格式、失败留存与正式CLI证据均已运行。入口、实际命令和结果分别见[契约](../../contracts/v2.md)、[CLI记录](cli-verification.md)及[验收记录](acceptance.md)；原始阶段性数量不相加为独立测试总数。
