"""Run immutable fixed-original controlled auth/activation/reset captures after static gate."""

import argparse
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = "7c36ac86e3860f240c0dc9740177c6d505aaff52"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", type=Path, default=ROOT / ".local/legacy-v8")
    parser.add_argument(
        "--manifest", type=Path, default=ROOT / ".local/v8-source-build-manifest.json"
    )
    parser.add_argument("--node", default="D:/lxs-software/nodejs/node.exe")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    exported = args.source_export.resolve()
    if not output.is_relative_to(ROOT) or output.exists():
        raise ValueError("Use a new evidence destination inside this worktree")
    if exported.name != "legacy-v8" or (exported / ".env").exists():
        raise ValueError("Require fixed legacy-v8 export without implicit .env")
    manifest = json.loads(args.manifest.read_bytes())
    if manifest["source_commit"] != SOURCE:
        raise ValueError("Unexpected original source")
    environment = os.environ.copy()
    for name in list(environment):
        if name.startswith(("MAIL_", "REDIS_", "OPENAI_", "LLM_", "DASHSCOPE_", "NEO4J_")):
            del environment[name]
    environment.update(TZ="UTC", NO_PROXY="127.0.0.1,localhost,::1")
    subprocess.run(
        [
            args.node,
            str(Path(__file__).with_suffix(".cjs")),
            str(exported),
            str(args.manifest),
            str(output),
        ],
        cwd=ROOT,
        env=environment,
        check=True,
    )


if __name__ == "__main__":
    main()
