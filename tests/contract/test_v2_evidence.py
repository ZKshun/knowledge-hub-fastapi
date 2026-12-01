"""The oracle is the fixed Nest run, including its linked storage observations."""

import base64
import hashlib
import json
import shutil
import struct
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1] / "fixtures/contracts/v2/http"
PARSER = ROOT.parent / "parser"


def test_all_observed_request_bytes_and_storage_links() -> None:
    from tests.support.v2_evidence import build_request_body, content_facts, load_http_cases

    cases = load_http_cases()
    assert len(cases) == 52
    assert Counter(case["response"]["status"] for case in cases) == {
        201: 20,
        400: 28,
        500: 2,
        413: 2,
    }
    for case in cases:
        body = build_request_body(case)
        assert len(body) == case["request"]["body_length"]
        assert hashlib.sha256(body).hexdigest() == case["request"]["body_sha256"]
        success = case["response"]["status"] == 201
        delta = 1 if success else 0
        assert case["count_delta"] == {"postgres": delta, "mongo": delta}
        for store in ("postgres", "mongo"):
            assert case["after_counts"][store] - case["before_counts"][store] == delta
        if not success:
            continue
        response = case["response"]["json"]
        detail = case["detail_response"]
        pg, mongo = case["postgres_row"], case["mongo_row"]
        assert detail["status"] == 200
        assert response["documentId"] == detail["json"]["id"] == mongo["documentId"]
        assert int(response["documentId"]) == pg["id"]
        assert detail["json"]["contentId"] == pg["content_id"] == mongo["_id"]
        assert len(mongo["_id"]) == 24 and int(mongo["_id"], 16) > 0
        for column, value in pg.items():
            if column in {"id", "content_id", "created_at", "updated_at"}:
                continue
            words = column.split("_")
            key = words[0] + "".join(word.title() for word in words[1:])
            if column in {"category_id", "team_id", "author_id", "create_by", "update_by"}:
                value = str(value) if value is not None else None
            assert detail["json"][key] == value
        for column, key in (("created_at", "createdAt"), ("updated_at", "updatedAt")):
            assert detail["json"][key] == pg[column][:23].ljust(23, "0") + "Z"
        recipe = case["request"]["builder"]["files"][0]["content"]
        text = base64.b64decode(recipe["value"]).decode("utf-8", errors="replace")
        facts = content_facts(text)
        assert facts == detail["content_facts"] == case["mongo_content_facts"]
        assert facts["utf16_length"] == response["contentLength"] == mongo["contentLength"]
        assert facts["preview_utf16_200"] == response["contentPreview"]


@pytest.mark.parametrize(
    "change", ["bytes", "duplicate", "recipe", "source", "nested-source", "lock"]
)
def test_loader_rejects_damaged_evidence(tmp_path: Path, change: str) -> None:
    from tests.support.v2_evidence import load_http_cases

    copied = tmp_path / "http"
    shutil.copytree(ROOT, copied)
    manifest_path = copied / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    first = manifest["cases"][0]
    case_path = copied / first["file"]
    if change == "bytes":
        case_path.write_bytes(case_path.read_bytes() + b" ")
    elif change == "duplicate":
        duplicate = dict(first)
        duplicate["name"] = first["name"].upper()
        duplicate["file"] = "distinct-file.json"
        shutil.copyfile(case_path, copied / duplicate["file"])
        manifest["cases"].append(duplicate)
    elif change == "recipe":
        case = json.loads(case_path.read_text())
        case["request"]["builder"]["files"][0]["content"]["kind"] = "unknown"
        case_path.write_text(json.dumps(case), encoding="utf-8")
        first["file_sha256"] = hashlib.sha256(case_path.read_bytes()).hexdigest()
    elif change == "source":
        manifest["source_sha"] = "0" * 40
    elif change == "nested-source":
        manifest["source_manifest"]["source_sha"] = "0" * 40
    else:
        manifest["pnpm_lock_sha256"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        load_http_cases(copied)


def test_content_facts_preserve_non_bmp_and_split_surrogate() -> None:
    from tests.support.v2_evidence import content_facts

    facts = content_facts("x" * 199 + "😀后")
    assert facts["utf16_length"] == 202
    assert facts["utf8_length"] == 206
    assert facts["preview_utf16_200"] == "x" * 199 + "\ud83d"
    surrogate = content_facts("\ud83d")
    assert surrogate == {
        "utf8_length": 3,
        "utf8_sha256": hashlib.sha256(b"\xed\xa0\xbd").hexdigest(),
        "utf16_length": 1,
        "preview_utf16_200": "\ud83d",
    }


@pytest.mark.parametrize("target", ["http", "postgres", "mongo"])
def test_recapture_rejects_non_dedicated_targets(target: str) -> None:
    from scripts.legacy_v2.capture_http import validate_targets

    targets = {
        "http": "http://127.0.0.1:3102",
        "postgres": "postgresql://kh_test:local-contract-only@127.0.0.1:55432/knowledge_hub_legacy_v2",
        "mongo": "mongodb://127.0.0.1:57017/knowledge_hub_legacy_v2",
    }
    validate_targets(*targets.values())
    targets[target] = targets[target].replace("127.0.0.1", "production.example")
    with pytest.raises(ValueError):
        validate_targets(*targets.values())


@pytest.mark.parametrize(
    "module",
    [
        "document/document.controller.js",
        "document/document.service.js",
        "document/dto/upload-parse.dto.js",
        "storage/rustfs.service.js",
    ],
)
def test_source_guard_rejects_changed_executed_modules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, module: str
) -> None:
    from scripts.legacy_v2 import capture_http

    exported = _synthetic_source_guard_fixture(tmp_path, monkeypatch)
    capture_http.verify_source(exported)
    (exported / "dist" / module).write_bytes(b"exports.changed = true;\n")
    with pytest.raises(ValueError, match="compiled"):
        capture_http.verify_source(exported)


