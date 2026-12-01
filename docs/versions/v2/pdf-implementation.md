# v2 PDF implementation evidence

This is a port, not a rewrite. Original source is fixed at
`4e4610079bf9fe43d7ee3bf9e2765996556a91e1`; dependency algorithms are read from
`pdf-parse 2.4.5` and its bundled `PDF.js 5.4.296`. No original golden observation
is edited. D039 authorizes only the cross-page shared-image unresolved-queue defect.

## Source-to-Python implementation mapping (before implementation)

| Original | Python boundary | Preserved responsibility |
| --- | --- | --- |
| `parsePdf` | `parsers/pdf.py::parse_pdf` | Text → optional images → sequential async uploads → page Markdown → optional table appendix; failure boundaries |
| PDF.js text extraction `compareWithLastPosition`, whitespace handling | `pdf_text.py::TextBuilder` | Positioned glyphs into ordered text items; original font-relative gap and EOL rules |
| PDF.js `bidi` and selected Unicode normalization | `pdf_bidi.py` / `pdf_text.py` | Locked Latin-1/Arabic categories, UTF-16 ordering, weak/neutral/level rules and source bracket removal |
| pdf-parse `getPageText` | `pdf_text.py::page_text` | 4.6 line threshold, 7 cell threshold, Tab separator, line-height guard |
| PDF.js font/content-stream reader | pdfminer low-level `PDFTextDevice` adapter | Decode glyphs and graphics operators only; no pdfminer layout/default text extraction |
| `getPageTables`, `LineStore`, `Line`, `Table`, `TableData` | `pdf_tables.py` | Stroke bounds, tolerance 2, connected line groups, row/column pivots, cell assignment and exact text joins |
| `getImage` / canvas PNG | `pdf_images.py` | Native decoded pixels in draw order, width/height >50, original RGBA PNG encoding |
| PDF.js object lifecycle | PDFium serialized decode scope | All native calls protected by one process lock; owned page/document handles closed before async storage calls |

Third-party algorithms above are derived from pdf-parse (Apache-2.0) and PDF.js
(Apache-2.0). The root controller owns the consolidated THIRD_PARTY_NOTICES update.

## Locked runtime and PNG representation

Python dependencies are centrally locked by the root controller: pdfminer-six
20260107 (via pdfplumber 0.11.10), pypdfium2 5.15.2, Pillow 12.3.0, skia-python
144.1. This module uses pdfminer low-level operators and PDFium image pixels;
it does not call pdfplumber/pdfminer default text or table extraction.

The single image path is: PDFium native-resolution RGBA including soft masks →
original Canvas 8-bit premultiply/float32 unpremultiply quantization → Skia Image
RGBA/unpremul PNG → explicit source chunk order IHDR/sRGB/sBIT/IDAT/IEND.
Every input follows that path; there are no per-fixture branches or fallback
compressors. Tests compare unchanged complete original bytes, not normalized PNGs.

A preliminary stdlib-zlib encoder matched the older opaque fixtures but failed the
new alpha fixture despite equal RGBA pixels and decompressed PNG scanlines. The
original IDAT was 903 bytes versus CPython zlib 1.3.2's 904. Node 22.23.2's
Chromium-derived zlib 1.3.1-e00f703 reproduced it. Pillow's zlib-ng 2.3.3 was also
not equivalent. The accepted unified Skia 144.1 path reproduced all **15/15** PNG
callback records (12 old records plus grayscale, seeded noise and all-alpha mask).
The temporary encoder/compression experiments remain outside version control;
the discarded manual filter/Deflate implementation is removed.

The original Canvas dependency chain was traced through official repositories:

- @napi-rs/canvas 0.1.80 release commit `dda1b258dac667b4c66b94bbd4d70aa79ea4503a`;
  its Skia submodule is `1fdbea293a53b270e3f5e74c92cc6670d68412ff`.
- That Skia DEPS pins Chromium zlib `646b7f569718921d7d4b5b8e22572ff6c76f2596`
  and libpng `ed217e3e601d8e462f7fd1e04bed43ac42212429`. Canvas build flags disable
  system zlib/libpng. The zlib GN target includes architecture-specific optimized
  code. A matching reported zlib version alone does not establish byte identity.
- Skia 144.1 writes sBIT before sRGB; the original Canvas writes sRGB first.
  Production serialization preserves original order without changing chunk data,
  CRC or compressed bytes.

