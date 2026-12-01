# 固定原版DOCX补充证据

来源SHA `4e4610079bf9fe43d7ee3bf9e2765996556a91e1`，Node22.23.2，npm Mammoth1.12.0、Turndown7.2.4、GFM1.0.2。输入只从已有合成DOCX模板派生，无个人文档、DB或S3；输出来自未修改的原版parseDocx和锁定Turndown/GFM。没有用Python生产实现生成期望。

- `observations/`：26份直接HTML观测、12份DOCX输入/观测，包含原4份DOCX基线、inline边界、脚注尾注/书签、嵌套/合并表格、embedded styleMap、ZIP/XML错误。成功DOCX同时保存原Mammoth HTML。
- `edges/`：首次进一步边界观测，10份DOCX、15份HTML。
- `edges2/`：保留此前观测，并新增未引用损坏deflate条目成功的独立合成样本；11份DOCX、15份HTML。
- `edges3/`：当前边界全集，16份DOCX、18份HTML；补充原XML1.1换行、DTD entity、分裂文本的Not implemented、缺图恢复、全部中英标题样式、JS Number有序列表start。此前目录不覆盖或改写。

每目录manifest校验所有输入与observations.json SHA256；每份DOCX观测另校验输入hash。pytest比较 `observations` + `edges3` 共72份当前断言，并核验全部四份历史manifest。ZIP输入可能含生成时间戳；保存字节是权威，不要求不同时间重生的ZIP哈希相同。

## 重采（不覆盖现有目录）

先按 `docs/versions/v2/contract-baseline.md` 导出/构建并核验固定原版，不运行不同源码的dist。从Python仓库根目录：

```powershell
$env:LEGACY_V2_DIR=(Resolve-Path .local/legacy-v2).Path
node tests/fixtures/contracts/v2/docx-supplement/capture-original.cjs observations-new
node tests/fixtures/contracts/v2/docx-supplement/capture-edges.cjs edges-new
.venv/Scripts/python.exe -m pytest tests/unit/ingestion/test_docx.py --basetemp=.local/pytest-runs/docx-new
```

采集器拒绝输出目录已存在。新目录是待审原版观测，不自动替换已保存目录。`.gitattributes`禁止此包换行转换，以保留所有权威字节。

## 关键差异证据

- 原版有表头GFM保留cell内部段落换行，pipe不额外转义；无表头保留带隐式tbody的raw HTML。
- 文件CRC为0不会失败；未引用损坏deflate条目不应被提前解压。
- npm/Python Mammoth的图片失败行为不同：原版跳过失败图保留文字，Python默认会抛KeyError；Python端已显式采用原recoveringConvertImage语义。
- XML DTD不会扩展原xmldom的五种实体映射；自定义entity仍失败。原Mammoth Element.text只接受零或一个TEXT节点，多段TEXT因comment/CDATA分隔时可能抛Not implemented。
- 不把上述样本的通过解释成完整xmldom/HTML5解析器或任意损坏ZIP行为已穷尽验证。此补证不验证HTTP/DTO/双库/S3链路。

Task4主路径审查另增 `zip-errors/observations.json`：固定原版直调的两份ZIP加载错误，包含原始输入base64/hash与原error字符串、固定源/Node/编译模块/JSZip源码hash。recipe以 `../parser/fixtures/docx-basic.docx` 为基础，定位第一个central签名 `PK\x01\x02`，分别将offset+8的uint16标志置bit0，或将offset+10的uint16压缩方法置12；回归重建相同字节并对照原message，manifest另行校验原始记录。没有修改此前四份观测。
