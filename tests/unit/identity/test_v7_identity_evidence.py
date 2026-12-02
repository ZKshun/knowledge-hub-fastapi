import hashlib
import json
from pathlib import Path


def test_identity_raw_records_and_recipes_remain_bound_to_fixed_original():
    root = Path(__file__).resolve().parents[3]
    directory = root / "tests/fixtures/contracts/v7/identity"
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_commit"] == "84bc6b1054354b3b5bdff9a24e11f82fdbf07160"
    assert manifest["exit_code"] == 0 and manifest["failure"] is None
    assert len(manifest["build"]["source_files"]) == 68
    assert len(manifest["build"]["compiled_files"]) == 181
    for name, digest in manifest["recipes"].items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest, name
    for name, digest in manifest["outputs"].items():
        assert hashlib.sha256((directory / name).read_bytes()).hexdigest() == digest, name
    observed = json.loads((directory / "observed.json").read_text(encoding="utf-8"))
    incremental = [
        json.loads(line)
        for line in (directory / "observations.ndjson").read_text(encoding="utf-8").splitlines()
    ]
    assert observed == incremental
    assert len(observed) == 140
    assert len(json.loads((directory / "seeds.json").read_text(encoding="utf-8"))) == 6
