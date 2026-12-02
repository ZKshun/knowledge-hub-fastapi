"""Keep the fixed source/build/SDK/recipe bindings and raw SMTP bytes reviewable."""

import hashlib
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "tests/fixtures/contracts/v8"
ARCHIVES = [
    "auth-flow/controlled",
    "infra/real",
    "infra/retry",
    "infra/smtp",
    "infra/supplement",
    "infra/review-fixes",
]


@pytest.mark.parametrize("name", ARCHIVES)
def test_infra_original_provenance(name: str) -> None:
    directory = FIXTURE / name
    archive = json.loads((directory / "archive-manifest.json").read_bytes())
    for relative, expected in archive["files"].items():
        assert hashlib.sha256((directory / relative).read_bytes()).hexdigest() == expected
    for manifest_path in directory.rglob("manifest.json"):
        manifest = json.loads(manifest_path.read_bytes())
        assert manifest["sourceCommit"] == "7c36ac86e3860f240c0dc9740177c6d505aaff52"
        assert manifest["node"] == "v22.23.2"
        assert (manifest["sourceFiles"], manifest["compiledFiles"]) == (85, 232)
        assert manifest["dependencies"]["ioredis"]["version"] == "5.11.1"
        assert manifest["dependencies"]["mailer"]["version"] == "2.3.7"
        assert manifest["dependencies"]["nodemailer"]["version"] == "9.0.5"
        parent = manifest_path.parent
        assert (
            hashlib.sha256((parent / "observed.json").read_bytes()).hexdigest()
            == manifest["observedSha256"]
        )
        assert (
            hashlib.sha256((parent / "source-build-manifest.json").read_bytes()).hexdigest()
            == (manifest["sourceBuildSha256"])
        )
        for recipe, digest in manifest["recipes"].items():
            assert (
                hashlib.sha256((ROOT / "scripts/legacy_v8" / recipe).read_bytes()).hexdigest()
                == digest
            )
