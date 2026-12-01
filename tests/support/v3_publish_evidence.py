"""Original-v3 publish evidence: isolated targets and unmodified raw observations."""

import hashlib
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from tests.support.v2_evidence import object_dict, object_list, string

SOURCE_SHA = "96707be645ed649dbf306b2c8585016dbb4f7ebc"
DATABASE = "knowledge_hub_legacy_v3"
BASE_URL = "http://127.0.0.1:3104"
POSTGRES_DSN = f"postgresql://kh_test:local-contract-only@127.0.0.1:55432/{DATABASE}"
MONGO_URI = f"mongodb://127.0.0.1:57017/{DATABASE}"


def validate_targets(base_url: str, postgres_dsn: str, mongo_uri: str) -> None:
    if base_url != BASE_URL:
        raise ValueError("HTTP target must be the dedicated loopback port 3104")
    for address, scheme, port in (
        (postgres_dsn, "postgresql", 55432),
        (mongo_uri, "mongodb", 57017),
    ):
        target = urlsplit(address)
        if (
            target.scheme,
            target.hostname,
            target.port,
            target.path,
            target.query,
            target.fragment,
        ) != (scheme, "127.0.0.1", port, "/" + DATABASE, "", ""):
            raise ValueError("Database target must be the dedicated loopback v3 database")


def checked_artifact(root: Path, name: str, digest: str) -> bytes:
    path = PurePosixPath(name)
    target = (root / name).resolve()
    if (
        path.is_absolute()
        or not path.parts
        or ".." in path.parts
        or "\\" in name
        or ":" in name
        or not target.is_relative_to(root.resolve())
    ):
        raise ValueError("Invalid evidence artifact path")
    data = target.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Evidence SHA256 mismatch: {name}")
    return data


def verify_original_build(exported: Path, manifest: dict[str, object]) -> None:
    if manifest.get("source_commit") != SOURCE_SHA or (exported / ".env").exists():
        raise ValueError("Wrong original source or unexpected .env")
    compiled = [object_dict(item) for item in object_list(manifest.get("compiled_files"))]
    expected = {string(item.get("path")) for item in compiled}
    actual = {
        path.relative_to(exported).as_posix()
        for path in (exported / "dist").rglob("*")
        if path.is_file()
    }
    if not expected or len(expected) != len(compiled) or actual != expected:
        raise ValueError("Original compiled tree has missing or extra files")
    for item in [
        *[object_dict(value) for value in object_list(manifest.get("source_files"))],
        *compiled,
    ]:
        checked_artifact(exported, string(item.get("path")), string(item.get("sha256")))
