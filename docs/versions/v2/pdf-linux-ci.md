# PDF Linux CI byte-compatibility investigation

This is a port, not a rewrite. Existing Windows original PNG observations remain
immutable. A platform-dependent expected value is acceptable only if captured from
the same fixed original on that platform; pixel-only comparisons are insufficient.

CI run `46569073423`, job `142375352447`, reported the supplemental alpha-mask PNG
as the sole PDF mismatch: original Windows IDAT 903 bytes, Python Linux IDAT 904.
The byte contract must be determined before changing implementation or tests.

## Mapping before any production change

| Layer | Fixed source | Python/current probe | Required observation |
| --- | --- | --- | --- |
| PDF input | Synthetic `pdf-pixels.pdf`, existing SHA | Same immutable bytes | Input equality |
| PDF decode and Canvas PNG | Original compiled `parsePdf`, source `4e4610079bf9fe43d7ee3bf9e2765996556a91e1`, pdf-parse 2.4.5/PDF.js 5.4.296/Canvas 0.1.80 | Node 22.23.2 Linux isolated container | Actual original Linux PNG, not inferred from Windows |
| Python image encoding | Existing PNG chunk/pixel mapping | Skia Python 144.1 Linux wheel | Whole PNG compared to both original platforms |
| Native backend | Canvas pinned Skia/Chromium zlib | OS-specific Skia wheel build/link flags | Official source plus runtime library/version evidence |

The diagnostic container is independent of PostgreSQL/MongoDB/RustFS containers
and volumes. The repository is mounted read-only; all diagnostic writes go to
`.local/pdf-linux-ci`. No real `.env`, private documents or external object store
is used. Original compiled parser and Markdown utility files are copied unchanged.

## Confirmed source and implementation mapping

Original Node Linux produced the same 15 complete PNG byte strings as the frozen
Windows observations. Python Linux reproduced the CI failure: 42 PDF tests pass,
the alpha PNG assertion fails at byte 65 (IDAT length 904 instead of 903). Six
additional synthetic images with window/chunk-boundary dimensions were captured
from both original platforms and are also byte-identical across them.

Skia Python 144.1's Windows build disables system zlib, while its Linux build
inherits `skia_use_system_zlib = is_official_build`. The actual Linux wheel's
`ldd` output reaches system `libz.so.1`, and `zlibVersion()` reports 1.2.13.
Original Canvas disables system zlib and pins Chromium
`646b7f569718921d7d4b5b8e22572ff6c76f2596` (`1.3.0.1-motley`). Its default
ANZAC++ dictionary insertion differs from stock zlib's Rabin-Karp hash. A private
scalar build of that exact source reproduced **21/21** complete PNGs; scalar
checksums/sliding-table operations preserve the compressed stream.

Before implementation, the accepted mapping is:

| Original rule | Python responsibility |
| --- | --- |
| Canvas pixel/PNG filtering | Existing `pdf_images.py`; keep real Skia output |
| Private fixed Chromium zlib, level 6/memLevel 8/Z_FILTERED | Typed `integrations.png_codec.compress_filtered` (root-owned native build/binding) |
| `png_deflate_claim` window reduction using uncompressed size +262 | `pdf_png.py`, uniformly for every non-Windows image |
| `optimize_cmf` header reduction using uncompressed size | `pdf_png.py`; do not confuse final PNG header with initial compression window |
| `PNG_ZBUF_SIZE=8192` and chunk CRC | `pdf_png.py`; combine filtered IDAT stream, recompress and split into source-sized chunks |
| Windows original bundled Skia backend | Preserve the already matching encoder without recompression |

No golden is replaced, no pixel normalization or fixture selection is introduced,
and no process-wide zlib replacement/Node production dependency is used. Missing
private native library is an explicit failure, never a fallback to system zlib.

## Formal verification

