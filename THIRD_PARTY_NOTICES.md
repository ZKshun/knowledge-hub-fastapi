# Third-party notices

The project is distributed under [MIT](LICENSE). The following compatibility code
includes Python translations or adaptations of third-party rules. Those portions
retain their upstream copyright and license terms listed below. These adaptations
were made on 2026-12-01; they are not unmodified upstream releases.

All parser paths below are relative to
`src/knowledge_hub/modules/ingestion/parsers/`. Source versions are pinned by the
original v2 lockfile and the migration evidence. Complete notices are retained in
[`licenses/third-party/`](licenses/third-party/); its manifest records their origin,
extraction, and SHA-256. The two Apache-licensed v2 parser packages had no separate
NOTICE at their package roots. The v3 Elastic transport NOTICE is retained below.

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
| libpng ed217e3e601d8e462f7fd1e04bed43ac42212429 | `pdf_png.py`: translated compression-window, CMF and IDAT chunk rules | Copyright 1995–2024 The PNG Reference Library Authors and contributors; [complete PNG Reference Library licenses](licenses/third-party/libpng-ed217e3.txt) |
| Chromium zlib 646b7f569718921d7d4b5b8e22572ff6c76f2596 | `vendor/chromium-zlib/`: unmodified source subset; compiled privately by `native/png_codec.c` on non-Windows platforms | Jean-loup Gailly, Mark Adler and The Chromium Authors; [zlib license](licenses/third-party/chromium-zlib-646b7f5.txt) and [Chromium BSD terms](licenses/third-party/chromium-2f39ac8-BSD.txt) |

The Chromium BSD notice is taken from Chromium source
`2f39ac8d0a414dd65c0e1d5aae38c8f97aa06ae9`, the fixed zlib commit's recorded
`GitOrigin-RevId`. Vendored source copyright headers are unchanged. The private
wrapper is project MIT code; the Python libpng translation is explicitly marked
as adapted code. [Pinned source hashes and build details](vendor/chromium-zlib/README.md)
distinguish these additions from the unmodified upstream subset.

The implementation uses independently installed Python dependencies listed in
`uv.lock`, including Skia, PDFium, pdfminer, Mammoth and openpyxl. Their own licenses
and bundled native-component notices remain applicable and are supplied by their
distributions. This repository does not relicense those distributions or bundle
the original Node runtime as an application dependency.

## v3/v4 publishing and indexing compatibility

The paths in this table are relative to `src/knowledge_hub/`. Source Node versions
are fixed by the original v3/v4 unchanged lockfile; Python versions are fixed by `uv.lock`.

| Upstream | Adapted portions | Copyright / license |
| --- | --- | --- |
| @langchain/textsplitters 1.0.1 | `modules/pipeline/chunking.py`: recursive Markdown splitting, merge and UTF-16 boundary rules | [Original MIT notice](licenses/third-party/langchain-textsplitters-MIT.txt) |
| @langchain/core 1.2.5 and @langchain/openai 1.5.6 | `integrations/llm/`: batching, error classification, retries and embedding result conversion | [Core MIT notice](licenses/third-party/langchain-core-1.2.5.txt), [OpenAI adapter MIT notice](licenses/third-party/langchain-openai-1.5.6.txt) |
| OpenAI Node SDK 6.49.0 | `integrations/llm/`: request encoding, response parsing, timeout and SDK error compatibility | [Apache-2.0](licenses/third-party/openai-node-6.49.0.txt) |
| @elastic/transport 8.10.2 | `integrations/elasticsearch/client.py` and `search_request.py`: original HTTP retry, timeout, serialization, ResponseError message and product-check rules | [Apache-2.0](licenses/third-party/elastic-transport-8.10.2.txt), [original NOTICE](licenses/third-party/elastic-transport-8.10.2-NOTICE.txt) |
| elastic-transport-python 8.17.1 | `integrations/elasticsearch/http_node.py`: adapted aiohttp request, TLS, logging and connection-error scaffolding, with original Node timeout phases | [Apache-2.0](licenses/third-party/elastic-transport-python-8.17.1.txt), [original NOTICE](licenses/third-party/elastic-transport-python-8.17.1-NOTICE.txt) |
| amqp-connection-manager 5.0.0 | `integrations/rabbitmq/client.py`: connection/channel lifecycle and publication result rules | Jason Walton; upstream declares MIT in [original package metadata](licenses/third-party/amqp-connection-manager-5.0.0-metadata.txt) |
| amqplib 2.0.1 | `integrations/rabbitmq/connection.py`: heartbeat URL coercion and negotiation | [Original copyright and license notice](licenses/third-party/amqplib-2.0.1.txt), [MIT terms](licenses/third-party/amqplib-2.0.1-MIT.txt) |
| aio-pika 9.5.5 / aiormq 6.8.1 | `integrations/rabbitmq/connection.py` and `wire.py`: local SDK hooks preserving connection callbacks and internal confirms while matching original wire fields | [aio-pika Apache-2.0](licenses/third-party/aio-pika-9.5.5.txt), [aiormq Apache-2.0](licenses/third-party/aiormq-6.8.1.txt) |
| TypeORM 0.3.27 | `modules/documents/store.py` and `modules/reviews/store.py`: entity save/reload, changed-field semantics and review items-first/lazy-count pagination | [Original fixed-tag MIT notice](licenses/third-party/typeorm-0.3.27.txt) |
| pg 8.22.0 | `modules/documents/pipeline_reader.py`: original PostgreSQL parameter preparation | [Original MIT notice](licenses/third-party/pg-8.22.0.txt) |
| bson 7.3.1 | `modules/documents/publication_content.py`: original BSON-to-JSON publication values | [Apache-2.0](licenses/third-party/bson-7.3.1.txt) |

