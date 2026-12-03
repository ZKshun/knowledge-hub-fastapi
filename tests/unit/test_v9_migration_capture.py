"""A failed original capture must retain its failure rather than publish success."""

import copy
import json
import sys

import pytest

from scripts.legacy_v9 import migration_capture as target


@pytest.mark.parametrize(
    ("collect_error", "postflight_error", "recipe_changed"),
    [
        (None, None, False),
        (RuntimeError("synthetic collect failure"), None, False),
        (
            RuntimeError("synthetic collect failure"),
            ValueError("synthetic postflight binding failure"),
            False,
        ),
        (None, None, True),
        (KeyboardInterrupt("synthetic operator interrupt"), None, False),
    ],
    ids=["success", "collect-failure", "collect-and-postflight", "recipe-change", "interrupt"],
)
def test_capture_records_every_failure(
    tmp_path, monkeypatch, collect_error, postflight_error, recipe_changed
):
    writes = []
    checks = 0
    digests = iter(["a" * 64, ("b" if recipe_changed else "a") * 64])

    def verify(*_args):
        nonlocal checks
        checks += 1
        if checks == 2 and postflight_error is not None:
            raise postflight_error
        return {"source_commit": target.SOURCE}

    def collect(*_args):
        if collect_error is not None:
            raise collect_error

    monkeypatch.setattr(target, "ROOT", tmp_path)
    monkeypatch.setattr(target, "verify_export", verify)
    monkeypatch.setattr(target, "digest", lambda _path: next(digests))
    monkeypatch.setattr(target, "collect", collect)
    monkeypatch.setattr(
        target, "write_json", lambda path, value: writes.append(copy.deepcopy(value))
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "migration_capture.py",
            "--source-export",
            str(tmp_path / "export"),
            "--build-manifest",
            str(tmp_path / "manifest.json"),
            "--output",
            str(tmp_path / "captured"),
        ],
    )
    raised = None
    try:
        target.main()
    except BaseException as error:
        raised = error

    failed = bool(collect_error or postflight_error or recipe_changed)
    assert len(writes) == 1
    assert writes[0]["exitCode"] == int(failed)
    assert (raised is not None) == failed
    if collect_error is not None:
        assert raised is collect_error
    for error in (collect_error, postflight_error):
        if error is not None:
            assert str(error) in json.dumps(writes[0])
    if recipe_changed:
        assert "recipe" in writes[0]["failure"]
        assert writes[0]["recipeBefore"] != writes[0]["recipeAfter"]
