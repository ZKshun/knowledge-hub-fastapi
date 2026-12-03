"""Replay fixed v9 SDK observations without the source export or Node runtime."""

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import pytest
from starlette.requests import Request

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.documents.schemas import LegacyValidationError
from knowledge_hub.modules.identity import guards, permission_router, role_router, user_router
from knowledge_hub.modules.identity.errors import IdentityForbidden
from knowledge_hub.modules.identity.transport import primitive_query_string
from knowledge_hub.modules.identity.validation import transform_identity_dto
from knowledge_hub.modules.teams import router as team_router
from knowledge_hub.modules.teams.transport import raw_member_body

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "tests/fixtures/contracts/v9/http/sdk-001"
INPUT = json.loads((FIXTURES / "inputs.json").read_text(encoding="utf-8"))
OBSERVED = json.loads((FIXTURES / "observed.json").read_text(encoding="utf-8"))
DTO_RESULTS = {row["name"]: row for row in OBSERVED["dtos"]}
GUARD_RESULTS = {row["name"]: row for row in OBSERVED["guards"]}


def test_v9_original_archive_and_recipes_are_frozen() -> None:
    archive = FIXTURES.parent
    manifest = json.loads((archive / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["sourceCommit"] == "64dedb2f442aed9d54b15da9877f34f38a256081"
    assert len(manifest["files"]) == 197
    for name, expected in manifest["files"].items():
        data = (archive / name).read_bytes()
        assert len(data) == expected["bytes"], name
        assert hashlib.sha256(data).hexdigest() == expected["sha256"], name
    for mode, expected in manifest["collections"].items():
        directory = archive / mode
        assert (
            hashlib.sha256((directory / "manifest.json").read_bytes()).hexdigest()
            == expected["manifestSha256"]
        )
        run = json.loads((directory / "capture-run.json").read_text(encoding="utf-8"))
        assert run["status"] == "success" and run["bindingDrift"] is False
        provenance = json.loads(
            (directory / ("manifest.json" if mode == "sdk-001" else "provenance.json")).read_text(
                encoding="utf-8"
            )
        )
        for name, digest in provenance["recipes"].items():
            assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name


def encode(value: object) -> object:
    if value is UNDEFINED:
        return {"__undefined": True}
    if isinstance(value, float) and not math.isfinite(value):
        return {
            "__number": "NaN" if math.isnan(value) else "Infinity" if value > 0 else "-Infinity"
        }
    if isinstance(value, list):
        return [encode(item) for item in value]
    if isinstance(value, dict):
        return {key: encode(item) for key, item in value.items()}
    return value


def sdk_error(error: Exception) -> dict[str, object]:
    if isinstance(error, LegacyValidationError):
        return {
            "name": "BadRequestException",
            "message": "Bad Request Exception",
            "status": 400,
            "response": {"message": error.messages, "error": "Bad Request", "statusCode": 400},
        }
    if isinstance(error, IdentityForbidden):
        return {
            "name": "ForbiddenException",
            "message": str(error),
            "status": 403,
            "response": {"message": str(error), "error": "Forbidden", "statusCode": 403},
        }
    return {
        "name": "TypeError",
        "message": str(error),
        "status": encode(UNDEFINED),
        "response": encode(UNDEFINED),
    }


@pytest.mark.parametrize("case", INPUT["dtos"], ids=lambda row: row["name"])
def test_v9_original_dto(case: dict[str, Any]) -> None:
    value = UNDEFINED if case.get("undefined") else case["value"]
    try:
        result = transform_identity_dto(case["dto"], value)
    except LegacyValidationError as error:
        actual = {"name": case["name"], "ok": False, "error": sdk_error(error)}
    else:
        actual = {"name": case["name"], "ok": True, "value": encode(result)}
    assert actual == DTO_RESULTS[case["name"]]


@pytest.mark.parametrize(
    "observed", OBSERVED["primitives"], ids=lambda row: f"{row['probe']}-{row['name']}"
)
def test_v9_original_named_string(observed: dict[str, Any]) -> None:
    case = next(row for row in INPUT["primitives"] if row["name"] == observed["name"])
    value = UNDEFINED if case.get("undefined") else case["value"]
    actual: dict[str, object] = {"probe": observed["probe"], "name": case["name"]}
    try:
        actual.update(ok=True, value=encode(primitive_query_string(value)))
    except TypeError as error:
        actual.update(ok=False, error=sdk_error(error))
    assert actual == observed


@pytest.mark.parametrize("case", INPUT["guards"], ids=lambda row: row["name"])
def test_v9_original_guards(case: dict[str, Any]) -> None:
    metadata = case["metadata"]
    actual: dict[str, object] = {"name": case["name"]}
    if metadata.get("public"):

        @guards.public
        def endpoint() -> None:
            pass

        actual["jwtPublic"] = {"ok": True, "value": endpoint.identity_public}
    for field, function in (
        ("Roles", guards.require_any_role),
        ("Permissions", guards.require_any_permission),
    ):
        required = metadata.get("handler" + field, metadata.get("class" + field, []))
        try:
            function(case["user"], required)
        except (IdentityForbidden, TypeError) as error:
            actual[field.lower()] = {"ok": False, "error": sdk_error(error)}
        else:
            actual[field.lower()] = {"ok": True, "value": True}
    assert actual == GUARD_RESULTS[case["name"]]


@pytest.mark.parametrize(
    "observed", OBSERVED["rawMembers"], ids=lambda row: f"{row['probe']}-{row['name']}"
)
async def test_v9_original_raw_array_parameter(observed: dict[str, Any]) -> None:
    # Direct SDK values have already crossed parsing. Strict JSON parsing is tested by HTTP.
    case = next(row for row in INPUT["rawMembers"] if row["name"] == observed["name"])
    body = b"" if case.get("undefined") else json.dumps(case["value"]).encode()

    async def receive() -> Any:
        return {"type": "http.request", "body": body, "more_body": False}

    request = Request(
        {"type": "http", "method": "POST", "path": "/teams/1/members", "headers": []}, receive
    )
    assert {
        "name": case["name"],
        "probe": observed["probe"],
        "ok": True,
        "value": encode(await raw_member_body(request)),
    } == observed


def test_v9_source_permission_metadata_is_exact_even_where_roles_run_first() -> None:
    # HTTP ADMIN bypass and non-ADMIN role rejection cannot detect a misspelled permission.
    expected = {
        ("GET", "/permissions/list"): "system:permission",
        ("GET", "/permissions/tree"): "system:permission",
        ("GET", "/permissions/page"): "system:permission",
        ("GET", "/permissions/{permission_id}/children"): "system:permission",
        ("GET", "/permissions/{permission_id}"): "system:permission",
        ("POST", "/permissions"): "system:permission:create",
        ("PUT", "/permissions/{permission_id}"): "system:permission:edit",
        ("DELETE", "/permissions/{permission_id}"): "system:permission:delete",
        ("GET", "/roles/{role_id}/permissions"): "system:role",
        ("PUT", "/roles/{role_id}/permissions"): "system:role",
        ("GET", "/users/{user_id}/permissions"): "system:user",
        ("PUT", "/users/{user_id}/permissions"): "system:user",
        ("PUT", "/users/{user_id}/roles"): "system:user",
        ("POST", "/teams"): "system:team",
        ("PUT", "/teams/{team_id}"): "system:team",
        ("DELETE", "/teams/{team_id}"): "system:team",
        ("GET", "/teams/page"): "system:team",
        ("GET", "/teams/{team_id}"): "system:team",
        ("GET", "/teams/{team_id}/members"): "system:team",
        ("POST", "/teams/{team_id}/members"): "system:team",
        ("DELETE", "/teams/{team_id}/members"): "system:team",
    }
    actual = {}
    for router in (
        permission_router.router,
        role_router.router,
        user_router.router,
        team_router.router,
    ):
        for route in router.routes:
            required = getattr(route.endpoint, "identity_permissions", ())
            if required:
                assert getattr(route.endpoint, "identity_roles", ()) == ("ROLE_ADMIN",)
                for method in route.methods - {"HEAD"}:
                    actual[method, route.path] = required
    assert actual == {key: (value,) for key, value in expected.items()}
