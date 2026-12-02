"""Launch fixed v6 HTTP only against isolated synthetic services."""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

SOURCE_COMMIT = "95917a30f695cb8df97e1f7f0060aeba033b50ab"
DATABASES = {
    "default": (3107, "knowledge_hub_legacy_v6", None),
    "no-review": (3108, "knowledge_hub_legacy_v6_no_review", "false"),
}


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


def synthetic_environment(mode: str) -> dict[str, str]:
    port, database, approval = DATABASES[mode]
    environment = os.environ.copy()
    for key in list(environment):
        if key.startswith(("OPENAI_", "LLM_", "DASHSCOPE_", "KG_", "NEO4J_")):
            del environment[key]
    environment.pop("DOCUMENT_REQUIRE_APPROVAL", None)
    environment.update(
        {
            "PORT": str(port),
            "POSTGRES_HOST": "127.0.0.1",
            "POSTGRES_PORT": "55432",
            "POSTGRES_USER": "kh_test",
            "POSTGRES_PASSWORD": "local-contract-only",
            "POSTGRES_DB": database,
            "MONGO_URI": f"mongodb://127.0.0.1:57017/{database}",
            "RUSTFS_ENABLED": "false",
            "RABBITMQ_ENABLED": "false",
            "RABBITMQ_URL": (
                "amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/legacy-v6"
            ),
            "ELASTICSEARCH_ENABLED": "false",
            "ELASTICSEARCH_NODE": "http://127.0.0.1:59200",
            "EMBEDDING_API_KEY": "synthetic-v6-local-only",
            "EMBEDDING_BASE_URL": "http://127.0.0.1:58103/v1",
            "EMBEDDING_MODEL": "synthetic-v6",
            "EMBEDDING_DIMENSION": "4",
            "OPENAI_API_KEY": "synthetic-v6-chat-local-only",
            "OPENAI_BASE_URL": "http://127.0.0.1:58104/v1",
            "MODEL_NAME": "qwen-plus",
            "NEO4J_ENABLED": "false",
            "NEO4J_URI": "bolt://127.0.0.1:57687",
            "NEO4J_USER": "neo4j",
            "NEO4J_PASSWORD": "local-graph-contract-only",
            "TZ": "UTC",
            "SNOWFLAKE_WORKER_ID": "6" if mode == "default" else "7",
            "SNOWFLAKE_OFFSET": "1704067200000",
            "NO_PROXY": "127.0.0.1,localhost",
        }
    )
    if approval is not None:
        environment["DOCUMENT_REQUIRE_APPROVAL"] = approval
    return environment


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--node", default="node")
    parser.add_argument("--mode", choices=DATABASES, default="default")
    args = parser.parse_args()
    exported = args.source_export.resolve()
    verify_source(exported, args.manifest)
    subprocess.run(
        [args.node, "dist/main.js"], cwd=exported, env=synthetic_environment(args.mode), check=True
    )


if __name__ == "__main__":
    main()
