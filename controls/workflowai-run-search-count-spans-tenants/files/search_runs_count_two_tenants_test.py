# pyright: reportPrivateUsage=False
"""Probe: the count returned by POST /v1/_/agents/{id}/runs/search must only count the caller's runs.

Seeds the project's searchable_runs fixture for tenant 1 / task uid 1, then one more run under a
different tenant_uid that shares task uid 1, and checks that items and count agree.
"""

import asyncio
from typing import Any, cast
from unittest.mock import Mock

import pytest

from core.utils.uuid import uuid7
from tests.component.common import IntegrationTestClient
from tests.component.conftest import _INT_DB_NAME, _build_storage
from tests.utils import fixtures_json

OTHER_TENANT_UID = 2


@pytest.fixture(scope="module")
async def runs_shared_task_uid(int_clickhouse_client: Any):
    from core.storage.clickhouse.clickhouse_client import ClickhouseClient
    from core.storage.clickhouse.models.runs import ClickhouseRun

    client = cast(ClickhouseClient, int_clickhouse_client)
    docs = [ClickhouseRun.model_validate(run) for run in fixtures_json("runs/searchable_runs.json")]
    for run in docs:
        run.run_uuid = uuid7()
        run.conversation_id = uuid7()
    own = len(docs)

    other = docs[0].model_copy(deep=True)
    other.tenant_uid = OTHER_TENANT_UID
    other.run_uuid = uuid7()
    other.conversation_id = uuid7()
    assert other.task_uid == docs[0].task_uid == 1
    docs.append(other)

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
    return own


@pytest.fixture(autouse=True)
async def setup_task(test_client: IntegrationTestClient):
    return await test_client.create_task(
        input_schema={"type": "object", "properties": {"name": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"greeting": {"type": "string"}}},
    )


@pytest.mark.no_truncate
async def test_search_count_matches_the_callers_runs(test_client: IntegrationTestClient, runs_shared_task_uid: int):
    response = await test_client.post("/v1/_/agents/greet/runs/search", json={})
    assert len(response["items"]) == runs_shared_task_uid
    assert response["count"] == len(response["items"]), response["count"]


@pytest.mark.no_truncate
async def test_filtered_search_count_matches_the_callers_runs(
    test_client: IntegrationTestClient,
    runs_shared_task_uid: int,
):
    response = await test_client.post(
        "/v1/_/agents/greet/runs/search",
        json={"field_queries": [{"field_name": "status", "operator": "is", "values": ["success"], "type": "string"}]},
    )
    assert response["items"], "the fixture has successful runs"
    assert response["count"] == len(response["items"]), response["count"]
