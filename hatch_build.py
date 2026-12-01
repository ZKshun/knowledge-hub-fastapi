"""Build the source-compatible private PNG dependency on non-Windows platforms."""

import os
import shlex
import subprocess
import sys
import sysconfig
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version: str, build_data: dict) -> None:
        if self.target_name != "wheel":
            return
        # Windows deliberately uses its existing bundled Skia encoder. Its wheel
        # must still not advertise compatibility with Linux, which needs this .so.
        platform = sysconfig.get_platform().replace("-", "_").replace(".", "_")
        build_data["pure_python"] = False
        build_data["tag"] = f"py3-none-{platform}"
        if sys.platform == "win32":
            return
        root = Path(self.root)
        source = root / "vendor/chromium-zlib"
        suffix = ".dylib" if sys.platform == "darwin" else ".so"
        relative = f"knowledge_hub/integrations/png_codec/_chromium_zlib{suffix}"
        output = root / "src" / relative
        temporary = output.with_suffix(output.suffix + ".tmp")
        compiler = shlex.split(os.environ.get("CC", "cc"))
        arguments = [
            *compiler,
            "-O2",
            "-fPIC",
            "-fvisibility=hidden",
            "-dynamiclib" if sys.platform == "darwin" else "-shared",
            "-DCPU_NO_SIMD",
            "-DZLIB_IMPLEMENTATION",
            f"-I{source}",
            str(root / "native/png_codec.c"),
            *(
                str(source / name)
                for name in ("adler32.c", "crc32.c", "deflate.c", "trees.c", "zutil.c")
            ),
            "-o",
            str(temporary),
        ]
        try:
            subprocess.run(arguments, check=True)
            temporary.replace(output)
        except (OSError, subprocess.CalledProcessError) as error:
            raise RuntimeError(
                "Building the private PNG codec requires a C compiler (Debian/Ubuntu: "
                "apt-get install build-essential); see vendor/chromium-zlib/README.md"
            ) from error
        finally:
            temporary.unlink(missing_ok=True)
        # Editable imports point at src; regular wheels include the same generated
        # library under the package. The native artifact is never committed.
        build_data["force_include"][str(output)] = relative
