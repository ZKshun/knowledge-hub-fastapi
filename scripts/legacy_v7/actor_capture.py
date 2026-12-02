"""Capture fixed v7 actor/reviewer evidence only in a new dedicated database."""

import argparse
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = "84bc6b1054354b3b5bdff9a24e11f82fdbf07160"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", type=Path, default=ROOT / ".local/legacy-v7")
    parser.add_argument(
        "--manifest", type=Path, default=ROOT / ".local/v7-source-build-manifest.json"
    )
    parser.add_argument("--node", default="D:/lxs-software/nodejs/node.exe")
    parser.add_argument("--database", default="knowledge_hub_legacy_v7_actor")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    exported, manifest, output = (
        args.source_export.resolve(),
        args.manifest.resolve(),
        args.output.resolve(),
    )
    if not output.is_relative_to(ROOT) or output.exists():
        raise ValueError("Use a new evidence destination inside this Python workspace")
    if exported.name != "legacy-v7" or (exported / ".env").exists():
        raise ValueError("Only fixed legacy-v7 without an implicit .env")
    if not re.fullmatch(r"knowledge_hub_legacy_v7_actor(?:_[a-z0-9]{1,16})?", args.database):
        raise ValueError("Only a new dedicated v7 actor database is allowed")
    source = json.loads(manifest.read_bytes())
    if source["source_commit"] != SOURCE:
        raise ValueError("Unexpected original source")
    environment = os.environ.copy()
    for name in list(environment):
        if name.startswith(("OPENAI_", "LLM_", "DASHSCOPE_", "NEO4J_", "JWT_")):
            del environment[name]
    environment.update(
        TZ="UTC",
        SNOWFLAKE_WORKER_ID="37",
        SNOWFLAKE_OFFSET="1704067200000",
        NO_PROXY="127.0.0.1,localhost,::1",
        no_proxy="127.0.0.1,localhost,::1",
    )
    subprocess.run(
        [
            args.node,
            str(Path(__file__).with_suffix(".cjs")),
            str(exported),
            str(manifest),
            str(output),
            args.database,
        ],
        cwd=ROOT,
        env=environment,
        check=True,
    )


if __name__ == "__main__":
    main()