That initial 15/15 observation was Windows-only. The subsequent Linux CI
follow-up below identifies the platform-specific dependency mismatch and its
fixed-source correction. Final CI and container acceptance remain root-owned.

## Test-first and differential evidence

The initial test import failed before implementation. A typed minimal parser stub
was then supplied and the behavior suite produced **32 assertion failures / 2
passes**; this is the implementation RED, not merely an import failure. The source
application and dependency algorithms were then implemented against those tests.

Supplemental tests were captured from the unmodified original, with genuine RED
before each correction:

1. Geometry and pixel probes failed on CropBox/Unicode normalization and alpha
   PNG encoding. The scoped suite became 36 GREEN after the unified Skia path.
2. Bidi fixture failed on source text ordering and ToUnicode glyph metrics.
   Ported the fixed PDF.js category tables and ordering rules, including its
   `end + 1` neutral look-ahead and bracket removal. Standard-font widths use the
   encoded glyph rather than ToUnicode text; invisible format glyphs have no
   advance, and combining marks have zero advance. Original CJK/emoji and repeated
   FB05 normalization behavior are retained.
3. Skewed strokes failed because transforming each polygon side lost the original
   table. Source Rectangle transforms its two opposite corners and constructs an
   axis-aligned rectangle; that exact dependency behavior is now used.

Current scoped suite after independent-review spacing correction: **43 passed**:

- 30 original direct parser/image observations, including original errors,
  whitespace, page separators, image thresholds, upload metadata/order, single
  upload failure, tables and the literal table-marker guard.
- 4 independent D039 cases (two formerly hanging inputs × success/first-upload
  failure). Original four timeout observations remain unchanged. Shared image
  occurrences on later pages complete with page-specific names; no deduplication.
- 5 supplemental original captures: geometry, pixels, bidi, skewed strokes and
  seven-page character spacing/TJ/Cf coverage.
- 4 recovery/concurrency tests: native encode failure preserves text and releases
  the lock; table failure retains content and uploaded images; cancellation during
  upload propagates and a later real parse remains usable; four concurrent real
  parses keep each document's exact PNG bytes/order.

Only external storage recording and explicit fault injection use test doubles;
all PDF parsing/pixel decoding in these tests is real. The image-batch failure
happens inside encoding after native document/page/image access, and a succeeding
parse verifies the resource/lock recovery. The process lock serializes PDFium;
CPU decode/image/table work uses `asyncio.to_thread`. Uploads remain awaited in
source order. Cancellation is not caught as an ordinary extraction/upload error.

The supplemental archive at `tests/fixtures/contracts/v2/pdf-diagnostics` includes
five synthetic PDFs, five unmodified-original reports, three original PNGs,
reproducible capture code and a hash verifier. The capture checks source/package/
lock SHA-256 against the frozen original source manifest before running. All
expectations come from original Node output, never from the Python implementation.

## Verification and remaining boundaries

Executed in the active Windows worktree with the locked Python 3.12 environment:

```powershell
.venv\Scripts\python.exe -m pytest tests/unit/ingestion/test_pdf_parser.py -q
.venv\Scripts\python.exe -m ruff check src/knowledge_hub/modules/ingestion/parsers/pdf*.py tests/unit/ingestion/test_pdf*.py typings/skia.pyi typings/pypdfium2/__init__.pyi
.venv\Scripts\python.exe -m mypy src/knowledge_hub/modules/ingestion/parsers/pdf.py src/knowledge_hub/modules/ingestion/parsers/pdf_decode.py src/knowledge_hub/modules/ingestion/parsers/pdf_bidi.py src/knowledge_hub/modules/ingestion/parsers/pdf_text.py src/knowledge_hub/modules/ingestion/parsers/pdf_tables.py src/knowledge_hub/modules/ingestion/parsers/pdf_images.py
.venv\Scripts\python.exe tests/fixtures/contracts/v2/pdf-diagnostics/verify.py
```

The PDF scoped tests, Ruff and six-module mypy check pass. A diagnostic coverage
run restricted to these six PDF modules reports 93% combined statement/branch
coverage (677 statements, 238 branches); it used `--cov-fail-under=0` to measure
this subset and is not the repository coverage acceptance gate. The root controller owns
full-suite/coverage gates, FastAPI HTTP/real RustFS integration, licensing notices,
Linux packaging/CI, review and version acceptance. This report is not v2 acceptance.

