"""Check hashes, associations, UTF-16 lengths and returned PNG metadata; no network."""
import hashlib
import json
import struct
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent
digest = lambda data: hashlib.sha256(data).hexdigest()

def load(path):
    return json.loads(path.read_text(encoding="utf-8"))

index = load(root / "manifest.json")
for entry in index["files"]:
    data = (root / entry["file"]).read_bytes()
    assert len(data) == entry["size"] and digest(data) == entry["sha256"], entry["file"]
inputs = {item["id"]: item for item in load(root / "inputs.json")["fixtures"]}
for fixture in inputs.values():
    data = (root / fixture["file"]).read_bytes()
    assert len(data) == fixture["size"] and digest(data) == fixture["sha256"], fixture["id"]
observations = root / "observations"
run = load(observations / "manifest.json")
assert run["sourceSha"] == index["sourceSha"]
counts = {"returnedContent": 0, "originalErrors": 0, "unresolvedHarnessTimeouts": 0}
png_count = 0
for entry in run["evidence"]:
    raw = (observations / entry["file"]).read_bytes()
    assert digest(raw) == entry["sha256"]
    item = json.loads(raw)
    assert item["inputSha256"] == inputs[item["fixtureId"]]["sha256"]
    if item["ok"]:
        counts["returnedContent"] += 1
        assert len(item["content"].encode("utf-16-le", errors="surrogatepass")) // 2 == item["utf16Length"]
    elif item.get("harnessTimeout"):
        counts["unresolvedHarnessTimeouts"] += 1
        assert item["error"]["name"] == "HarnessObservationTimeout"
    else:
        counts["originalErrors"] += 1
    for upload in item["uploads"]:
        image = (observations / upload["bytesFile"]).read_bytes()
        assert len(image) == upload["size"] and digest(image) == upload["sha256"]
        assert image[:8] == b"\x89PNG\r\n\x1a\n"
        width, height = struct.unpack(">II", image[16:24])
        assert width > 50 and height > 50
        assert upload["contentType"] == "image/png" and upload["fileName"].endswith(".png")
        png_count += 1
for key, value in counts.items():
    assert value == index[key], (key, value)
assert len(inputs) == index["fixtureCount"]
assert len(run["evidence"]) == index["observationCount"]
print(json.dumps({"verifiedFixtures": len(inputs), "verifiedObservations": len(run["evidence"]), "verifiedPngCallbacks": png_count, **counts}))
