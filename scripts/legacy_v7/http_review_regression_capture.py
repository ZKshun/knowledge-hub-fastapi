"""Replay unchanged v6 review DTO input bytes through the fixed v7 ValidationPipe."""

import argparse
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from scripts.legacy_v7.launch import ROOT, SOURCE_COMMIT, digest, verify_source


def selected(record: dict[str, Any]) -> bool:
    name = record["case"]["name"]
    return name.startswith(
        ("decision-order-", "decision-approve-review", "decision-reject-review")
    ) or name in {
        f"decision-root-{action}-{index}" for action in ("approve", "reject") for index in (2, 3, 4)
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    exported = ROOT / ".local/legacy-v7"
    source = ROOT / ".local/v7-source-build-manifest.json"
    verify_source(exported, source)
    if args.output.exists():
        raise ValueError("Use a new evidence destination")
    prior = ROOT / "tests/fixtures/contracts/v6/http/observed.json"
    rows = json.loads(prior.read_text(encoding="utf-8"))["observations"]
    inputs = {
        "dtos": [
            {
                "name": row["case"]["name"],
                "dto": "ReviewDecisionDto",
                "value": json.loads(bytes.fromhex(row["case"]["body_hex"])),
                "originalBodyHex": row["case"]["body_hex"],
            }
            for row in rows
            if selected(row)
        ],
        "headers": [],
    }
    args.output.mkdir(parents=True)
    inputs_path = args.output.resolve() / "inputs.json"
    inputs_path.write_text(json.dumps(inputs, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
    collector = Path(__file__).with_name("http_sdk.cjs")
    subprocess.run(
        [
            args.node,
            str(collector),
            str(exported),
            str(inputs_path),
            str(args.output.resolve() / "observed.json"),
        ],
        cwd=ROOT,
        env=os.environ | {"TZ": "UTC", "NO_PROXY": "127.0.0.1,localhost"},
        check=True,
    )
    manifest = {
        "sourceCommit": SOURCE_COMMIT,
        "kind": "original-v7-ValidationPipe-v6-identical-inputs-not-HTTP",
        "sourceManifestSha256": digest(source),
        "originalInputs": {prior.relative_to(ROOT).as_posix(): digest(prior)},
        "recipes": {
            path.relative_to(ROOT).as_posix(): digest(path)
            for path in (Path(__file__), collector, Path(__file__).with_name("launch.py"))
        },
        "outputs": {path.name: digest(path) for path in sorted(args.output.iterdir())},
    }
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
