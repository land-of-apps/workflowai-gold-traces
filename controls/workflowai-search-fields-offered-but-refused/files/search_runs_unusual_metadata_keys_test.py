# pyright: reportPrivateUsage=False
"""Probe: every metadata key the search-fields endpoint offers must be searchable.

Seeds the project's searchable_runs fixture plus one run whose metadata carries keys that are
not identifiers (a hyphen, a space, a single quote, a backslash), then checks that
GET .../runs/search/fields lists each key and POST .../runs/search finds the run by it.
"""

import asyncio
from datetime import date
from typing import Any, cast
from unittest.mock import Mock

import pytest

from core.utils.uuid import uuid7
from tests.component.common import IntegrationTestClient
from tests.component.conftest import _INT_DB_NAME, _build_storage
from tests.utils import fixtures_json

UNUSUAL_KEYS = ["user-agent", "a key with a space", "it's a key", "back\\slash"]
MARKER = "unusual-metadata-run"


@pytest.fixture(scope="module")
async def runs_with_unusual_keys(int_clickhouse_client: Any):
    from core.storage.clickhouse.clickhouse_client import ClickhouseClient
    from core.storage.clickhouse.models.runs import ClickhouseRun

    client = cast(ClickhouseClient, int_clickhouse_client)
    docs = [ClickhouseRun.model_validate(run) for run in fixtures_json("runs/searchable_runs.json")]
    for run in docs:
        run.run_uuid = uuid7()
        run.conversation_id = uuid7()

    unusual = docs[0].model_copy(deep=True)
    unusual.run_uuid = uuid7()
    unusual.conversation_id = uuid7()
    unusual.metadata = {key: MARKER for key in UNUSUAL_KEYS}
    unusual.created_at_date = date.today()
    docs.append(unusual)

    await client.command("TRUNCATE TABLE runs")
    await client.insert_models("runs", docs, {"async_insert": 0, "wait_for_async_insert": 1})

    base_storage = _build_storage(mock_encryption=Mock())
    db = base_storage.client[_INT_DB_NAME]
    names = await db.list_collection_names()
    await asyncio.gather(*(db[c].delete_many({}) for c in names if c != "system.profile"))
    await base_storage._tasks_collection.insert_one({"tenant": "chiefofstaff.ai", "task_id": "greet", "uid": 1})
    await base_storage._organization_collection.insert_one(
        {"tenant": "chiefofstaff.ai", "uid": 1, "org_id": "org_2iPlfJ5X4LwiQybM9qeT00YPdBe"},
    )
    return str(unusual.run_uuid)


@pytest.fixture(autouse=True)
async def setup_task(test_client: IntegrationTestClient):
    return await test_client.create_task(
        input_schema={"type": "object", "properties": {"name": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"greeting": {"type": "string"}}},
    )


@pytest.mark.no_truncate
async def test_search_fields_offer_the_unusual_keys(test_client: IntegrationTestClient, runs_with_unusual_keys: str):
    result = await test_client.get("/v1/_/agents/greet/schemas/1/runs/search/fields")
    offered = {f["field_name"] for f in result["fields"]}
    missing = [k for k in UNUSUAL_KEYS if f"metadata.{k}" not in offered]
    assert not missing, missing


@pytest.mark.no_truncate
@pytest.mark.parametrize("key", UNUSUAL_KEYS)
async def test_search_by_an_offered_metadata_key(
    test_client: IntegrationTestClient,
    runs_with_unusual_keys: str,
    key: str,
):
    response = await test_client.post(
        "/v1/_/agents/greet/runs/search",
        json={"field_queries": [{"field_name": f"metadata.{key}", "operator": "is", "values": [MARKER], "type": "string"}]},
    )
    assert [item["id"] for item in response["items"]] == [runs_with_unusual_keys]
    assert response["count"] == 1
