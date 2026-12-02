"""Run v6 against a separate store for historical request replay."""

import argparse
import subprocess
from pathlib import Path

from scripts.legacy_v6.launch import synthetic_environment, verify_source

DATABASE = "knowledge_hub_legacy_v6_regression"
MONGO_APP_NAME = "kh-v6-http-regression"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    exported = args.source_export.resolve()
    verify_source(exported, args.manifest)
    environment = synthetic_environment("default")
    environment.update(
        PORT="3109",
        POSTGRES_DB=DATABASE,
        MONGO_URI=f"mongodb://127.0.0.1:57017/{DATABASE}?appName={MONGO_APP_NAME}",
        SNOWFLAKE_WORKER_ID="8",
    )
    subprocess.run([args.node, "dist/main.js"], cwd=exported, env=environment, check=True)


if __name__ == "__main__":
    main()