Finite synthetic observations do not prove equivalence for every possible PDF.
Unmeasured inputs include encrypted PDFs, embedded CJK/vertical font programs,
JPEG/CMYK/ICC image color conversion, unusual malformed font/CMap recovery and
large-document process/memory boundaries. The implementation has no OCR, text
reordering improvements, image deduplication or table cleanup beyond original
behavior. D039 is the only authorized original defect repair.

## Source and license attribution inputs

Source material actually read from the installed locked original:

- `pdf-parse/dist/pdf-parse/esm/PDFParse.js`: getPageText/getImage/getPageTables,
  plus `geometry/{Line,LineStore,Point,Rectangle,Shape,Table,TableData}.js`.
  Package author: Mehmet Kozan. Package `LICENSE`: Apache-2.0 (not MIT).
- `pdfjs-dist/legacy/build/pdf.worker.mjs`: src/core/bidi.js fixed categories and
  ordering, src/core/evaluator.js text item geometry/whitespace, and shared Unicode
  normalization. Mozilla Foundation / PDF.js contributors; package `LICENSE` is
  Apache-2.0. The original full source header identifies its copyright holders.
- Python Skia package metadata names Kota Yamaguchi and Hin-Tak Leung;
  `skia_python-144.1.dist-info/licenses/LICENSE` supplies the BSD license text.
  PDFium, Pillow and transitive native licensing remain dependency notice inputs.

Official source pins used for encoder provenance:
[Canvas release](https://github.com/Brooooooklyn/canvas/tree/dda1b258dac667b4c66b94bbd4d70aa79ea4503a),
[Skia DEPS](https://github.com/google/skia/blob/1fdbea293a53b270e3f5e74c92cc6670d68412ff/DEPS).

## Independent review follow-up: character spacing mapping (before code)

Independent review identified that inherited pdfminer `render_string_horizontal`
places Tc before subsequent glyphs and resets that state per Tj, while fixed
PDF.js `buildTextContentItem` applies Tc after each glyph and skips Cf before
both glyph width and spacing. Source `showSpacedText` joins adjacent strings,
flushes on nonzero numeric TJ spacing, and applies Tc plus the numeric offset to
an empty flushed string. Map these source rules to `_Device.render_string`'s
horizontal glyph/operator adapter; retain font decoding, metrics, geometry and
the existing vertical decoder boundary. Capture original adjacent-Tj, Cf/Tc,
empty-Tj and TJ-group results before code. This restores source behavior and is
not a new D039 exception. The independent reviewer now acts as implementer at
the root's explicit request; a separate reviewer will check the correction.

The original seven-page `pdf-spacing` capture is archived independently without
rewriting the four previous captures. It includes Tc=1/4, an invisible U+200E
glyph, adjacent Tj, empty Tj, adjacent TJ strings and zero/consecutive numeric
TJ adjustments. The new real parsing assertion first failed (1 failed / 42
deselected, `.local/v2-pdf-spacing-red.log`). `_Device._horizontal_string` now
preserves source post-glyph spacing, skips Cf before advancing, groups adjacent
TJ strings, and handles empty text/numeric spacing using source rules. It still
uses the same low-level font/glyph decoding and existing geometry builder. The
scoped suite then passed 43 cases, including all existing complete PNG byte
assertions and D039 cases. This correction does not claim new vertical-font or
cross-platform coverage. Full-suite/HTTP/S3/CI acceptance remains root-owned.

## Linux CI follow-up: private fixed compression backend

The earlier Windows-only encoder result was not sufficient for Linux. CI exposed
one alpha PNG whose Linux Skia wheel used system zlib rather than the original
Chromium variant. Actual fixed-original Node Linux produced the same original
Windows PNG bytes, so the expected contract was retained.

The source-to-helper mapping, real RED, native build provenance and formal Linux
GREEN are recorded in [PDF Linux CI investigation](pdf-linux-ci.md). `pdf_png.py`
now applies the original libpng window/CMF/8192-byte chunk rules and the private
fixed Chromium compressor to every non-Windows image. Windows uses its existing
matching bundled Skia encoder. This does not add an original defect repair or
change D039's scope. Whole PNG byte comparisons remain strict.

The installed Linux wheel passes 44 PDF +3 private-codec tests, and all 21 original
PNG records including six new controls compare byte-for-byte. Windows PDF tests
pass 44 cases. New control evidence is separate from all existing frozen captures;
macOS/non-x86 builds and the final repository CI gate remain outside this result.
