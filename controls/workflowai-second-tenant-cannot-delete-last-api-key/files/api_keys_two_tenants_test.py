"""Probe for the API key routes when two tenants each remove their last key.

Runs against the component test rig (real MongoDB with the project's migrations applied).
"""

from httpx import AsyncClient

# Same JWT the run tests use for a second tenant (notchiefofstaff.ai / another_org).
_OTHER_TENANT_JWT = "eyJhbGciOiJFUzI1NiJ9.eyJ0ZW5hbnQiOiJub3RjaGllZm9mc3RhZmYuYWkiLCJzdWIiOiJndWlsbGF1bWVAbm90Y2hpZWZvZnN0YWZmLmFpIiwib3JnSWQiOiJhbm90aGVyX29ybCIsIm9yZ1NsdWciOiJhbm90aGVyLXRlc3QtMjEiLCJpYXQiOjE3MTU5ODIzNTEsImV4cCI6MTgzMjE2NjM1MX0.tGlIHc59ed_qAjXyb6aDtg16gsRVzcC6lBueU_E3k44NIO2XkBVAmN9CJO1PwUd5ldbHYsQCpw_wYMfkfW7GKw"


async def _create_key(client: AsyncClient, slug: str, headers: dict[str, str] | None = None) -> str:
    response = await client.post(f"/{slug}/api/keys", json={"name": f"{slug} key"}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _list_keys(client: AsyncClient, slug: str, headers: dict[str, str] | None = None) -> list[str]:
    response = await client.get(f"/{slug}/api/keys", headers=headers)
    assert response.status_code == 200, response.text
    return [key["id"] for key in response.json()]


async def test_two_tenants_delete_their_last_api_key(int_api_client: AsyncClient):
    other = {"Authorization": f"Bearer {_OTHER_TENANT_JWT}"}

    first_key = await _create_key(int_api_client, "chiefofstaff.ai")
    other_key = await _create_key(int_api_client, "notchiefofstaff.ai", other)

    first_delete = await int_api_client.delete(f"/chiefofstaff.ai/api/keys/{first_key}")
    assert first_delete.status_code == 204, first_delete.text

    other_delete = await int_api_client.delete(f"/notchiefofstaff.ai/api/keys/{other_key}", headers=other)
    assert other_delete.status_code == 204, other_delete.text

    assert await _list_keys(int_api_client, "chiefofstaff.ai") == []
    assert await _list_keys(int_api_client, "notchiefofstaff.ai", other) == []


async def test_tenant_creates_a_key_again_after_both_tenants_emptied_theirs(int_api_client: AsyncClient):
    other = {"Authorization": f"Bearer {_OTHER_TENANT_JWT}"}

    first_key = await _create_key(int_api_client, "chiefofstaff.ai")
    other_key = await _create_key(int_api_client, "notchiefofstaff.ai", other)
    await int_api_client.delete(f"/chiefofstaff.ai/api/keys/{first_key}")
    await int_api_client.delete(f"/notchiefofstaff.ai/api/keys/{other_key}", headers=other)

    new_key = await _create_key(int_api_client, "notchiefofstaff.ai", other)
    assert await _list_keys(int_api_client, "notchiefofstaff.ai", other) == [new_key]
    assert await _list_keys(int_api_client, "chiefofstaff.ai") == []
