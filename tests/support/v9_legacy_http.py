"""v7 replay orchestration with explicit v9 expectations; old helpers stay frozen."""

from scripts.legacy_v7.http_support import substitute, synthetic_tokens
from tests.contract.comparison import assert_equivalent
from tests.support.v7_http_replay import (
    assert_compensated_summary,
    assert_date_transitions,
    bind_state,
    compare_response,
    normalize,
    recovery_projection,
    send_request,
    setup_sql,
    snapshot,
)
from tests.support.v9_legacy_permissions import (
    assert_original_seed,
    http_response_expected,
    new_tables_snapshot,
)


async def replay(client, storage, original):
    bindings, aliases = {}, {}
    restored = None
    source_states = original["snapshots"]
    new_tables = await assert_original_seed(storage)
    for row in original["observations"]:
        case = row["case"]
        if "user_id" in bindings:
            tokens, _ = synthetic_tokens(bindings)
            bindings.update(tokens)
        await setup_sql(storage, case["before_sql"], bindings)
        assert await new_tables_snapshot(storage) == new_tables, case["name"]
        before = await snapshot(storage)
        expected_before = source_states[row["beforeState"]]
        bind_state(expected_before, before, aliases)
        assert_equivalent(
            normalize(recovery_projection(expected_before, restored), aliases),
            normalize(before, {}),
        )
        response, headers = await send_request(client, row, bindings)
        if case["method"] == "HEAD":
            get_response = await client.get(substitute(case["path"], bindings), headers=headers)
            expected_get = next(
                item
                for item in original["observations"]
                if item["case"]["method"] == "GET"
                and item["case"]["path"] == case["path"]
                and item["case"]["authorization"] == case["authorization"]
            )["response"]
            original_headers = {name.lower(): value for name, value in row["response"]["headers"]}
            assert int(original_headers["content-length"]) == len(
                bytes.fromhex(expected_get["bodyHex"])
            )
            assert int(response.headers["content-length"]) == len(get_response.content)
            compare_response(
                http_response_expected(expected_get, expected_before),
                get_response,
                aliases,
                bindings,
                case | {"bind": []},
            )
        after = await snapshot(storage)
        assert await new_tables_snapshot(storage) == new_tables, case["name"]
        expected_after = source_states[row["afterState"]]
        bind_state(expected_after, after, aliases)
        if case["name"] == "additional-patch-empty":
            assert response.status_code == row["response"]["status"] == 500
            restored = await assert_compensated_summary(
                storage, before, after, expected_before, expected_after, aliases
            )
        try:
            compare_response(
                http_response_expected(row["response"], expected_after),
                response,
                aliases,
                bindings,
                case,
            )
            assert_equivalent(
                normalize(recovery_projection(expected_after, restored), aliases),
                normalize(after, {}),
            )
            assert_date_transitions(expected_before, expected_after, before, after, aliases)
        except AssertionError as error:
            raise AssertionError(case["name"]) from error
