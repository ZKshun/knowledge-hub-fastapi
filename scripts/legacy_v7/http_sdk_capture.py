"""Record fixed original ValidationPipe and Passport extraction with finite synthetic inputs."""

import argparse
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from scripts.legacy_v7.http_cases import auth_dto_cases, decision_cases, unicode_email_cases
from scripts.legacy_v7.launch import ROOT, SOURCE_COMMIT, digest, verify_source


def inputs() -> dict[str, object]:
    dto_inputs: list[dict[str, object]] = []
    for case in auth_dto_cases() + unicode_email_cases() + decision_cases():
        if case.path.startswith("/auth/"):
            name = {"login": "LoginDto", "register": "RegisterDto", "refresh": "RefreshTokenDto"}[
                case.path.rsplit("/", 1)[1]
            ]
        else:
            name = "ReviewDecisionDto"
        try:
            body = json.loads(bytes.fromhex(case.body_hex))
        except json.JSONDecodeError:
            continue
        dto_inputs.append({"name": case.name, "dto": name, "value": body})
    for name in ("LoginDto", "RegisterDto", "RefreshTokenDto", "ReviewDecisionDto"):
        dto_inputs.append({"name": name + "-undefined", "dto": name, "undefined": True})
    header_values: list[object] = [
        None,
        "",
        0,
        False,
        [],
        {},
        ["Bearer one"],
        "Bearer",
        "Bearer ",
        "Bearer one",
        "bearer one",
        "BEARER one",
        "Basic one",
        "Bearer  one",
        "Bearer\tone",
        " Bearer one",
        "Bearer one two",
        "junk Bearer one",
        "Bearer one,two",
        "Bearer\none",
        "Bearer\r\none",
        "Bearer\u00a0one",
        "Bearer\ufeffone",
        "Bearer\u200bone",
        "Bearer\u0085one",
    ]
    return {"dtos": dto_inputs, "headers": header_values}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    exported = ROOT / ".local/legacy-v7"
    manifest_path = ROOT / ".local/v7-source-build-manifest.json"
    verify_source(exported, manifest_path)
    if args.output.exists():
        raise ValueError("Use a new SDK evidence destination")
    args.output.mkdir(parents=True)
    input_path = args.output.resolve() / "inputs.json"
    input_path.write_text(
        json.dumps(inputs(), ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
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
    )
    recipes = [
        Path(__file__),
        collector,
        Path(__file__).with_name("http_cases.py"),
        Path(__file__).with_name("launch.py"),
    ]
    manifest = {
        "sourceCommit": SOURCE_COMMIT,
        "kind": "original-v7-ValidationPipe-and-Passport-direct-not-HTTP",
        "capturedAt": datetime.now(UTC).isoformat(),
        "sourceManifestSha256": digest(manifest_path),
        "recipes": {p.relative_to(ROOT).as_posix(): digest(p) for p in recipes},
        "outputs": {p.name: digest(p) for p in sorted(args.output.iterdir()) if p.is_file()},
    }
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
