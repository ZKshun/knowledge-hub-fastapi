import hashlib
import json
from pathlib import Path


def test_frozen_original_review_outputs_and_collectors_are_byte_bound() -> None:
    root = Path(__file__).resolve().parents[3]
    fixtures = root / "tests/fixtures/contracts/v6/reviews"
    manifest = json.loads((fixtures / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_commit"] == "95917a30f695cb8df97e1f7f0060aeba033b50ab"
    for name, expected in manifest["outputs"].items():
        assert hashlib.sha256((fixtures / name).read_bytes()).hexdigest() == expected
    for name, expected in manifest["recipes"].items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == expected
    ddl = next(
        item
        for item in manifest["build"]["source_files"]
        if item["path"] == "init-scripts/postgresql/init.sql"
    )
    assert hashlib.sha256((fixtures / "original.sql").read_bytes()).hexdigest() == ddl["sha256"]
    assert (
        hashlib.sha256((fixtures / "original.sql").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        == ddl["git_blob_sha256"]
    )
    supplemental = json.loads(
        (fixtures / "save-boundaries-manifest.json").read_text(encoding="utf-8")
    )
    assert supplemental["sourceCommit"] == manifest["source_commit"]
    assert supplemental["node"] == manifest["node"] == "v22.23.2"
    assert supplemental["buildManifestSha256"] == manifest["build_manifest_sha256"]
    for entry, base in [(supplemental["recipe"], root), (supplemental["output"], fixtures)]:
        assert hashlib.sha256((base / entry["path"]).read_bytes()).hexdigest() == entry["sha256"]
