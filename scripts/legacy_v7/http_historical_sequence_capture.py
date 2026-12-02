"""Re-observe frozen v6 HTTP case bytes on the exclusively owned v7 regression app."""

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import httpx

from scripts.legacy_v7.http_regression_capture import RegressionDatabase
from scripts.legacy_v7.http_support import mint
from scripts.legacy_v7.launch import ROOT, SOURCE_COMMIT, digest, prepare_databases, verify_source


def capture(group: str, output: Path) -> None:
    source = ROOT / ".local/v7-source-build-manifest.json"
    exported = ROOT / ".local/legacy-v7"
    verify_source(exported, source)
    prepare_databases(exported, "regression", initialize=False)
    if output.exists():
        raise ValueError("Use a new evidence directory")
    old = (
        ROOT
        / "tests/fixtures/contracts/v6/http"
        / {"default": "observed.json", "uri": "uri.json", "no-review": "no-review.json"}[group]
    )
    prior = json.loads(old.read_text(encoding="utf-8"))
    database = RegressionDatabase()
    bindings: dict[str, str] = {}
    observations: list[dict[str, Any]] = []
    token = mint({"sub": "1000000000000000001", "type": "access", "iat": 1})
    output.mkdir(parents=True)
    try:
        database.seed({"postgres": [], "mongo": []})
        assert database.snapshot() == {"postgres": [], "mongo": []}
        with (
            httpx.Client(
                base_url="http://127.0.0.1:43115",
                trust_env=False,
                timeout=30,
                headers={"Authorization": "Bearer " + token},
            ) as client,
            (output / "raw.jsonl").open("x", encoding="utf-8") as stream,
        ):
            actor = client.get("/auth/me").json()
            assert actor["userId"] == "1000000000000000001" and actor["roles"] == [
                "ROLE_ADMIN",
                "ROLE_REVIEWER",
            ]
            for row in prior["observations"]:
                case = (
                    row["case"]
                    if group != "uri"
                    else {
                        "name": row["name"],
                        "method": row["method"],
                        "path": row["path"],
                        "body_hex": row["bodyHex"],
                        "content_type": "application/json",
                        "bind": [],
                    }
                )
                target = case["path"].format_map(bindings)
                response = client.request(
                    case["method"],
                    target,
                    content=bytes.fromhex(case["body_hex"]),
                    headers={"Content-Type": case["content_type"]} if case["content_type"] else {},
                )
                if case["bind"] and response.status_code < 300:
                    for name, key in case["bind"]:
                        bindings[name] = response.json()[key]
                if group == "uri":
                    observed = {
                        "name": case["name"],
                        "method": case["method"],
                        "path": target,
                        "bodyHex": case["body_hex"],
                        "status": response.status_code,
                        "headers": dict(response.headers),
                        "responseHex": response.content.hex(),
                    }
                else:
                    observed = {
                        "case": case,
                        "path": target,
                        "response": {
                            "status": response.status_code,
                            "headers": dict(response.headers),
                            "bodyHex": response.content.hex(),
                            "sha256": hashlib.sha256(response.content).hexdigest(),
                        },
                    }
                stream.write(json.dumps(observed, ensure_ascii=True) + "\n")
                stream.flush()
                observations.append(observed)
            after = database.snapshot()
    finally:
        database.close()
    record = {
        "sourceCommit": SOURCE_COMMIT,
        "kind": "original-v7-historical-v6-identical-request-bytes",
        "group": group,
        "requireApproval": "false" if group == "no-review" else "default",
        "actor": actor,
        "authorization": "Bearer " + token,
        "bindings": bindings,
        "observations": observations,
        "state": after,
    }
    (output / "observed.json").write_text(
        json.dumps(record, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
    )
    recipes = [
        Path(__file__),
        Path(__file__).with_name("http_regression_capture.py"),
        Path(__file__).with_name("http_support.py"),
        Path(__file__).with_name("launch.py"),
    ]
    manifest = {
        "sourceCommit": SOURCE_COMMIT,
        "sourceManifestSha256": digest(source),
        "priorInput": {old.relative_to(ROOT).as_posix(): digest(old)},
        "recipes": {p.relative_to(ROOT).as_posix(): digest(p) for p in recipes},
        "outputs": {p.name: digest(p) for p in output.iterdir()},
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"group": group, "observations": len(observations)}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=("default", "uri", "no-review"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    capture(args.group, args.output)


if __name__ == "__main__":
    main()
