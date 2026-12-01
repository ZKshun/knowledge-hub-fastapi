"""Hash original vector captures and their recipes; never import the Python adapter."""

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "tests/fixtures/contracts/v3/vector"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    manifest = ARCHIVE / "supplement-manifest.json"
    if args.write:
        paths = sorted(path for path in ARCHIVE.glob("*.json") if path != manifest)
        paths.extend(sorted(Path(__file__).parent.glob("vector*.cjs")))
        artifacts = [
            {
                "path": path.relative_to(ROOT).as_posix(),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            for path in paths
        ]
        manifest.write_text(
            json.dumps(
                {
                    "sourceCommit": "96707be645ed649dbf306b2c8585016dbb4f7ebc",
                    "artifacts": artifacts,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
    data = json.loads(manifest.read_text(encoding="utf-8"))
    for item in data["artifacts"]:
        path = (ROOT / item["path"]).resolve()
        if not path.is_relative_to(ROOT):
            raise ValueError("Archive path escaped repository")
        if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError(f"SHA256 mismatch: {item['path']}")
    print(f"Verified {len(data['artifacts'])} original capture/recipe artifacts")


if __name__ == "__main__":
    main()
