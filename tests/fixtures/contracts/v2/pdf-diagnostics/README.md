# Supplemental original PDF observations

All PDFs/images are synthetic. `generate-and-capture.cjs` builds the input PDFs
with Node standard libraries, verifies the original TypeScript source/package/lock
files against the frozen source manifest, and calls the **unmodified compiled Nest
parser** at source `4e4610079bf9fe43d7ee3bf9e2765996556a91e1`.
No original `test-files`, application credentials, database, HTTP, or external
storage is used. The synthetic upload callback writes actual original PNG bytes
and returns deterministic URLs. Each report includes input SHA, compiled parser
SHA, Node version, exact content and original image metadata/hashes.

| Input | Coverage |
| --- | --- |
| `pdf-geometry.pdf` | Character spacing, TJ gaps, baseline changes, font sizes, ligatures, rotated text, CropBox, page rotation |
| `pdf-pixels.pdf` | 51x51 grayscale, seeded 100x100 RGB noise, RGB plus soft mask cycling through all 256 alpha values |
| `pdf-bidi.pdf` | Hebrew/Arabic, European/Arabic numbers, punctuation, combining mark, CJK, emoji, format controls, repeated FB05 source quirk |
| `pdf-strokes.pdf` | Skewed stroked rectangles; source opposite-corner bounds and resulting empty-cell table |
| `pdf-spacing.pdf` | Seven pages: post-glyph Tc across adjacent Tj, Cf early skip, empty Tj, adjacent TJ strings, zero/numeric TJ spacing |

To verify this archive without Node or original repository:

```powershell
.venv\Scripts\python.exe tests/fixtures/contracts/v2/pdf-diagnostics/verify.py
```

To reproduce the original capture from the repository root, first install/build
the fixed original export as documented in `../parser/README.md`, then:

```powershell
$env:LEGACY_V2_DIR = (Resolve-Path .local/legacy-v2).Path
node tests/fixtures/contracts/v2/pdf-diagnostics/generate-and-capture.cjs
```

This intentionally rewrites only this supplemental directory's four inputs/four
reports/three PNGs. `manifest.json` is a frozen hash inventory and is not rewritten
by capture. Compare `verify.py` output after recapture; never regenerate expected
results from the Python port. Original Node runtime: 22.23.2; pdf-parse 2.4.5,
PDF.js 5.4.296, @napi-rs/canvas 0.1.80. The four original cross-page timeouts remain
in `../parser`; D039 repair tests are separate.

The independent-review spacing supplement is captured separately with
`node tests/fixtures/contracts/v2/pdf-diagnostics/capture-spacing.cjs`. It reuses
only the deterministic generator and frozen-source verification prefix of the
original capture script in memory, then calls the same unmodified original
parser. It writes only `pdf-spacing.pdf` and `pdf-spacing.json`; no earlier
input, expected report or PNG is rewritten. The manifest additionally pins this
capture script and both new artifacts (17 files / 5 original captures total).

Python assertions compare full Markdown and complete PNG bytes unchanged. The
original 12 image callback records plus these 3 PNGs currently match on Windows
using the single Skia 144.1 encoding path. Linux CI must independently verify the
same assertions; this archive does not establish cross-platform equivalence.
