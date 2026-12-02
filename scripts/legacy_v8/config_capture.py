"""Run raw v8 configuration factories without opening application connections."""

import argparse
import os
import subprocess
from pathlib import Path

from scripts.legacy_v8.launch import ROOT, verify_source


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT) or output.exists():
        raise ValueError("Use a new output inside this worktree")
    exported = ROOT / ".local/legacy-v8"
    manifest = ROOT / ".local/v8-source-build-manifest.json"
    verify_source(exported, manifest)
    environment = os.environ.copy()
    for key in list(environment):
        if key.startswith(
            (
                "MAIL_",
                "REDIS_",
                "JWT_",
                "POSTGRES_",
                "MONGO_",
                "RUSTFS_",
                "RABBITMQ_",
                "ELASTICSEARCH_",
                "OPENAI_",
                "LLM_",
                "DASHSCOPE_",
                "KG_",
                "NEO4J_",
                "EMBEDDING_",
            )
        ):
            del environment[key]
    environment.update(TZ="UTC", NO_PROXY="127.0.0.1,localhost")
    subprocess.run(
        [
            "node",
            str(Path(__file__).with_suffix(".cjs")),
            str(exported),
            str(manifest),
            str(output),
        ],
        cwd=exported,
        env=environment,
        check=True,
        timeout=60,
    )
    verify_source(exported, manifest)


if __name__ == "__main__":
    main()
