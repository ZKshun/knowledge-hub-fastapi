"""Verify source-platform evidence without Node or third-party dependencies."""

import hashlib
import json
from pathlib import Path

directory = Path(__file__).resolve().parent
manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
for entry in manifest["files"]:
    data = (directory / entry["file"]).read_bytes()
    assert len(data) == entry["size"], entry["file"]
    assert hashlib.sha256(data).hexdigest() == entry["sha256"], entry["file"]
for name in ("original-windows.json", "original-linux.json"):
    report = json.loads((directory / name).read_text(encoding="utf-8"))
    data = (directory / "controls.pdf").read_bytes()
    assert hashlib.sha256(data).hexdigest() == report["inputSha256"], name
    for upload in report["uploads"]:
        data = (directory / upload["bytesFile"]).read_bytes()
        assert len(data) == upload["size"], upload["bytesFile"]
        assert hashlib.sha256(data).hexdigest() == upload["sha256"], upload["bytesFile"]
for report in json.loads((directory / "original-linux-existing.json").read_text(encoding="utf-8")):
    for upload in report["uploads"]:
        data = (directory / upload["bytesFile"]).read_bytes()
        assert len(data) == upload["size"], upload["bytesFile"]
        assert hashlib.sha256(data).hexdigest() == upload["sha256"], upload["bytesFile"]
print(f"Verified {len(manifest['files'])} files and both original platform captures")
