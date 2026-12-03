"""Bindings and completeness of the immutable original permission oracle."""

import hashlib
import json
from pathlib import Path

from tests.support.v9_permission_replay import FIXTURES, OBSERVED

ROOT = Path(__file__).resolve().parents[3]


def test_original_source_sdk_recipe_and_artifact_bindings():
    manifest_bytes = (FIXTURES / "manifest.json").read_bytes()
    assert (
        hashlib.sha256(manifest_bytes).hexdigest()
        == "7349c44b58fea60b477ca179a5d626c7aa3359b18b3e05087b3d8e0df028da84"
    )
    manifest = json.loads(manifest_bytes)
    assert manifest["source_commit"] == "64dedb2f442aed9d54b15da9877f34f38a256081"
    assert manifest["capture_succeeded"] is True
    assert manifest["exit_code"] == 0 and manifest["completion_errors"] == []
    assert manifest["source_build_unchanged_at_end"] is True
    assert len(manifest["build"]["source_files"]) == 100
    assert len(manifest["build"]["compiled_files"]) == 277
    assert manifest["recipes"] == manifest["recipe_hashes_at_end"]
    for path, expected in manifest["recipes"].items():
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == expected
    for name, expected in manifest["outputs"].items():
        assert hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest() == expected
    assert (FIXTURES / "sdk-before.json").read_bytes() == (FIXTURES / "sdk-after.json").read_bytes()


def test_all_original_inputs_and_failures_remain_recorded_in_order():
    inputs = json.loads((FIXTURES / "recipes.json").read_text(encoding="utf-8"))
    ndjson = [
        json.loads(line)
        for line in (FIXTURES / "observations.ndjson").read_text(encoding="utf-8").splitlines()
    ]
    assert len(OBSERVED) == len(inputs) == len(ndjson) == 402
    assert [item["input"] for item in OBSERVED] == inputs
    assert ndjson == OBSERVED
    assert sum(item["outcome"]["ok"] for item in OBSERVED) == 185
    assert sum(not item["outcome"]["ok"] for item in OBSERVED) == 217
    assert len({item["input"]["op"] for item in OBSERVED}) == 23
