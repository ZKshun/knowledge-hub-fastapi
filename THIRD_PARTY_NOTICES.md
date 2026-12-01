# Third-party notices

The project is distributed under [MIT](LICENSE). The following compatibility code
includes Python translations or adaptations of third-party rules. Those portions
retain their upstream copyright and license terms listed below. These adaptations
were made on 2026-12-01; they are not unmodified upstream releases.

All parser paths below are relative to
`src/knowledge_hub/modules/ingestion/parsers/`. Source versions are pinned by the
original v2 lockfile and the migration evidence. Complete notices are retained in
[`licenses/third-party/`](licenses/third-party/); its manifest records their origin,
extraction, and SHA-256. No upstream package had a separate NOTICE file at its
package root for the two Apache-licensed dependencies listed here.

| Upstream | Adapted portions | Copyright / license |
| --- | --- | --- |
| pdf-parse 2.4.5 | `pdf.py`, `pdf_text.py`, `pdf_tables.py`, `pdf_images.py`: page/text/table/image orchestration and extraction rules | Mehmet Kozan; [Apache-2.0](licenses/third-party/pdf-parse-2.4.5.txt) |
| PDF.js / pdfjs-dist 5.4.296 | `pdf_decode.py`, `pdf_text.py`, `pdf_bidi.py`: text item geometry, character handling and bidirectional text ordering | Copyright 2024 Mozilla Foundation; [Apache-2.0](licenses/third-party/pdfjs-dist-5.4.296.txt) |
| Turndown 7.2.4 | `html_dom.py`, `html_markdown.py`: DOM traversal, whitespace and HTML-to-Markdown rules | Copyright (c) 2017 Dom Christie; [MIT](licenses/third-party/turndown-7.2.4.txt) |
| turndown-plugin-gfm 1.0.2 | `html_markdown.py`: GFM tables, strikethrough and task lists | Copyright (c) 2017 Dom Christie; [MIT](licenses/third-party/turndown-plugin-gfm-1.0.2.txt) |
| collapse-whitespace, as bundled by Turndown | `html_dom.py`: whitespace collapsing traversal | Copyright 2014 Luc Thevenard; [MIT notice](licenses/third-party/collapse-whitespace.txt) |
| Mammoth.js 1.12.0 | `docx.py`: XML node text semantics and reader error compatibility | Copyright (c) 2013 Michael Williamson; [BSD-2-Clause](licenses/third-party/mammoth-js-1.12.0.txt) |
| python-mammoth 1.13.0 | `docx.py`: per-call reader and conversion orchestration adapted to lazy ZIP reads | [Original BSD-2-Clause copyright and terms](licenses/third-party/mammoth-python-1.13.0.txt) |
| @xmldom/xmldom 0.8.13 / 0.9.10 | `docx.py`, `office_xml.py`: XML normalization and malformed-input compatibility rules | Christopher J. Brody, @jindw and other contributors; [0.8.13 MIT](licenses/third-party/xmldom-0.8.13.txt), [0.9.10 MIT](licenses/third-party/xmldom-0.9.10.txt) |
| JSZip 3.10.1 | `zip_compat.py`: local entry names, Unicode extras, path normalization and lazy decompression semantics | Stuart Knightley, David Duponchel, Franz Buchinger, António Afonso; [MIT option selected](licenses/third-party/jszip-3.10.1-MIT.txt) |
| ExcelJS 4.4.0 | `xlsx.py`: per-entry archive reading, cell population, formula-cache and serial-date conversion rules | Copyright (c) 2014-2019 Guyon Roche; [MIT](licenses/third-party/exceljs-4.4.0.txt) |
| pdfminer.six 20260107 | `pdf_decode.py`: adapted PDFTextDevice horizontal glyph iteration and rendering/metric interface, with PDF.js spacing semantics | Copyright (c) 2004-2016 Yusuke Shinyama; [MIT](licenses/third-party/pdfminer-six-20260107.txt) |
| officeparser 7.3.0 | `office_*.py`: reachable spreadsheet/presentation AST construction and Markdown rendering | Copyright (c) 2019 Harsh Ankur; [MIT](licenses/third-party/officeparser-7.3.0.txt) |
| fflate 0.8.3 | `office_zip.py`: local-header streaming archive traversal semantics | Copyright (c) 2026 Arjun Barrett; [MIT](licenses/third-party/fflate-0.8.3.txt) |
| busboy 1.6.0 | `../multipart.py` and its multipart helpers: part header, field and file compatibility rules | Copyright Brian White; [MIT](licenses/third-party/busboy-1.6.0.txt) |

The implementation uses independently installed Python dependencies listed in
`uv.lock`, including Skia, PDFium, pdfminer, Mammoth and openpyxl. Their own licenses
and bundled native-component notices remain applicable and are supplied by their
distributions. This repository does not relicense those distributions or bundle
the original Node runtime as an application dependency.