The fixed amqp-connection-manager npm distribution and its v5.0.0 source tag do
not contain a separate LICENSE file. Its unmodified package metadata is retained
as the source of the author and MIT declaration; that file is not represented as
an upstream license text. The standard MIT terms are reproduced in the linked
amqplib MIT terms; its copyright line belongs to amqplib, not to
amqp-connection-manager. No copyright year for amqp-connection-manager has been
invented. The original TypeORM npm distribution likewise omits LICENSE, so its
complete notice is copied from the exact 0.3.27 source tag and recorded in the
manifest.

## v5 structured extraction and graph compatibility

The original v5 lock retains LangChain Core 1.2.5, LangChain OpenAI 1.5.6 and
OpenAI Node 6.49.0. The notices above also cover their structured-output routing,
request encoding, parser and error behavior adapted in
`integrations/llm/structured_chat*.py`. Business prompts and KG rules come from the
fixed application source recorded in the v5 mapping.

| Upstream | Used or adapted portions | Original notices |
| --- | --- | --- |
| Zod 4.4.3 | `modules/pipeline/extraction_schema.py`: object traversal, optional/unknown fields, numeric checks and English diagnostics corresponding to v4/core and v4/locales/en | [MIT](licenses/third-party/zod-4.4.3.txt) |
| Neo4j JavaScript Driver, driver-core and driver-bolt-connection 6.2.0 | `integrations/neo4j/uri.py` and `client.py`: core `url-util` URI rules, Bolt `packstream-v1` parameter representation, connection and result/error semantics; the Node runtime is used only for evidence collection | [Apache-2.0](licenses/third-party/neo4j-node-6.2.0.txt) |
| Neo4j Python Driver 6.2.0 | Independently installed Bolt driver; its original notices are retained without relicensing the distribution | [License](licenses/third-party/neo4j-python-6.2.0-LICENSE.txt), [Apache-2.0](licenses/third-party/neo4j-python-6.2.0-LICENSE.APACHE2.txt), [Python license](licenses/third-party/neo4j-python-6.2.0-LICENSE.PYTHON.txt), [NOTICE](licenses/third-party/neo4j-python-6.2.0-NOTICE.txt) |
| pytz 2026.6 | Independently installed Neo4j transitive dependency | [Original license](licenses/third-party/pytz-python-2026.6-LICENSE.txt) |

The seven new files are complete, unmodified distribution license/notice bytes.
Their exact paths and SHA256 values join the existing manifest; previous notices
are unchanged. Neo4j server and APOC run as separately distributed test images
and plugins; neither is bundled into the Python package.

The three fixed Neo4j Node distributions contain byte-identical LICENSE files
(SHA256 `c6596eb7be8581c18be736c846fb9173b69eccf6ef94c5135893ec56bd92ba08`);
the linked full notice covers all three adapted components.

## v7 authentication and identity compatibility

The fixed Node distributions below are evidence and adaptation sources, not
production runtime dependencies. Full original notices are copied unchanged;
`licenses/third-party/manifest.json` binds their exact paths and SHA256 values.
Existing TypeORM0.3.27 and pg8.22.0 notices also cover `modules/identity/store.py`.
The v9 domain-local adaptations in `modules/identity/permission_store.py` and
`modules/teams/store.py` use the same fixed upstream save/diff, find-options and
parameter preparation semantics; the original notice files remain unchanged.