The final Python adapter preserves Skia's filtered scanlines and source PNG
metadata, uniformly recompressing every non-Windows image through the private
fixed dependency. Windows retains the proven bundled Skia path. The source
libpng +262 compression-window rule and subsequent CMF optimization are separate;
all output IDAT chunks use 8192 bytes except the final remainder.

Verified on 2026-12-01 in the isolated `kh-pdf-ci-probe` container:

- Original Node Linux: 15/15 existing complete PNGs equal Windows. Six additional
  control PNGs also equal original Windows byte-for-byte.
- Before the production change: existing PDF suite **1 failed / 42 passed**;
  the sole failure is the alpha PNG assertion. With new controls, direct PNG
  comparison is 18/21 exact.
- Fixed-source C prototype: 21/21 complete PNGs match; whole-input NO_FLUSH and
  per-row NO_FLUSH streams are identical before finalization for all samples.
- Formal package build with the root-owned Hatch hook produced and installed
  `knowledge_hub_fastapi-0.2.0-py3-none-linux_x86_64.whl` (162117 bytes,
  SHA-256 `3846c0bedc46baee12b1c7173dfe26b4f82a18b32b793c250d4f7bac4b3bccd3`).
  This identifies the observed interim build, not a promise about subsequent
  license/package metadata changes.
- Without PYTHONPATH or Node involvement, installed-wheel PDF tests **44 passed**
  and private-codec tests **3 passed**, jointly **47 passed** in 2.83 seconds.
  A separate direct installed-wheel image comparison is 21/21 exact.
- The loaded private library reports `1.3.0.1-motley`, links libc only, exports
  `kh_png_deflate`, `kh_png_deflate_bound`, `kh_zlib_version`, and leaves Python's
  normal system zlib at 1.2.13. No global symbol/library injection is used.
- Windows PDF tests **44 passed** with the same unchanged golden bytes.

The portable control archive is `tests/fixtures/contracts/v2/pdf-linux-ci`; its
capture script was rerun successfully on both original platforms. Raw temporary
container setup/build diagnostics remain under `.local/pdf-linux-ci`. Tests run
against actual PDF parsing and native codecs, not mocked PNG expectations.

The root controller owns final sdist/wheel/license packaging, complete test suite,
CI rerun and acceptance. macOS and non-x86 Linux were not run; supported build
paths do not constitute validation on those platforms.


## Source-distribution and wheel check

The controller built a Windows platform wheel and sdist, preserving all 18
third-party license files and 24 upstream source files byte-for-byte. Deliberate
foreign `.so`, `.dylib` and temporary artifacts placed in the source package were
excluded from both the Windows wheel and sdist. The same sdist was unpacked in
the isolated Linux container and built into a `py3-none-linux_x86_64` wheel,
containing exactly the current private `.so` and all 18 licenses. Python `-I`
loaded the unpacked wheel and completed a compression/decompression smoke test;
the private library exports only its three `kh_*` functions and links libc only.

An editable install in a separate container venv was also exercised. Changing a
C source comment in the disposable extracted source, then repeating `uv pip
install --no-deps --editable`, rebuilt the private library. The repository source
was not changed by this cache experiment. Packaging review corrected the recursive
uv cache globs to `native/**/*` and `vendor/**/*` and added `CC` as an input.

Observed artifacts (before subsequent acceptance-document changes):

| Artifact | SHA-256 |
| --- | --- |
| Windows wheel | `d394e0e2eee581601994ecd5e2cd1197c4c7137308b84006164389286e9f9c22` |
| Shared sdist | `bd9735740337a5c3f44e241ecbc0e86a2efa5eee64b31a0b4d0fbd11ed20a0f9` |
| Linux wheel built from that sdist | `e7f45f59f8e98852f167ef7813c40fae9663abe05a0f127b2b704d6e4a9b4b28` |

Reports are `.local/v2-native-windows-package-audit.json` and
`.local/pdf-linux-ci/native-linux-package-audit.json`. The complete quality
workflow now builds the sdist/platform wheel as well as testing the editable
installation. macOS/non-x86 execution remains unverified.
