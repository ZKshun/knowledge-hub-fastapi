"""Capture fixed original v6 HTTP responses; only the isolated loopback instance is allowed."""

import argparse
import asyncio
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

from scripts.legacy_v6.http_cases import cases

ROOT = Path(__file__).resolve().parents[2]
SOURCE = "95917a30f695cb8df97e1f7f0060aeba033b50ab"


def verify_source() -> dict[str, object]:
    manifest_path = ROOT / ".local/v6-source-build-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["source_commit"] != SOURCE:
        raise ValueError("Unexpected original source")
    exported = ROOT / ".local/legacy-v6"
    if (exported / ".env").exists():
        raise ValueError("Original evidence must not read an implicit .env")
    for item in manifest["source_files"] + manifest["compiled_files"]:
        if hashlib.sha256((exported / item["path"]).read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError(f"Original file changed: {item['path']}")
    return {
        "path": manifest_path.name,
        "sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
    }


async def capture(output: Path) -> None:
    if await asyncio.to_thread(output.exists):
        raise ValueError("Capture must use a new destination")
    source_manifest = verify_source()
    bindings: dict[str, str] = {}
    observations: list[dict[str, object]] = []
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:3107", trust_env=False, timeout=20
    ) as client:
        for case in cases():
            path = case.path.format_map(bindings)
            headers = {"content-type": case.content_type} if case.content_type else {}
            started = datetime.now(UTC).isoformat()
            response = await client.request(
                case.method, path, content=bytes.fromhex(case.body_hex), headers=headers
            )
            if case.bind and response.status_code < 300:
                body = response.json()
                for name, field in case.bind:
                    bindings[name] = body[field]
            observations.append(
                {
                    "case": case.record(),
                    "path": path,
                    "started": started,
                    "finished": datetime.now(UTC).isoformat(),
                    "response": {
                        "status": response.status_code,
                        "headers": dict(response.headers),
                        "bodyHex": response.content.hex(),
                        "sha256": hashlib.sha256(response.content).hexdigest(),
                    },
                }
            )
    recipe_paths = [Path(__file__), Path(__file__).with_name("http_cases.py")]
    record = {
        "sourceCommit": SOURCE,
        "kind": "original-v6-real-http-disabled-index-services",
        "sourceManifest": source_manifest,
        "recipes": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in recipe_paths},
        "bindings": bindings,
        "observations": observations,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(record, stream, ensure_ascii=True, indent=2)
        stream.write("\n")
    print(json.dumps({"observations": len(observations), "bindings": len(bindings)}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(capture(parser.parse_args().output))


if __name__ == "__main__":
    main()
