"""Assert the v5 KG addition before replaying immutable v3/v4 sub-contract bytes."""

import json
from uuid import UUID

from knowledge_hub.core.json_values import encode_json


def assert_kg_and_prior_messages(calls):
    prior = [item for item in calls if item[0] != "kg.graph.exchange"]
    kg = [item for item in calls if item[0] == "kg.graph.exchange"]
    assert len(kg) == (1 if prior else 0)
    if kg:
        rag = json.loads(prior[0][2])
        exchange, route, body = kg[0]
        value = json.loads(body)
        delete = rag["type"] == "DELETE_BY_DOC_IDS"
        assert exchange == "kg.graph.exchange"
        assert route == ("kg.graph.delete" if delete else "kg.graph.build.by_ids")
        assert UUID(value["taskId"]).version == 4
        assert body == encode_json(
            {
                "taskId": value["taskId"],
                "type": "DELETE_BY_DOC_IDS" if delete else "BUILD_BY_DOC_IDS",
                "documentIds": rag["documentIds"],
            }
        )
    return prior
