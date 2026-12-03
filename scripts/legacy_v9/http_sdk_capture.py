"""Run fixed v9 SDK observations only after root authorizes the full static gate."""

import argparse
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from scripts.legacy_v9.http_dto_cases import inputs
from scripts.legacy_v9.http_evidence import evidence_run, node_environment
from scripts.legacy_v9.http_launch import (
    BUILD_MANIFEST_SHA256,
    ROOT,
    SOURCE_COMMIT,
    digest,
    verify_source,
)


def verify_sdk_bindings(exported: Path, output: Path) -> None:
    before = json.loads((output / "sdk-dependencies-before.json").read_text(encoding="utf-8"))
    ending = json.loads((output / "sdk-dependencies-ending.json").read_text(encoding="utf-8"))
    if not before:
        raise ValueError("Expected actual SDK dependency bindings")
    for relative, expected in before.items():
        file = exported / relative
        if not file.resolve().is_relative_to(exported.resolve()):
            raise ValueError("Unexpected SDK binding outside fixed export")
        if ending.get(relative) != expected or digest(file) != expected.get("sha256"):
            raise ValueError(f"SDK dependency changed during capture: {relative}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--node", default="node")
    parser.add_argument("--manifest-sha256", required=True, choices=(BUILD_MANIFEST_SHA256,))
    args = parser.parse_args()
    exported = ROOT / ".local/legacy-v9"
    source_manifest = ROOT / ".local/v9-source-build-manifest.json"
    recipes = [
        Path(__file__),
        Path(__file__).with_name("http_sdk.cjs"),
        Path(__file__).with_name("http_dto_cases.py"),
        Path(__file__).with_name("http_launch.py"),
        Path(__file__).with_name("http_evidence.py"),
        ROOT / "scripts/legacy_v8/http_dto_cases.py",
    ]
    with evidence_run(args.output, recipes, exported, source_manifest) as (stdout, stderr):
        verify_source(exported, source_manifest, args.manifest_sha256)
        if (
            subprocess.check_output(
                [args.node, "--version"], text=True, env=node_environment()
            ).strip()
            != "v22.23.2"
        ):
            raise ValueError("Expected fixed Node v22.23.2")
        before = {p.relative_to(ROOT).as_posix(): digest(p) for p in recipes}
        input_path = args.output.resolve() / "inputs.json"
        input_path.write_text(
            json.dumps(inputs(), ensure_ascii=True, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        started = datetime.now(UTC).isoformat()
        environment = node_environment()
        environment.update({"TZ": "UTC", "NO_PROXY": "127.0.0.1,localhost"})
        subprocess.run(
            [
                args.node,
                str(recipes[1]),
                str(exported),
                str(input_path),
                str(args.output.resolve() / "observed.json"),
            ],
            cwd=ROOT,
            env=environment,
            check=True,
            timeout=90,
            stdout=stdout,
            stderr=stderr,
        )
        verify_source(exported, source_manifest, args.manifest_sha256)
        after = {p.relative_to(ROOT).as_posix(): digest(p) for p in recipes}
        if before != after:
            raise ValueError("SDK recipe changed during capture; keep failed evidence")
        verify_sdk_bindings(exported, args.output)
        manifest = {
            "sourceCommit": SOURCE_COMMIT,
            "started": started,
            "finished": datetime.now(UTC).isoformat(),
            "kind": "original-v9-direct-ValidationPipe-and-guards-not-HTTP",
            "sourceManifestSha256": digest(source_manifest),
            "recipes": before,
            "endingRecipes": after,
        }
    manifest["outputs"] = {p.name: digest(p) for p in sorted(args.output.iterdir()) if p.is_file()}
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=True, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
