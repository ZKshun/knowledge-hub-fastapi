"""Launch only the fixed v8 DTO/primitive-pipe collector, after the static gate."""

import argparse
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from scripts.legacy_v8.launch import ROOT, SOURCE_COMMIT, digest, verify_source

from scripts.legacy_v8.http_dto_cases import inputs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    exported = ROOT / ".local/legacy-v8"
    source_manifest = ROOT / ".local/v8-source-build-manifest.json"
    verify_source(exported, source_manifest)
    if args.output.exists():
        raise ValueError("Use a new SDK evidence directory")
    args.output.mkdir(parents=True)
    input_path = args.output.resolve() / "inputs.json"
    primitives: list[dict[str, object]] = [{"name": "undefined", "undefined": True}]
    for i, value in enumerate(
        (None, "", " ", "a", 0, False, [], ["a"], ["a", "b"], {}, {"toString": None}, "中")
    ):
        primitives.append({"name": f"primitive-{i}", "value": value})
    input_path.write_text(
        json.dumps({"dtos": inputs(), "primitives": primitives}, ensure_ascii=True, indent=2)
        + "\n",
        encoding="utf-8",
    )
    collector = Path(__file__).with_name("http_sdk.cjs")
    environment = os.environ.copy()
    environment.update({"TZ": "UTC", "NO_PROXY": "127.0.0.1,localhost"})
    subprocess.run(
        [
            args.node,
            str(collector),
            str(exported),
            str(input_path),
            str(args.output.resolve() / "observed.json"),
        ],
        cwd=ROOT,
        env=environment,
        check=True,
        timeout=60,
    )
    verify_source(exported, source_manifest)
    recipes = [
        Path(__file__),
        collector,
        Path(__file__).with_name("http_dto_cases.py"),
        Path(__file__).with_name("launch.py"),
    ]
    manifest = {
        "sourceCommit": SOURCE_COMMIT,
        "capturedAt": datetime.now(UTC).isoformat(),
        "kind": "original-v8-ValidationPipe-direct-not-HTTP",
        "sourceManifestSha256": digest(source_manifest),
        "recipes": {p.relative_to(ROOT).as_posix(): digest(p) for p in recipes},
        "outputs": {p.name: digest(p) for p in sorted(args.output.iterdir()) if p.is_file()},
    }
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
