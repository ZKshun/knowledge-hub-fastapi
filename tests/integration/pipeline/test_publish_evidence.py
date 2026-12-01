"""The recorder must refuse unrelated databases and corrupted raw evidence."""

import hashlib
import json
from pathlib import Path

import pytest

from tests.support.v3_publish_evidence import (
    BASE_URL,
    MONGO_URI,
    POSTGRES_DSN,
    SOURCE_SHA,
    checked_artifact,
    validate_targets,
    verify_original_build,
)


def test_capture_accepts_only_dedicated_loopback_targets() -> None:
    validate_targets(BASE_URL, POSTGRES_DSN, MONGO_URI)


@pytest.mark.parametrize(
    ("http", "postgres", "mongo"),
    [
        ("http://127.0.0.1:3102", POSTGRES_DSN, MONGO_URI),
        (BASE_URL, POSTGRES_DSN.replace("legacy_v3", "legacy_v2"), MONGO_URI),
        (BASE_URL, POSTGRES_DSN, MONGO_URI.replace("127.0.0.1", "example.com")),
        (BASE_URL, POSTGRES_DSN + "?options=-csearch_path=production", MONGO_URI),
    ],
)
def test_capture_rejects_writes_outside_its_synthetic_database(
    http: str, postgres: str, mongo: str
) -> None:
    with pytest.raises(ValueError, match="dedicated"):
        validate_targets(http, postgres, mongo)


def test_raw_response_digest_is_verified_before_consumption(tmp_path: Path) -> None:
    original = b'{"content":false,"status":1}'
    path = tmp_path / "response.bin"
    path.write_bytes(original)
    digest = hashlib.sha256(original).hexdigest()
    assert checked_artifact(tmp_path, "response.bin", digest) == original
    path.write_bytes(b'{"content":"","status":1}')
    with pytest.raises(ValueError, match="SHA256"):
        checked_artifact(tmp_path, "response.bin", digest)


def test_artifact_cannot_escape_evidence_root(tmp_path: Path) -> None:
    archive = tmp_path / "capture"
    archive.mkdir()
    (tmp_path / "other.bin").write_bytes(b"other")
    with pytest.raises(ValueError, match="path"):
        checked_artifact(archive, "../other.bin", hashlib.sha256(b"other").hexdigest())


@pytest.mark.parametrize("mutation", ["changed", "extra", "missing"])
def test_original_build_rejects_changed_missing_or_extra_code(
    tmp_path: Path, mutation: str
) -> None:
    (tmp_path / "dist").mkdir()
    module = tmp_path / "dist/main.js"
    module.write_bytes(b"original module")
    manifest: dict[str, object] = {
        "source_commit": "96707be645ed649dbf306b2c8585016dbb4f7ebc",
        "source_files": [],
        "compiled_files": [
            {"path": "dist/main.js", "sha256": hashlib.sha256(module.read_bytes()).hexdigest()}
        ],
    }
    verify_original_build(tmp_path, manifest)
    if mutation == "changed":
        module.write_bytes(b"different module")
    elif mutation == "extra":
        (tmp_path / "dist/extra.js").write_bytes(b"injected module")
    else:
        module.unlink()
    with pytest.raises(ValueError):
        verify_original_build(tmp_path, manifest)


@pytest.mark.parametrize("archive", ["original", "original-utc"])
def test_frozen_publish_archives_bind_every_raw_file_and_capture_recipe(archive: str) -> None:
    root = Path(__file__).parents[2] / "fixtures/contracts/v3/publish"
    folder = root / archive
    manifest = json.loads((folder / "manifest.json").read_bytes())
    assert manifest["source_sha"] == SOURCE_SHA
    assert set(manifest["files"]) == {path.name for path in folder.iterdir()} - {"manifest.json"}
    for name, digest in manifest["files"].items():
        checked_artifact(folder, name, digest)
    assert (
        hashlib.sha256((root / "cases.json").read_bytes()).hexdigest() == manifest["recipe_sha256"]
    )
    project = Path(__file__).parents[3]
    recorder = (
        root / "recipes/publish_capture.initial.py.bin"
        if archive == "original"
        else project / "scripts/legacy_v3/publish_capture.py"
    )
    assert hashlib.sha256(recorder.read_bytes()).hexdigest() == manifest["recorder_sha256"]
    assert (
        hashlib.sha256((project / "scripts/legacy_v3/publish_reader.cjs").read_bytes()).hexdigest()
        == manifest["reader_sha256"]
    )
    source = json.loads((folder / "source.json").read_bytes())
    build = json.loads((folder / "source-build.json").read_bytes())
    assert source["source_sha"] == build["source_commit"] == SOURCE_SHA
    assert source["node_version"] == "v" + build["node"]
    build_sources = {item["path"]: item["sha256"] for item in build["source_files"]}
    assert build_sources.keys() - source["source_files"].keys() == {
        "src/.DS_Store",
        "src/document/.DS_Store",
    }
    for name, binding in source["source_files"].items():
        assert binding["exported_sha256"] == build_sources[name]
    assert source["compiled_files"] == {
        item["path"]: item["sha256"]
        for item in build["compiled_files"]
        if item["path"].endswith(".js")
    }
    assert len(manifest["cases"]) == 32
    if archive == "original-utc":
        assert manifest["reader_environment"] == {"TZ": "UTC"}


@pytest.mark.parametrize("archive", ["interleavings", "reader-json-ids"])
def test_supplemental_observations_bind_all_files_and_executable_recipes(archive: str) -> None:
    project = Path(__file__).parents[3]
    folder = project / "tests/fixtures/contracts/v3/publish" / archive
    manifest = json.loads((folder / "manifest.json").read_bytes())
    assert manifest["source_sha"] == SOURCE_SHA
    assert manifest["environment"] == {"TZ": "UTC"}
    assert set(manifest["files"]) == {path.name for path in folder.iterdir()} - {"manifest.json"}
    for name, digest in manifest["files"].items():
        checked_artifact(folder, name, digest)
    for name, digest in manifest["recipes"].items():
        checked_artifact(project, name, digest)
