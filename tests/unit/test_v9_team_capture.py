"""Guard checks for the team evidence launcher; never execute the original service."""

import hashlib
from pathlib import Path

import pytest

from scripts.legacy_v9 import team_capture


def test_source_entries_require_the_actual_git_blob_bytes(tmp_path: Path) -> None:
    source = tmp_path / "service.ts"
    source.write_bytes(b"fixed original\n")
    actual = hashlib.sha256(source.read_bytes()).hexdigest()
    entries = [{"path": "service.ts", "sha256": actual, "git_blob_sha256": "0" * 64}]

    with pytest.raises(ValueError, match="differs from fixed Git blob"):
        team_capture.verify_entries(tmp_path, entries, source=True)


def test_modified_compiled_file_cannot_be_used(tmp_path: Path) -> None:
    compiled = tmp_path / "service.js"
    compiled.write_bytes(b"changed compiled code\n")

    with pytest.raises(ValueError, match="Changed original source/build"):
        team_capture.verify_entries(
            tmp_path, [{"path": "service.js", "sha256": "0" * 64}], source=False
        )


def test_manifest_entry_cannot_escape_the_export(tmp_path: Path) -> None:
    exported = tmp_path / "export"
    exported.mkdir()
    (tmp_path / "outside.js").write_bytes(b"outside")

    with pytest.raises(ValueError, match="escaped"):
        team_capture.verify_entries(
            exported, [{"path": "../outside.js", "sha256": "0" * 64}], source=False
        )


def test_matching_source_bytes_are_accepted(tmp_path: Path) -> None:
    source = tmp_path / "service.ts"
    source.write_bytes(b"fixed original\n")
    actual = hashlib.sha256(source.read_bytes()).hexdigest()
    team_capture.verify_entries(
        tmp_path,
        [{"path": "service.ts", "sha256": actual, "git_blob_sha256": actual}],
        source=True,
    )


def test_other_build_manifest_is_refused_before_original_launch(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")

    with pytest.raises(ValueError, match="separately released fixed v9 build"):
        team_capture.verify(tmp_path, manifest)


def test_output_must_be_new_and_inside_the_team_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(team_capture, "ROOT", tmp_path)
    scope = tmp_path / "tests/fixtures/contracts/v9/team"
    existing = scope / "original-001"
    existing.mkdir(parents=True)
    evidence = existing / "raw.json"
    evidence.write_bytes(b"retain failed and successful originals")

    for invalid in (scope, existing, tmp_path / "elsewhere"):
        with pytest.raises(ValueError, match="new capture directory"):
            team_capture.check_output(invalid)
    assert evidence.read_bytes() == b"retain failed and successful originals"
    assert team_capture.check_output(scope / "original-002") == scope / "original-002"
    assert not (scope / "original-002").exists()


def test_capture_environment_does_not_inherit_node_hooks_or_external_services(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in ("NODE_OPTIONS", "NODE_PATH", "POSTGRES_HOST", "MAIL_HOST", "REDIS_HOST"):
        monkeypatch.setenv(key, "synthetic-must-not-inherit")
    values = team_capture.environment()

    for key in ("NODE_OPTIONS", "NODE_PATH", "POSTGRES_HOST", "MAIL_HOST", "REDIS_HOST"):
        assert key not in values
    assert values["TZ"] == "UTC"
    assert values["SNOWFLAKE_WORKER_ID"] == "19"
