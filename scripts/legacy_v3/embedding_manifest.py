"""Bind original embedding outputs to fixed source, SDKs and capture recipes."""

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "tests/fixtures/contracts/v3/embedding"
BASELINE_SHA = "4da0599141045f7cf9440c41bdec4e0da00e35ee113bd2baa0276b41caf3337f"


def verify(directory: Path = ARCHIVE) -> int:
    baseline = directory / "original.json"
    if hashlib.sha256(baseline.read_bytes()).hexdigest() != BASELINE_SHA:
        raise ValueError("Original26 embedding golden SHA256 mismatch")
    old = json.loads(baseline.read_text(encoding="utf-8"))
    replay = json.loads((directory / "baseline-replay.json").read_text(encoding="utf-8"))
    if len(old["observations"]) != len(replay["observations"]) or len(old["observations"]) != 26:
        raise ValueError("Original26 replay is incomplete")
    for before, after in zip(old["observations"], replay["observations"], strict=True):
        for key in ("recipe", "wire", "result", "effective", "maxActive"):
            if before.get(key) != after.get(key):
                raise ValueError(f"Original26 replay differs: {before['recipe']['name']}/{key}")
    source = replay["source"]
    if (
        source["commit"] != "96707be645ed649dbf306b2c8585016dbb4f7ebc"
        or source["compiledSha256"] != old["compiledSha256"]
        or {item["name"]: item["version"] for item in source["packages"]}
        != {"@langchain/openai": "1.5.6", "@langchain/core": "1.2.5", "openai": "6.49.0"}
    ):
        raise ValueError("Fixed embedding source/SDK binding mismatch")
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    for item in manifest["artifacts"]:
        path = (ROOT / item["path"]).resolve()
        if (
            not path.is_relative_to(ROOT)
            or hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]
        ):
            raise ValueError(f"Embedding artifact SHA256 mismatch: {item['path']}")
    return len(manifest["artifacts"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.write:
        paths = sorted(path for path in ARCHIVE.glob("*.json") if path.name != "manifest.json")
        paths.extend(sorted(Path(__file__).parent.glob("embedding*.cjs")))
        source = json.loads((ARCHIVE / "baseline-replay.json").read_text(encoding="utf-8"))[
            "source"
        ]
        data = {
            "source": source,
            "original26Sha256": BASELINE_SHA,
            "artifacts": [
                {
                    "path": path.relative_to(ROOT).as_posix(),
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
                for path in paths
            ],
        }
        (ARCHIVE / "manifest.json").write_text(
            json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    print(f"Verified {verify()} original embedding outputs/recipes and fixed SDK provenance")


if __name__ == "__main__":
    main()
