"""Launch the fixed original v4 against explicitly isolated synthetic services."""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

SOURCE_COMMIT = "3199525bd11e7ea78de1c20217bb0b2ebab44420"
DATABASE = "knowledge_hub_legacy_v4"


def verify_source(exported: Path, manifest_path: Path) -> None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["source_commit"] != SOURCE_COMMIT:
        raise ValueError("Unexpected original source commit")
    for item in manifest["source_files"] + manifest["compiled_files"]:
        raw = (exported / item["path"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != item["sha256"]:
            raise ValueError(f"Changed original evidence file: {item['path']}")
    if (exported / ".env").exists():
        raise ValueError("Original export must not contain an implicit .env")


def synthetic_environment() -> dict[str, str]:
    environment = os.environ.copy()
    environment.update(
        {
            "PORT": "3105",
            "POSTGRES_HOST": "127.0.0.1",
            "POSTGRES_PORT": "55432",
            "POSTGRES_USER": "kh_test",
            "POSTGRES_PASSWORD": "local-contract-only",
            "POSTGRES_DB": DATABASE,
            "MONGO_URI": f"mongodb://127.0.0.1:57017/{DATABASE}",
            "RUSTFS_ENABLED": "false",
            "RABBITMQ_ENABLED": "true",
            "RABBITMQ_URL": (
                "amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/legacy-v4"
            ),
            "ELASTICSEARCH_ENABLED": "true",
            "ELASTICSEARCH_NODE": "http://127.0.0.1:59200",
            "EMBEDDING_API_KEY": "synthetic-v4-local-only",
            "EMBEDDING_BASE_URL": "http://127.0.0.1:58103/v1",
            "EMBEDDING_MODEL": "synthetic-v4",
            "EMBEDDING_DIMENSION": "4",
            "EMBEDDING_BATCH_SIZE": "10",
            "RAG_CHUNK_SIZE": "512",
            "RAG_CHUNK_OVERLAP": "64",
            "TZ": "UTC",
            "SNOWFLAKE_WORKER_ID": "4",
            "SNOWFLAKE_OFFSET": "1704067200000",
        }
    )
    return environment


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    exported = args.source_export.resolve()
    verify_source(exported, args.manifest)
    subprocess.run(
        [args.node, "dist/main.js"], cwd=exported, env=synthetic_environment(), check=True
    )


if __name__ == "__main__":
    main()
