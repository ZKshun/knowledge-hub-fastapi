"""Source-derived raw guard edges; not additional original SDK observations."""

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.identity.errors import IdentityForbidden
from knowledge_hub.modules.identity.guards import require_any_permission


@pytest.mark.parametrize("user", [None, UNDEFINED, False, 0, 0.0, "", float("nan")])
def test_required_permission_rejects_every_javascript_falsy_user(user):
    with pytest.raises(IdentityForbidden, match="权限不足"):
        require_any_permission(user, ["system:team"])


def test_string_permissions_are_iterated_characters_not_substring_matches():
    actor = {"roles": ["ROLE_USER"], "permissions": "system:team"}
    with pytest.raises(IdentityForbidden, match="权限不足"):
        require_any_permission(actor, ["system:team"])
    require_any_permission(actor, ["s"])
    require_any_permission({**actor, "permissions": ["system:team"]}, ["system:team"])


@pytest.mark.parametrize("user", [{}, []])
def test_empty_javascript_containers_reach_original_roles_type_error(user):
    with pytest.raises(TypeError, match="includes"):
        require_any_permission(user, ["system:team"])


def test_no_required_permissions_still_short_circuits_missing_user():
    require_any_permission(False, [])


def test_admin_still_short_circuits_noniterable_permissions():
    require_any_permission({"roles": ["ROLE_ADMIN"], "permissions": 42}, ["system:team"])
