"""Run fixed v6's complete pipelines against isolated synthetic services."""

import argparse
import subprocess
from pathlib import Path

from scripts.legacy_v5.launch import synthetic_environment as pipeline_environment
from scripts.legacy_v6.launch import verify_source

MODES = {
    "default": (3112, "knowledge_hub_legacy_v6_pipeline_002", "legacy-v6-pipeline-002", "11"),
    "no-review": (3111, "knowledge_hub_legacy_v6_pipeline_no_review", "legacy-v6-no-review", "10"),
}


def synthetic_environment(mode: str) -> dict[str, str]:
    port, database, vhost, worker = MODES[mode]
    environment = pipeline_environment()
    environment.pop("DOCUMENT_REQUIRE_APPROVAL", None)
    environment.update(
        PORT=str(port),
        POSTGRES_DB=database,
        MONGO_URI=f"mongodb://127.0.0.1:57017/{database}",
        RABBITMQ_URL=f"amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/{vhost}",
        SNOWFLAKE_WORKER_ID=worker,
        EMBEDDING_API_KEY="synthetic-v6-local-only",
        EMBEDDING_MODEL="synthetic-v6",
        OPENAI_API_KEY="synthetic-v6-chat-local-only",
        NO_PROXY="127.0.0.1,localhost",
    )
    if mode == "no-review":
        environment["DOCUMENT_REQUIRE_APPROVAL"] = "false"
    return environment


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--node", default="node")
    parser.add_argument("--mode", choices=MODES, required=True)
    args = parser.parse_args()
    exported = args.source_export.resolve()
    verify_source(exported, args.manifest)
    subprocess.run(
        [args.node, "dist/main.js"], cwd=exported, env=synthetic_environment(args.mode), check=True
    )


if __name__ == "__main__":
    main()
