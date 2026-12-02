"""Differential contract against fixed original SDK observations, never Python goldens."""

import hashlib
import importlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path

import pytest

from knowledge_hub.core.json_values import UNDEFINED

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/contracts/v7/security"
ORIGINAL = json.loads((FIXTURES / "original.json").read_text(encoding="utf-8"))
MANIFEST = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
PAYLOAD = {"sub": "1000000000000000001", "username": "测试😀\ud800", "type": "access"}


class FixedClock:
    def now(self) -> datetime:
        return datetime.fromtimestamp(ORIGINAL["fixedMilliseconds"] / 1000, UTC)


def untag(value):
    if value == {"$js": "undefined"}:
        return UNDEFINED
    if isinstance(value, dict):
        return {key: untag(item) for key, item in value.items()}
    if isinstance(value, list):
        return [untag(item) for item in value]
    return value


def tag(value):
    if value is UNDEFINED:
        return {"$js": "undefined"}
    if isinstance(value, float) and not math.isfinite(value):
        return {"$js": "NaN" if math.isnan(value) else "Infinity" if value > 0 else "-Infinity"}
    if isinstance(value, datetime):
        return {"$date": value.isoformat(timespec="milliseconds").replace("+00:00", "Z")}
    if isinstance(value, dict):
        return {key: tag(item) for key, item in value.items()}
    if isinstance(value, list):
        return [tag(item) for item in value]
    return value


def error_view(error):
    return {
        "name": getattr(error, "name", type(error).__name__),
        "message": str(error),
        **tag(getattr(error, "details", {})),
    }


def observed(run):
    try:
        return {"value": tag(run())}
    except Exception as error:
        return {"error": error_view(error)}


def outcome(case):
    return {key: case[key] for key in ("value", "error") if key in case}


def tokens(secret):
    return importlib.import_module("knowledge_hub.core.tokens").JsonWebTokenCodec(
        secret=secret, clock=FixedClock()
    )


def test_original_security_vectors_are_bound_to_source_recipe_and_sdk() -> None:
    assert MANIFEST["sourceCommit"] == "84bc6b1054354b3b5bdff9a24e11f82fdbf07160"
    assert MANIFEST["node"] == "v22.23.2"
    assert (
        MANIFEST["recipeSha256"]
        == hashlib.sha256(
            (ROOT / "scripts/legacy_v7/security_capture.cjs").read_bytes()
        ).hexdigest()
    )
    for name, digest in (
        ("original.json", "evidenceSha256"),
        ("source-build-manifest.json", "buildManifestSha256"),
    ):
        assert hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest() == MANIFEST[digest]
    versions = {item["name"]: item["version"] for item in MANIFEST["sdk"]}
    assert versions["bcryptjs"] == "3.0.3"
    assert versions["jsonwebtoken"] == "9.0.3"
    assert versions["ms"] == "2.1.3"
    assert MANIFEST["counts"] == {"password": 45, "expiry": 41, "signing": 12, "verification": 90}
    assert all(
        outcome(case["service"]) == outcome(case["passport"]) for case in ORIGINAL["verification"]
    )


@pytest.mark.parametrize("case", ORIGINAL["password"], ids=lambda case: case["name"])
async def test_password_codec_matches_original(case, monkeypatch):
    codec = importlib.import_module("knowledge_hub.core.passwords").BcryptPasswordCodec()
    values = untag(case["input"])
    if case["name"].startswith("fixed-"):
        bcrypt = importlib.import_module("bcrypt")
        monkeypatch.setattr(bcrypt, "gensalt", lambda rounds: values["salt"].encode("ascii"))
        encoded = await codec.hash(values["password"], 10)
        assert encoded == case["value"]["encoded"]
        assert await codec.compare(values["password"], encoded) is case["value"]["match"]
        assert await codec.compare(values["password"] + "!", encoded) is case["value"]["wrong"]
    elif case["name"] == "random-cost10":
        encoded = await codec.hash(values["password"], 10)
        assert encoded.startswith("$2b$10$") and len(encoded) == 60
        assert await codec.compare(values["password"], encoded)
        assert await codec.compare(values["password"], case["value"]["encoded"])
    else:
        try:
            actual = {"value": await codec.compare(values["password"], values["encoded"])}
        except Exception as error:
            actual = {"error": error_view(error)}
        assert actual == outcome(case)


@pytest.mark.parametrize("case", ORIGINAL["expiry"], ids=lambda case: case["name"])
def test_response_expiry_and_signed_expiry_remain_separate(case):
    value = untag(case["input"]["value"])
    configured = "2h" if value is UNDEFINED else value
    security = importlib.import_module("knowledge_hub.core.security")
    assert observed(lambda: security.access_expires_seconds(configured)) == outcome(case["seconds"])
    assert observed(
        lambda: tokens(ORIGINAL["secret"]).sign(PAYLOAD, expires_in=configured)
    ) == outcome(case["token"])


@pytest.mark.parametrize("case", ORIGINAL["verification"], ids=lambda case: case["name"])
def test_token_verification_matches_both_original_callers(case):
    values = untag(case["input"])
    codec = tokens(values["secret"])
    assert observed(lambda: codec.verify(values["token"])) == outcome(case["service"])


@pytest.mark.parametrize("case", ORIGINAL["signing"], ids=lambda case: case["name"])
def test_secret_material_and_startup_follow_original(case):
    values = untag(case["input"])
    if case["name"].startswith("strategy-"):
        security = importlib.import_module("knowledge_hub.core.security")
        key = "dev-secret-change-me" if values["secret"] is UNDEFINED else values["secret"]
        actual = observed(lambda: security.validate_strategy_secret(key))
        assert actual == (outcome(case) if "error" in case else {"value": None})
    elif case["name"] == "rsa-private-sign-default":
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        key = (
            rsa.generate_private_key(public_exponent=65537, key_size=2048)
            .private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
            .decode("ascii")
        )
        assert observed(
            lambda: tokens(key).sign({"sub": PAYLOAD["sub"], "type": "access"}, expires_in="2h")
        ) == outcome(case)
    else:
        payload = values.get("payload", {"sub": PAYLOAD["sub"], "type": "access"})
        assert observed(lambda: tokens(values["secret"]).sign(payload, expires_in="2h")) == outcome(
            case
        )
