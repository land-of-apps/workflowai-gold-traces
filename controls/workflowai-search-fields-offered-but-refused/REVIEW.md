# AppMap behavioral review: WorkflowAI 585, allow searching in unusual metadata keys

    BASE   9c649a266   main before the change
    HEAD   0ab1d7822   the merge commit of pull request 585
    scope  api/core/storage/clickhouse/models/runs.py (ClickhouseRun.to_clause for metadata fields),
           one client unit test, two rows in the component search fixture
    traces files/traces/{base,head}, recorded with appmap-python 3.0.1 and APPMAP_DISPLAY_PARAMS=true from
           the component test rig against MongoDB 7, ClickHouse and Azurite in docker compose

## Findings

### 1. The search-fields endpoint offers metadata keys the search endpoint refuses (latent on BASE, fixed by HEAD)

Severity: low. `GET /v1/{tenant}/agents/{id}/schemas/{n}/runs/search/fields` lists every metadata key
found on the tenant's runs in the last 90 days, straight from `mapKeys(metadata)` in ClickHouse.
`POST .../runs/search` then answers 400 "Invalid nested field format" for any of those keys that is
not an identifier path (`^[a-zA-Z0-9\[\]_]+(\.[a-zA-Z0-9\[\]_]+)*$`): a hyphen, a space, a quote.
Metadata keys are set by the customer's own code and by the OpenAI-compatible endpoint, so keys
like `user-agent` are ordinary. A user picks a field the page offered and gets an error. Low
because nothing leaks and nothing is written; the search is simply unavailable for those keys.

What the traces show. One run seeded with the keys `user-agent`, `a key with a space`, `it's a key`
and `back\slash`, `created_at_date` today. On both sides
(`files/traces/{base,head}/test_search_fields_offer_the_unusual_keys.appmap.json`):

    api.routers.task_schemas_v1.list_task_runs_search_fields
        ClickhouseClient.aggregate_task_metadata_fields
            query: SELECT key, groupArrayDistinct(value) ... arrayJoin(mapKeys(metadata)) AS key ... GROUP BY key

and all four keys come back as `metadata.<key>` fields. Then, for each key
(`files/traces/base/test_search_by_an_offered_metadata_key_user-agent.appmap.json`, call table in
`files/evidence/base-trees-2026-09-22.txt`):

    api.routers.runs_v1.search_runs
        ClickhouseClient.search_task_runs
        ClickhouseClient._search_where
          ClickhouseRun.to_clause SearchQueryNested(field=METADATA, key_path='user-agent', operation=IS 'unusual-metadata-run')
        ClickhouseClient.count_filtered_task_runs
        ClickhouseClient._search_where
          ClickhouseRun.to_clause SearchQueryNested(... key_path='user-agent' ...)
      test_failure: HTTPStatusError: Client error '400 Bad Request' for url '.../runs/search'

No `ClickhouseClient.query` call follows `to_clause` on BASE: `validate_keypath` raises
`BadRequestError` before any SQL is built. On HEAD the same request builds and runs both queries:

        query: SELECT <columns> FROM runs WHERE tenant_uid = {v0} AND task_uid = {v1} AND metadata['user-agent'] = {v2} ... LIMIT 20
        query: SELECT COUNT() FROM runs WHERE task_uid = {v0} AND metadata['user-agent'] = {v1}

and the response holds the one run, count 1. BASE `4 failed, 1 passed`, HEAD `5 passed`; the same
without the agent (`files/evidence/no-agent-control-{base,head}-2026-09-22.log`).

### Intended behaviour confirmed

- HEAD quotes the key into the ClickHouse string literal with single quotes doubled:
  `metadata['it''s a key']` for `it's a key`, and `metadata['back\slash']` for the backslash key,
  both of which returned the seeded run. The value side stays a bound parameter (`{v2:String}`) on
  both sides.
- Identifier keys behave the same on both sides: the project's `test_return_all_runs` and
  `test_search_fields_suggestions` record the same route and storage calls and pass on both.

### Noted, not a defect

- The count query in this revision carries `task_uid` only while the items query carries
  `tenant_uid AND task_uid`. That is the defect reviewed as WorkflowAI 696 in this repository
  (`workflowai-run-search-count-spans-tenants`), present on both sides here and untouched by 585.
- The key is interpolated into the SQL text rather than bound as a parameter. With the quote
  doubling the four probe keys and the PR's own four injection strings pass; this review did not
  try to find a key that escapes the literal. ClickHouse's own escaping of backslashes inside a
  single-quoted literal is why `back\slash` matched: `\s` is not an escape sequence it recognises,
  so the key was matched as written. A key ending in a single backslash was not tried.

## Coverage

Symbols changed by the PR and reached by the recordings on both sides: `ClickhouseRun.to_clause`
(the metadata branch), through `_search_where`, `search_task_runs` and `count_filtered_task_runs`
from the real route. `SearchQueryNested.validate_keypath` is called on BASE (the 400 comes from it)
but is outside the recorded packages, so it appears only as the resulting test failure. The PR's
unit test `test_search_metadata_sql_injection_protection` is a client-level test, not recorded.

## Limits of this review

- clickhouse-connect calls are not recorded as SQL events by the Python agent; the query text is
  read from the `query` parameter of `ClickhouseClient.query`, present only with
  `APPMAP_DISPLAY_PARAMS=true`.
- The `BadRequestError` on BASE is raised in `core.domain.search_query`, which `appmap.yml` does
  not record; the trace shows the 400 as the test failure, not as an exception event.
- The client's field picker, which is where a user would meet the 400, was not run.
