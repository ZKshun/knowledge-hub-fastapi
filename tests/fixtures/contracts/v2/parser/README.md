# Original v2 parser baseline (synthetic inputs)

Fixed source: `4e4610079bf9fe43d7ee3bf9e2765996556a91e1`; Node `22.23.2`; original pnpm lock. No source test-files, HTTP service, database or RustFS was used. PDF upload callbacks save original-produced bytes locally and return deterministic synthetic URLs.

The package contains 37 fixtures and 92 observations: 75 returned contents, 13 original exceptions, and **4 unresolved harness timeouts**. These counts describe original behavior, not Python test passes. Direct parsers and FileParserService are separate modes. `images-fail-first` injects a synthetic first-upload failure; it never changes original parser code.

`manifest.json` hashes the full package. `inputs.json` maps fixture ID/features to input hashes. `observations/manifest.json` records source/compiled parser/lock hashes, installed versions, harness hashes and each observation hash. JSON records preserve exact content and UTF-16 length, or original error name/message/status where present. PNG callback files preserve order, fileName, MIME, size, SHA-256 and returned URL. Inputs are synthetic and saved bytes are authoritative: ZIP entry timestamps may differ if fixtures are regenerated.

## Coverage

- TXT/MD: UTF-8/CJK/emoji, BOM/CRLF/lone CR, invalid UTF-8, UTF-16 bytes, whitespace and empty bytes.
- DOCX: paragraphs, Title/Subtitle/English and Chinese headings, inline formatting and escapes, nested lists, header/non-header tables, hyperlink, synthetic inline PNG, empty and corrupt document.
- PPTX: numeric slide order versus reverse presentation order, subTitle, multiline-title duplication, XML entities/br, table, empty slide, no slides and corrupt archive.
- XLSX: sparse cells/rows, empty sheets and zero sheets, bool/number/date, richText/hyperlink, merged cells, error values, formula cached zero/false/empty/missing/value/shared/error, corrupt archive and fallback. Explicit-cache diagnostic proves the original ExcelJS getter drops falsy result fields even when XML contains `<v>0</v>`.
- PDF: basic/two-page/gapped text, ruled tables and literal Markdown table marker suppression, blank/invalid/empty, 49/50/51 pixel threshold and height threshold, image-only, same-page repeat, two-page distinct images, cross-page shared image resource, failure-first upload.

## Important observations

- Non-ZIP PPTX and XLSX fallback can succeed with `---\n---`; do not blanket-reject these inputs in Python.
- Formula cached 0/false/empty values disappear through ExcelJS `cell.value`; merged cells repeat the master value and errors render `[object Object]`.
- DOCX GFM header tables preserve irregular internal newlines; non-header tables retain raw HTML. Images remain data URIs.
- Width or height <=50 does not upload; 51x60 produces PNG. Same-page repeats upload twice and retain indices after a failed first upload. Distinct images on two pages upload in page order.
- Two fixtures reuse the same Image XObject across pages. Four image-mode calls did not settle within 5000ms. `pdf-operator-diagnostic.json` captures the common-object readiness transition, supporting a dependency queue-selection race hypothesis. These are **unresolved observations**, not normal errors, successful comparisons, or an instruction to reproduce a permanent hang.

Not covered: Python comparison, HTTP/multipart/DTO/database behavior, actual S3, encrypted/rotated PDF, complex fonts/ligatures/CMYK/alpha masks, full officeparser fallback input space, large-file performance/process-kill recovery.

## Verify package (no Node needed)

```powershell
python verify-evidence.py
```

## Replay the saved inputs against the original

Export and build the fixed original source with its own lock beforehand. Never point to a different branch's dist. From this package directory, set an absolute path to that isolated original checkout:

```powershell
$env:LEGACY_V2_DIR='D:\path\to\isolated\legacy-v2'
$env:TZ='UTC'
node capture-original.cjs evidence-005
```

The collector requires a new `evidence-NNN` destination and refuses overwrite. It reads this package's `source-manifest.json`; source/compiled parser hashes in the new manifest must match the reference before treating it as the same baseline. It does not need DB or object storage configuration. Four bounded PDF observations take about 20 seconds total.

To regenerate inputs, copy the three generation scripts and collector into a **new empty working folder**. Set `LEGACY_V2_DIR`, run `node generate-fixtures.cjs`, `node extend-fixtures.cjs`, then `node extend2-fixtures.cjs`. Retain the regenerated inputs separately; do not overwrite the archived input bytes and evidence. Generation uses JSZip/ExcelJS installed in the isolated original checkout, plus Node standard modules only. No production Python dependencies were added.
