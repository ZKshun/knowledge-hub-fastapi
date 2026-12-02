"""Start only the owned v7 regression app with approval exactly false after its prior exit."""

import argparse
import json
import os
import subprocess
from pathlib import Path

from scripts.legacy_v7.launch import (
    ROOT,
    SOURCE_COMMIT,
    check_port,
    digest,
    prepare_databases,
    synthetic_environment,
    verify_source,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source = ROOT / ".local/legacy-v7"
    manifest = ROOT / ".local/v7-source-build-manifest.json"
    verify_source(source, manifest)
    check_port("regression")
    prepare_databases(source, "regression", initialize=False)
    if args.output.exists():
        raise ValueError("Use a new startup directory")
    node = "D:/lxs-software/nodejs/node.exe"
    version = subprocess.check_output([node, "--version"], text=True).strip()
    if version != "v22.23.2":
        raise ValueError("Wrong original Node version")
    environment = synthetic_environment("regression") | {"DOCUMENT_REQUIRE_APPROVAL": "false"}
    args.output.mkdir(parents=True)
    with (
        (args.output / "stdout.log").open("wb") as out,
        (args.output / "stderr.log").open("wb") as err,
    ):
        process = subprocess.Popen(
            [node, "dist/main.js"], cwd=source, env=environment, stdout=out, stderr=err
        )
        record = {
            "sourceCommit": SOURCE_COMMIT,
            "node": version,
            "nodePid": process.pid,
            "launcherPid": os.getpid(),
            "port": 43115,
            "database": "knowledge_hub_legacy_v7_regression",
            "approval": "false",
            "recipeSha256": digest(Path(__file__)),
            "baseRecipeSha256": digest(Path(__file__).with_name("launch.py")),
            "sourceManifestSha256": digest(manifest),
        }
        (args.output / "startup.json").write_text(
            json.dumps(record, indent=2) + "\n", encoding="utf-8"
        )
        record["exitCode"] = process.wait()
        (args.output / "completed.json").write_text(
            json.dumps(record, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
