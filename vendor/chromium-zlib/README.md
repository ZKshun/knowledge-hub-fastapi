# Fixed PNG compression dependency

This directory contains an **unmodified subset** of Chromium zlib commit
`646b7f569718921d7d4b5b8e22572ff6c76f2596`, version `1.3.0.1-motley`.
The [upstream source](https://chromium.googlesource.com/chromium/src/third_party/zlib/+/646b7f569718921d7d4b5b8e22572ff6c76f2596/)
and per-file hashes are recorded in `manifest.json`. `README.chromium` and
`LICENSE` are preserved verbatim. Our wrapper is outside this directory in
`native/png_codec.c`; it does not modify upstream files.
Chromium-authored files additionally retain the upstream BSD terms from its
recorded GitOrigin-RevId, reproduced in
[`chromium-2f39ac8-BSD.txt`](../../licenses/third-party/chromium-2f39ac8-BSD.txt).
The complete distribution notices are in [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md).

The original Canvas 0.1.80 and skia-python 144.1 both pin this Chromium fork.
The Linux Skia wheel instead links system zlib, which changes complete PNG bytes.
See [the source mapping and observations](../../docs/versions/v2/pdf-linux-ci.md).

On Linux, installing from source (`uv sync` or building a wheel) needs a C compiler
and libc headers, e.g. `sudo apt-get install build-essential`. The Hatch hook builds
only `adler32.c`, `crc32.c`, `deflate.c`, `trees.c` and `zutil.c` into the package's
private `_chromium_zlib.so`. Windows uses the already matching bundled Skia codec
and needs no compiler. macOS uses the same hook with a `.dylib`, but has not been
accepted by this project's Windows/Linux verification.

The fixed build uses `CPU_NO_SIMD` and `ZLIB_IMPLEMENTATION`, retaining Chromium's
default ANZAC++ dictionary hash. **Do not** enable the stock-hash compatibility
macros `CHROMIUM_ZLIB_NO_CASTAGNOLI` or `USE_ZLIB_RABIN_KARP_ROLLING_HASH`.
Level 6, memory level 8 and `Z_FILTERED` match the source encoder. The per-image
window and PNG CMF/chunk rules live in `pdf_png.py`. Only the three `kh_*` wrapper
symbols are exported; Chromium-prefixed internals have hidden visibility. The
process's standard zlib, Pillow and other libraries are not replaced.

Regular wheels carry a platform tag and the generated native binary. The source
distribution carries the wrapper, this pinned source and its notices so it can
build independently. Editable installs generate the ignored binary beside the
Python binding. A missing or incompatible codec fails explicitly; it never
silently uses system zlib. A source edit to the build hook, wrapper or vendor
files invalidates uv's project build cache.