@pytest.mark.parametrize("mutation", ["missing", "extra"])
def test_source_guard_rejects_incomplete_or_extra_compiled_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    from scripts.legacy_v2 import capture_http

    exported = _synthetic_source_guard_fixture(tmp_path, monkeypatch)
    capture_http.verify_source(exported)
    if mutation == "missing":
        (exported / "dist/document/document.controller.js").unlink()
    else:
        (exported / "dist/stale-module.js").write_bytes(b"exports.stale = true;\n")
    with pytest.raises(ValueError, match="compiled"):
        capture_http.verify_source(exported)


def _synthetic_source_guard_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Exercise the real guard without requiring local original exports or Node."""
    from scripts.legacy_v2 import capture_http

    source_sha = "4e4610079bf9fe43d7ee3bf9e2765996556a91e1"
    fixture_root = tmp_path / "fixtures"
    http = fixture_root / "http"
    http.mkdir(parents=True)
    parser = fixture_root / "parser/observations"
    parser.mkdir(parents=True)
    (parser / "manifest.json").write_text('{"originalFiles": []}')
    exported = tmp_path / "source"
    files = []
    for module in (
        "main.js",
        "document/document.controller.js",
        "document/document.service.js",
        "document/dto/upload-parse.dto.js",
        "storage/rustfs.service.js",
    ):
        relative = "dist/" + module
        path = exported / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        data = ("// synthetic guard fixture: " + module + "\n").encode()
        path.write_bytes(data)
        files.append({"file": relative, "sha256": hashlib.sha256(data).hexdigest()})
    (fixture_root / "compiled-tree.json").write_text(
        json.dumps(
            {
                "source_sha": source_sha,
                "node_version": "v22.23.2",
                "files": files,
            }
        )
    )
    (http / "manifest.json").write_text(
        json.dumps(
            {
                "source_manifest": {"source_sha": source_sha, "source_files": []},
                "compiled_entry_sha256": files[0]["sha256"],
                "node_version": "v22.23.2",
            }
        )
    )
    monkeypatch.setattr(capture_http, "HTTP_ROOT", http)
    monkeypatch.setattr(capture_http.subprocess, "check_output", lambda *args, **kwargs: "v22.23.2")
    return exported


def test_compiled_tree_supplement_binds_existing_capture_hashes() -> None:
    supplement = json.loads((ROOT.parent / "compiled-tree.json").read_bytes())
    http = json.loads((ROOT / "manifest.json").read_bytes())
    parsers = json.loads((PARSER / "observations/manifest.json").read_bytes())
    assert supplement["source_sha"] == http["source_sha"] == parsers["sourceSha"]
    assert supplement["node_version"] == http["node_version"]
    files = {item["file"]: item["sha256"] for item in supplement["files"]}
    assert len(files) == len(supplement["files"]) == 24
    assert len({name.casefold() for name in files}) == 24
    assert files["dist/main.js"] == http["compiled_entry_sha256"]
    for item in parsers["originalFiles"]:
        if item["file"].startswith("dist/"):
            assert files[item["file"]] == item["sha256"]


def test_saved_parser_package_integrity_and_timeout_classification() -> None:
    manifest = json.loads((PARSER / "manifest.json").read_text())
    assert manifest["sourceSha"] == "4e4610079bf9fe43d7ee3bf9e2765996556a91e1"
    for entry in manifest["files"]:
        data = (PARSER / entry["file"]).read_bytes()
        assert len(data) == entry["size"]
        assert hashlib.sha256(data).hexdigest() == entry["sha256"]
    inputs = json.loads((PARSER / "inputs.json").read_text())["fixtures"]
    fixture_hashes = {item["id"]: item["sha256"] for item in inputs}
    observations = PARSER / "observations"
    run = json.loads((observations / "manifest.json").read_text())
    assert run["sourceSha"] == manifest["sourceSha"]
    counts: Counter[str] = Counter()
    for entry in run["evidence"]:
        raw = (observations / entry["file"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == entry["sha256"]
        item = json.loads(raw)
        assert item["inputSha256"] == fixture_hashes[item["fixtureId"]]
        kind = "content" if item["ok"] else "timeout" if item.get("harnessTimeout") else "error"
        counts[kind] += 1
        if kind == "content":
            assert (
                len(item["content"].encode("utf-16-le", "surrogatepass")) // 2
                == item["utf16Length"]
            )
        elif kind == "timeout":
            assert item["error"]["name"] == "HarnessObservationTimeout"
            assert item["timeoutMs"] == 5000
        for upload in item["uploads"]:
            data = (observations / upload["bytesFile"]).read_bytes()
            assert hashlib.sha256(data).hexdigest() == upload["sha256"]
            assert len(data) == upload["size"]
            assert data[:8] == b"\x89PNG\r\n\x1a\n"
            width, height = struct.unpack(">II", data[16:24])
            assert width > 50 and height > 50
            assert upload["contentType"] == "image/png"
            counts["png"] += 1
    assert len(inputs) == 37
    assert len(run["evidence"]) == 92
    assert counts == {"content": 75, "error": 13, "timeout": 4, "png": 12}
