import copy
import json

import pytest

from tests.e2e.test_v6_pipeline_e2e import FIXTURES, check_retained_state


@pytest.fixture
def retained():
    source = json.loads((FIXTURES / "default.json").read_text("utf-8"))
    step = next(item for item in source["steps"] if item["name"] == "published-edit-stale-index")
    state = {**copy.deepcopy(step["indexes"]), "version": 1}
    return step, step["documentId"], state, copy.deepcopy(step["graph"])


@pytest.mark.parametrize("mode", ["none", "empty"])
def test_query_score_can_change_without_changing_stored_index(retained, mode):
    step, identity, state, graph = retained
    before = copy.deepcopy(state)
    before["chunks"][0]["_score"] = 0.2876821
    state["chunks"][0]["_score"] = 4.2096553
    step = {**step, "mode": mode, "messages": [] if mode == "none" else [{}]}
    check_retained_state(step, identity, state, graph, {identity: before}, {identity: graph})
    assert before["chunks"][0]["_score"] == 0.2876821
    assert state["chunks"][0]["_score"] == 4.2096553


@pytest.mark.parametrize(
    "path",
    [
        ("chunks", 0, "_id"),
        ("chunks", 0, "_index"),
        ("chunks", 0, "_source", "content"),
        ("chunks", 0, "_source", "indexed_at"),
        ("chunks", 0, "_source", "publish_time"),
        ("chunks", 0, "_source", "embedding"),
        ("document", "indexedAt"),
        ("version",),
    ],
)
def test_retention_still_rejects_changed_stored_fields(retained, path):
    step, identity, state, graph = retained
    before = copy.deepcopy(state)
    container = state
    for key in path[:-1]:
        container = container[key]
    assert path[-1] in container
    container[path[-1]] = "changed-stored-value"
    with pytest.raises(AssertionError):
        check_retained_state(step, identity, state, graph, {identity: before}, {identity: graph})


def test_retention_still_rejects_changed_graph_time(retained):
    step, identity, state, graph = retained
    before = copy.deepcopy(graph)
    assert "createdAt" in graph["documents"][0]["document"]
    graph["documents"][0]["document"]["createdAt"] = "changed-stored-time"
    with pytest.raises(AssertionError):
        check_retained_state(step, identity, state, graph, {identity: state}, {identity: before})


def test_score_named_stored_field_is_not_removed(retained):
    step, identity, state, graph = retained
    state["chunks"][0]["_source"]["_score"] = 1
    before = copy.deepcopy(state)
    state["chunks"][0]["_source"]["_score"] = 2
    with pytest.raises(AssertionError):
        check_retained_state(step, identity, state, graph, {identity: before}, {identity: graph})
