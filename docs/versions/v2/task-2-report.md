# v2 Task2 文本和PPTX主路径

状态：Task2局部实现及审查修复已完成；v2整体未验收。

| 需求 | 实现与原版映射 | 验证 |
| --- | --- | --- |
| TXT/MD原字节解码 | parsers/text.py，UTF8 replacement，保留BOM/CRLF/空白 | 6份固定原版fixture逐字比较 |
| Markdown工具 | markdown.py，对齐JS trim、表格转义/补列、4+LF收敛及文件标题 | 字面边界断言 |
| 上传文件名与预览 | Multer Latin1→UTF8尝试、无替换符才接受；core.text按UTF16截断 | 中文、emoji、非BMP边界、孤立surrogate |
| PPTX主路径 | parsers/pptx.py按ZIP数字页序、表格→标题→正文、原正则与实体替换 | 3份原版PPTX，路径规范化/覆盖及CRC补证 |
| v1复用 | documents.models仅导入相同JS空白常量 | 既有文档文本测试合并回归 |

先写映射和失败测试。初次收集缺模块不作为有效RED；typed stub后的真实运行29项失败（NotImplementedError），`.local/v2-task2-red2.log`。实现后联合已有文本指标54项通过。额外源probe发现JSZip不校验CRC，加入回归先得到1 failed/5 passed（Bad CRC-32）；按已更新映射读取stored/deflate内容后55项通过，0跳过，0.21s。日志`.local/v2-crc-red.log`。

命令：`.venv/Scripts/python.exe -m pytest tests/unit/ingestion tests/unit/documents/test_text_metrics.py -q --basetemp=.local/pytest-runs/v2-task2-green2`。Ruff format/check通过；mypy strict检查8源文件通过。

`parse_pptx_zip`只提供主解析算法，主路径异常保留给Task4的officeparser兼容fallback。当前不装配HTTP，不声称DOCX/XLSX/PDF或上传完整链路已实现。没有新增生产依赖。没有改动原版源文件或冻结观测。

联合完整真实PG/Mongo回归：483 passed、0 skipped、93.89%，159.04秒（`.local/v2-task12-full1.log`）。独立审查随后发现3项Important（local名称、解压长度、非slide条目加载校验），source probe逐项复现。修复轮1先3 failed/6 passed，再58项针对性通过，0.19秒；Ruff/mypy通过。只恢复原版加载/读取时的检查，仍不校验CRC，不额外解压未用条目。修复后全套未重跑，待v2统一集成；独立限定复审待完成。

复审发现第三项尚有零长度未用条目local extra越界时空切片绕过长度检查。修复轮2先1 failed/9 passed，再10个PPTX回归通过；增加读取起点范围检查，未扩大解压。最终独立限定复审3项全部ADDRESSED，新增Critical/Important均0。Task1另1项编译树绑定也已ADDRESSED（19证据测试GREEN）。记录`.local/v2-task12-fix-review.md`；审查期间未混入Task3/4后续功能。归档字节的CRLF/空白是输入契约，parser目录禁用Git文字转换/空白清理，152个Git索引blob逐一hash与原清单一致。
