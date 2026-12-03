"""Synthetic v9 DTO/primitive/guard inputs; no expected outcomes are encoded."""

from scripts.legacy_v8.http_dto_cases import DtoSpec
from scripts.legacy_v8.http_dto_cases import inputs as legacy_inputs


def specifications() -> tuple[DtoSpec, ...]:
    permission_fields = (
        "parentId",
        "permissionName",
        "permissionCode",
        "permissionType",
        "menuUrl",
        "apiUrl",
        "method",
        "icon",
        "sort",
        "status",
    )
    team_fields = (
        "teamName",
        "teamCode",
        "description",
        "leaderId",
        "parentId",
        "sort",
        "status",
    )
    return (
        DtoSpec(
            "CreatePermissionDto",
            "user/dto/permission.dto",
            "POST",
            "/permissions",
            "admin",
            {"permissionName": "Synthetic", "permissionCode": "v9:dto", "permissionType": 2},
            permission_fields,
        ),
        DtoSpec(
            "UpdatePermissionDto",
            "user/dto/permission.dto",
            "PUT",
            "/permissions/900000000000000101",
            "admin",
            {},
            permission_fields,
        ),
        DtoSpec(
            "QueryPermissionDto",
            "user/dto/permission.dto",
            "GET",
            "/permissions/page",
            "admin",
            {},
            ("keyword", "page", "pageSize"),
            True,
        ),
        DtoSpec(
            "AssignPermissionIdsDto",
            "user/dto/permission.dto",
            "PUT",
            "/users/900000000000000101/permissions",
            "admin",
            {"permissionIds": []},
            ("permissionIds",),
        ),
        DtoSpec(
            "CreateTeamDto",
            "team/dto/team.dto",
            "POST",
            "/teams",
            "admin",
            {"teamName": "Synthetic"},
            team_fields,
        ),
        DtoSpec(
            "UpdateTeamDto",
            "team/dto/team.dto",
            "PUT",
            "/teams/900000000000000101",
            "admin",
            {},
            team_fields,
        ),
        DtoSpec(
            "QueryTeamDto",
            "team/dto/team.dto",
            "GET",
            "/teams/page",
            "admin",
            {},
            ("keyword", "status", "page", "pageSize"),
            True,
        ),
    )


def new_inputs() -> list[dict[str, object]]:
    result: list[dict[str, object]] = []
    roots: tuple[object, ...] = (None, 0, False, [], ["x"], "", {}, {"unknown": 1})
    values: tuple[object, ...] = (
        None,
        "",
        " ",
        "1",
        "01",
        "0x10",
        "1e2",
        "Infinity",
        "NaN",
        0,
        -1,
        1,
        1.5,
        False,
        True,
        [],
        ["1"],
        ["1", "2"],
        {},
        "😀",
        "中" * 501,
    )
    for spec in specifications():
        common = {
            "dto": spec.name,
            "module": spec.module,
            "type": "query" if spec.query else "body",
        }
        result.append(common | {"name": spec.name + "-undefined", "undefined": True})
        for i, value in enumerate(roots):
            result.append(common | {"name": f"{spec.name}-root-{i}", "value": value})
        for field in spec.fields:
            result.append(
                common
                | {
                    "name": f"{spec.name}-{field}-missing",
                    "value": {k: v for k, v in spec.base.items() if k != field},
                }
            )
            for i, value in enumerate(values):
                result.append(
                    common
                    | {"name": f"{spec.name}-{field}-{i}", "value": spec.base | {field: value}}
                )
        result.append(
            common
            | {
                "name": spec.name + "-mixed-errors",
                "value": dict.fromkeys(spec.fields, {}) | {"unknown": 1},
            }
        )
        for key in ("constructor", "__proto__", "prototype"):
            result.append(
                common | {"name": spec.name + "-" + key, "value": spec.base | {key: {"x": 1}}}
            )
    for i, value in enumerate(([], ["1", "1"], [None], [1], [["1"]], ["01", "1"], [""])):
        result.append(
            {
                "dto": "AssignPermissionIdsDto",
                "module": "user/dto/permission.dto",
                "type": "body",
                "name": f"permission-array-{i}",
                "value": {"permissionIds": value},
            }
        )
    return result


def primitive_inputs() -> list[dict[str, object]]:
    result: list[dict[str, object]] = [{"name": "undefined", "undefined": True}]
    for i, value in enumerate(
        (None, "", " ", "a", 0, False, [], ["a"], ["a", "b"], {}, {"toString": None}, "中")
    ):
        result.append({"name": f"primitive-{i}", "value": value})
    return result


def guard_inputs() -> list[dict[str, object]]:
    users: tuple[object, ...] = (
        None,
        {},
        {"roles": []},
        {"roles": ["ROLE_USER"], "permissions": []},
        {"roles": ["ROLE_USER"], "permissions": ["system:team"]},
        {"roles": ["ROLE_REVIEWER"], "permissions": ["system:permission"]},
        {"roles": ["ROLE_ADMIN"], "permissions": []},
        {"roles": ["ROLE_USER"], "permissions": ["system:*", "SYSTEM:TEAM"]},
        {"permissions": ["system:team"]},
        {"roles": None, "permissions": ["system:team"]},
    )
    metadata: tuple[dict[str, object], ...] = (
        {},
        {"classRoles": ["ROLE_ADMIN"], "classPermissions": ["system:team"]},
        {
            "classRoles": ["ROLE_ADMIN"],
            "handlerRoles": [],
            "classPermissions": ["system:team"],
            "handlerPermissions": [],
        },
        {
            "classRoles": ["ROLE_ADMIN"],
            "handlerRoles": ["ROLE_USER", "ROLE_REVIEWER"],
            "classPermissions": ["unowned"],
            "handlerPermissions": ["unowned", "system:team"],
        },
        {"classRoles": ["ROLE_REVIEWER"], "handlerPermissions": ["system:permission"]},
        {"handlerPermissions": ["unowned", "system:team"]},
        {"public": True, "classRoles": ["ROLE_ADMIN"]},
    )
    return [
        {"name": f"guard-{m}-{u}", "metadata": meta, "user": user}
        for m, meta in enumerate(metadata)
        for u, user in enumerate(users)
    ]


def inputs() -> dict[str, object]:
    return {
        "dtos": legacy_inputs() + new_inputs(),
        "primitives": primitive_inputs(),
        "rawMembers": [{"name": "undefined", "undefined": True}]
        + [
            {"name": f"raw-{i}", "value": value}
            for i, value in enumerate(
                (
                    None,
                    {},
                    0,
                    False,
                    "",
                    "1",
                    [],
                    ["1"],
                    ["1", "1"],
                    [1],
                    [None],
                    [["1"]],
                    {"userIds": ["1"]},
                    {"length": 0},
                )
            )
        ],
        "guards": guard_inputs(),
    }
