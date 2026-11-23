# AppMap behavioral review: WorkflowAI 696, max memory usage when fetching cache

    BASE   62d2dc2fa   main before the change
    HEAD   2c8981522   the merge commit of pull request 696
    scope  api/core/storage/clickhouse/clickhouse_client.py (query settings, prewhere, tenant filter in
           _search_where and fetch_cached_run), query_builder.py (PREWHERE), one new query-builder unit test;
           plus an unrelated Gemini thinking-budget mapping change and a client package bump
    traces files/traces/{base,head}, recorded with appmap-python 3.0.1 and APPMAP_DISPLAY_PARAMS=true from
           the component test rig against MongoDB 7, ClickHouse and Azurite in docker compose

## Findings

### 1. The run-search count is not scoped to the caller's tenant (latent on BASE, fixed by HEAD)

Severity: low. `POST /v1/{tenant}/agents/{id}/runs/search` returns `items` filtered by tenant and
task, and `count` filtered by task only. The two disagree as soon as another tenant holds runs
under the same task uid, and the `COUNT()` scans every tenant's rows for that uid, which is the
memory cost the pull request is titled after. Task uids are random 32-bit values
(`core.utils.ids.id_uint32`), so a cross-tenant collision is unlikely on any one platform, and
what leaks is a number, not a row. That keeps it at low.

What the traces show (`files/traces/base/test_search_count_matches_the_callers_runs.appmap.json`,
call table in `files/evidence/base-trees-2026-09-22.txt`). Five runs seeded for tenant 1 and one
for tenant 2, all with `task_uid = 1`; the request is made as tenant 1:

    api.routers.runs_v1.search_runs
        ClickhouseClient.search_task_runs
        ClickhouseClient._runs
            query: SELECT <columns> FROM runs WHERE tenant_uid = {v0} AND task_uid = {v1} ... LIMIT 20
            parameters: {'v0': 1, 'v1': 1}
        ClickhouseClient.count_filtered_task_runs
            query: SELECT COUNT() FROM runs WHERE task_uid = {v0}
            parameters: {'v0': 1}
      test_failure: assert 6 == 5

`_runs` wraps its where clause in `_with_tenant`; `count_filtered_task_runs` takes
`_search_where` straight to `Q` and `_search_where` on BASE adds only the task uid. On HEAD
`_search_where` returns `self._with_tenant(w)`, the count query reads `WHERE tenant_uid = {v0}
AND task_uid = {v1}`, and both probe scenarios pass, count 5 and items 5, count 4 and items 4 with
`status is success` (`files/traces/head/...`). The same pass/fail holds without the agent
(`files/evidence/no-agent-control-{base,head}-2026-09-22.log`).

The response is what a customer sees on the runs page: a total that says 6 with 5 rows to page
through, and, in the filtered case, 5 with 4.

### Intended behaviour confirmed

- Items were already tenant-scoped on BASE: the same trace shows `tenant_uid = 1` on the items
  query on both sides. Only the count changes.
- The project's own `test_return_all_runs` records the same route and storage calls on both sides
  and passes on both; with one tenant the two numbers agree, which is why the ordinary compare
  shows the query text changing and nothing else.

### Noted, not a defect

- On HEAD the items query carries the tenant filter twice, `WHERE tenant_uid = {v0} AND
  tenant_uid = {v1} AND task_uid = {v2}` with `v0 = v1`: `_search_where` now adds it and `_runs`
  adds it again through `_with_tenant`. Redundant, harmless.

## Coverage

The PR's title change, `fetch_cached_run` with `PREWHERE cache_hash`, `max_memory_usage` 100 MB and
`max_execution_time`, is reached by no component test on either side: cache hits happen inside a
run with `use_cache`, and the component run tests mock the LLM provider but do not repeat a
request with the same cache hash. The new unit test `test_prewhere_clause` covers the SQL text
of `Q` only. This review does not claim anything about the cache path beyond the SQL shape, and
the settings dictionary was not observed reaching ClickHouse in any recording (the query
recordings here all show `settings: None`, since none of them go through `fetch_cached_run`).

Symbols changed by the PR and reached by the recordings on both sides: `ClickhouseClient.query`,
`_runs`, `_search_where`, `count_filtered_task_runs`, `search_task_runs`, `Q`. Not reached:
`fetch_cached_run`.

## Limits of this review

- clickhouse-connect calls are not recorded as SQL events by the Python agent; the query text is
  read from the `query` parameter of `ClickhouseClient.query`, which is only present with
  `APPMAP_DISPLAY_PARAMS=true`.
- Each `async def` is recorded as returning a coroutine, so the count value is read from the
  probe's assertion, not from a return event.
- The Gemini thinking-budget change and the client package bump in the same merge were not
  exercised.
