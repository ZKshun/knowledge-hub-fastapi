"""Generate inputs and capture the verified fixed Node parser into an explicit output dir."""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPOSITORY = ROOT.parents[4]


def capture(legacy: Path, output: Path) -> None:
    legacy, output = legacy.resolve(), output.resolve()
    if output == ROOT or ROOT in output.parents:
        raise ValueError("Capture into a new local directory; preserve the committed raw evidence")
    if output == legacy or legacy in output.parents or output.exists():
        raise ValueError("Choose a new output directory outside the fixed original export")
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from pathlib import Path; from scripts.legacy_v2.capture_http import verify_source; "
            "import sys; verify_source(Path(sys.argv[1]))",
            str(legacy),
        ],
        cwd=REPOSITORY,
        check=True,
    )
    subprocess.run([sys.executable, str(ROOT / "generate.py"), str(output)], check=True)
    result = subprocess.run(
        ["node", str(ROOT / "capture-original.cjs"), str(legacy), str(output)],
        cwd=REPOSITORY,
        check=True,
        capture_output=True,
        timeout=60,
    )
    (output / "observations.json").write_bytes(result.stdout)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    capture(args.legacy, args.output)
