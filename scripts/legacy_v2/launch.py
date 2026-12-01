"""Start only the verified original with dedicated, synthetic-only DB settings."""

import argparse
import os
import subprocess
from pathlib import Path

from scripts.legacy_v2.capture_http import DATABASE, verify_source


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", required=True, type=Path)
    args = parser.parse_args()
    exported = args.source_export.resolve()
    verify_source(exported)
    environment = os.environ.copy()
    environment.update(
        {
            "PORT": "3102",
            "POSTGRES_HOST": "127.0.0.1",
            "POSTGRES_PORT": "55432",
            "POSTGRES_USER": "kh_test",
            "POSTGRES_PASSWORD": "local-contract-only",
            "POSTGRES_DB": DATABASE,
            "MONGO_URI": f"mongodb://127.0.0.1:57017/{DATABASE}",
            "RUSTFS_ENABLED": "false",
            "TZ": "UTC",
            "SNOWFLAKE_WORKER_ID": "1",
            "SNOWFLAKE_OFFSET": "1704067200000",
        }
    )
    subprocess.run(["node", "dist/main.js"], cwd=exported, env=environment, check=True)


if __name__ == "__main__":
    main()