| Upstream | Adapted or used portions | Original notices |
| --- | --- | --- |
| bcryptjs3.0.3 | `core/passwords.py`: UTF-16/UTF-8, cost/salt and comparison input semantics | [BSD-3-Clause](licenses/third-party/bcryptjs-3.0.3.txt) |
| jsonwebtoken9.0.3 | `core/tokens.py`, `core/token_keys.py`: claims, key classification, errors and token assembly | [MIT](licenses/third-party/jsonwebtoken-9.0.3.txt) |
| jws4.0.1 / jwa2.0.1 | JWT decoding and canonical HMAC comparison semantics | [jws MIT](licenses/third-party/jws-4.0.1.txt), [jwa MIT](licenses/third-party/jwa-2.0.1.txt) |
| ms2.1.3 | `core/tokens.py`: original expiresIn string parser | [MIT](licenses/third-party/ms-2.1.3.txt) |
| validator13.15.35 | `modules/identity/validation.py`: original length, email, byte-length and FQDN rules | [MIT](licenses/third-party/validator-13.15.35.txt) |
| passport-jwt4.0.1 / passport0.7.0 | `modules/identity/guards.py`: Bearer extraction and verifier/strategy boundary | [passport-jwt MIT](licenses/third-party/passport-jwt-4.0.1.txt), [passport MIT](licenses/third-party/passport-0.7.0.txt) |
| Nest JWT11.0.2 / Passport11.0.5 | JWT configuration and original guard error distinction | [JWT MIT](licenses/third-party/nestjs-jwt-11.0.2.txt), [Passport MIT](licenses/third-party/nestjs-passport-11.0.5.txt) |
| pyca bcrypt5.0.0 | Independently installed password computation; no translated cryptographic core | [Apache-2.0](licenses/third-party/bcrypt-python-5.0.0-LICENSE.txt) |
| PyJWT2.15.1 | Public algorithm implementations for signatures | [MIT](licenses/third-party/pyjwt-python-2.15.1-LICENSE.txt), [authors](licenses/third-party/pyjwt-python-2.15.1-AUTHORS.rst.txt) |
| cryptography50.0.2 | Independently installed key loading and asymmetric cryptography, retaining the prior locked version | [license](licenses/third-party/cryptography-python-50.0.2-LICENSE.txt), [Apache-2.0](licenses/third-party/cryptography-python-50.0.2-LICENSE.APACHE.txt), [BSD](licenses/third-party/cryptography-python-50.0.2-LICENSE.BSD.txt) |

The narrow ECDSA JOSE byte-length validation also follows
[ecdsa-sig-formatter1.0.11 MIT](licenses/third-party/ecdsa-sig-formatter-1.0.11.txt).
[asn1crypto1.5.1 MIT](licenses/third-party/asn1crypto-python-1.5.1-LICENSE.txt)
is independently installed to read the original RSA-PSS algorithm constraints;
it does not replace the cryptographic verifier.

Python dependency distributions retain their own notices and bundled native
component terms. No Node runtime, private test signing key, or original dependency
folder is distributed in the application package.

## v8 Redis and mail adapters

| Package | Use | Original terms |
| --- | --- | --- |
| ioredis5.11.1 | Original command conversion, connection/retry and QUIT behavior used by the narrow Redis adapter | [MIT](licenses/third-party/ioredis-5.11.1.txt) |
| Nest mailer2.3.7 / nodemailer9.0.5 | Original mail configuration, SMTP envelope/DATA and errors | [Mailer MIT](licenses/third-party/nestjs-mailer-2.3.7.txt), [Nodemailer MIT](licenses/third-party/nodemailer-9.0.5.txt) |
| redis6.4.0 | Independently installed Python RESP/client protocol implementation | [MIT](licenses/third-party/redis-python-6.4.0-LICENSE.txt) |
| aiosmtplib5.1.3 | Independently installed Python SMTP/TLS implementation | [MIT](licenses/third-party/aiosmtplib-python-5.1.3-LICENSE.txt.txt) |

These files retain the distribution's original bytes. The Node packages are evidence/reference dependencies and are not shipped as the application runtime.

v8 DTO and primitive query semantics also follow [nestjs-common-11.1.28 MIT](licenses/third-party/nestjs-common-11.1.28.txt), [class-transformer-0.5.1 MIT](licenses/third-party/class-transformer-0.5.1.txt), [class-validator-0.15.1 MIT](licenses/third-party/class-validator-0.15.1.txt).
