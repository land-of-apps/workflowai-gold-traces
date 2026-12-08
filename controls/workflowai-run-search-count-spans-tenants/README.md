# WorkflowAI: the run-search count includes other tenants' runs

<!-- cover:start -->
## At a glance

WorkflowAI stores every customer's AI runs in one ClickHouse database and filters by tenant. On BASE, the run search returned the right rows, but the total count beside them was computed without the tenant filter, so a customer's search reported a count that included other customers' runs. PR 696 adds the tenant to the count query. **Security, data isolation, database queries.** Control case: the defect is on BASE and HEAD fixes it.

![What goes wrong](diagrams/issue-flow.svg)

## What the recordings show

Every call, query and exception below is from the AppMap recordings committed in this folder. The boxes quote the source line behind each step. Drawn with the `appmap-diagram` skill from getappmap/skills; the notes behind them are in [`diagrams/`](diagrams/), so they can be drawn again.

**Before** (BASE `62d2dc2fa`): the rows are fetched for the tenant, then `count_filtered_task_runs` builds a WHERE clause without the tenant. The test fails.

![sequence-base](diagrams/sequence-base.png)

**After** (HEAD `2c8981522`): the same calls; the count's WHERE clause now starts with `tenant_uid = 1`.

![sequence-head](diagrams/sequence-head.png)

## Reproduce it

```sh
./reproduce.sh            # rebuild both commits and compare the committed recordings
RECORD=1 ./reproduce.sh   # also re-run the tests and re-record
```

Full requirements and steps: [Reproduce the review](#reproduce-the-review).

---
<!-- cover:end -->

track          control, known defect, HEAD is the fix; the review found it blind on BASE
    upstream       WorkflowAI/WorkflowAI
    what it is     Hosted platform for building and running LLM agents: a FastAPI API over MongoDB
                   (organisations, tasks), ClickHouse for runs and their search, a Next.js client;
                   every organisation searches its own runs under /v1/{tenant}/agents/{id}/runs/search
    stack          Python 3.12, FastAPI, clickhouse-connect, MongoDB 7, ClickHouse, Azurite, Poetry,
                   pytest component tests against real containers
    BASE           62d2dc2fa   main before the change (committed 2025-08-08 08:27:25 UTC)
    HEAD           2c8981522   main after the change, the merge commit of pull request 696 (2025-09-01 08:56:52 UTC)
    PR under review "max memory usage when fetching cache": PREWHERE on cache_hash, a memory and time limit on
                   the cache query, and a tenant filter added to the shared search predicate
    finding        latent on BASE, fixed by HEAD: the search response's items are filtered by tenant and
                   task, its count by task only, so another tenant's runs under the same task uid are
                   counted (and scanned) for the caller
    queue          evlawler/appmap-rules, WorkflowAI row 696

The review of HEAD against BASE is in [REVIEW.md](REVIEW.md), written as the review the pull
request would have received before merge. This README records how it was produced, one
section per stage of the [protocol](../../PROTOCOL.md). A known-bug control: the probe was written
from the change's shape (a tenant filter appearing in a predicate that other queries share)
before the PR's own test was read.

## What the application does

`POST /v1/{tenant}/agents/{id}/runs/search` takes field queries and paging and returns
`{items, count}`. `RunsSearchService.search_task_runs` runs two ClickHouse queries in parallel
through `ClickhouseClient`: `search_task_runs` (items, through `_runs`, which wraps every where
clause in `_with_tenant`) and `count_filtered_task_runs` (`SELECT COUNT()`, straight from
`_search_where` to `Q`). The `runs` table holds every tenant's runs, keyed by `tenant_uid`,
`task_uid` and date.

## Stage 0: prerequisites, before AppMap

- Build: `poetry env use python3.12 && poetry install` in both worktrees, exit 0.
- The project's own tests: `docker compose up -d mongo clickhouse azurite`, then
  `poetry run pytest api/tests/component/search/search_runs_v1_test.py -q`: `48 passed` on both
  sides (`files/evidence/step0-tests-{base,head}.txt`). Redis is not needed, the component conftest
  sets `JOBS_BROKER_URL=memory://`.
- App starts and answers a real request: `bin/serve-once.py` starts `api.main:app` under uvicorn
  with the component environment, `GET /openapi.json` 200, `GET /chiefofstaff.ai/api/keys` with the
  test JWT 200 `[]`, on both sides (`files/evidence/step0-server-start-{base,head}.txt`).
- The recorded tests reach the code without mocks: the search tests insert rows into the real
  ClickHouse `runs` table and a task and organisation into the real MongoDB, then send real
  requests through `ASGITransport` to the real app. Only outbound HTTP (analytics, LLM providers)
  is mocked.

All four held, so AppMap was set up.

## Stage 1: where the change is

`api/core/storage/clickhouse/clickhouse_client.py`: `query` takes `settings`; `_runs` takes
`prewhere` and `settings`; `_search_where` returns `self._with_tenant(w)` instead of `w`;
`fetch_cached_run` adds `tenant_uid` to its where, a `PREWHERE cache_hash`, `max_memory_usage`
100 MB and `max_execution_time` from its timeout. `query_builder.py`: `Q` takes `prewhere` and
numbers WHERE parameters after PREWHERE's. One new unit test on `Q`. The same merge also changes
the Gemini thinking-budget mapping and bumps a client package, not reviewed here.

## Stage 2: the baseline on BASE

**Recording depth.** `appmap.yml` (`files/appmap.yml`): `api.routers`, `api.services`,
`core.storage.clickhouse`, `core.domain.errors`. `APPMAP_DISPLAY_PARAMS=true` so the query text
reaches the trace, since clickhouse-connect is not recorded as SQL.

**What was recorded.** The project's `test_return_all_runs` and the probe, three recordings per
side (`files/evidence/baseline-{base,head}-2026-09-22.txt`).

## Stage 3: apply the change

Same `appmap.yml`, same probe, same containers and agent on HEAD.

## Stage 4: review the drift and the coverage

Every changed function except `fetch_cached_run` is reached by `test_return_all_runs` on both
sides. The compare shows one thing: the count query's text changes from `WHERE task_uid = {v0}`
to `WHERE tenant_uid = {v0} AND task_uid = {v1}` (`files/evidence/trace-sql-2026-09-22.txt`). The
test passes on both sides because it seeds one tenant. A filter appearing in a query means the
query answered differently without it, so stage 5 asked what the count says with a second tenant.

`fetch_cached_run` is reached by no component test on either side. Not probed here; see REVIEW.md.

## Stage 5: go deep on that area, on both branches

`files/search_runs_count_two_tenants_test.py`, placed in `api/tests/component/search/`. It seeds
the project's five `searchable_runs.json` rows for tenant 1 and one copy for `tenant_uid = 2`,
all under `task_uid = 1`, then searches as tenant 1 and asserts `count == len(items)`. Two
scenarios: no filter, and `status is success`.

BASE: `2 failed`, `assert 6 == 5` and `assert 5 == 4`. HEAD: `2 passed`. Same result without the
agent on both sides (`files/evidence/no-agent-control-{base,head}-2026-09-22.log`).

## Stage 6: compare and review

`files/tree.py` prints the route, the storage calls and each ClickHouse query with its parameters
(`files/evidence/{base,head}-trees-2026-09-22.txt`). Scenario 1:

    BASE   _runs                    WHERE tenant_uid = 1 AND task_uid = 1 ... LIMIT 20      5 rows
           count_filtered_task_runs WHERE task_uid = 1                                       6
    HEAD   _runs                    WHERE tenant_uid = 1 AND tenant_uid = 1 AND task_uid = 1  5 rows
           count_filtered_task_runs WHERE tenant_uid = 1 AND task_uid = 1                    5

The review is [REVIEW.md](REVIEW.md). One finding, latent on BASE, fixed by HEAD, low: the
count leaks and scans across tenants, but only for tenants whose random task uids collide, and
what leaks is a number.

**Which stage made the bug visible.** Stage 4 pointed at it (the count query gained a filter),
stage 5 showed the consequence. One tenant can never disagree with itself.

**Not an artifact of tracing.** The same probe under plain `poetry run pytest` gives the same
pass/fail on both sides.

## What the environment could not show

The cache path (`fetch_cached_run`, the PREWHERE and the memory limit that the PR is named for)
was not reached by any recording. The client's rendering of a count larger than its rows was not
observed.

## Tool limitations met

- clickhouse-connect calls are not recorded as SQL events by the Python agent, and parameter
  values are `<builtins.str object at ...>` unless `APPMAP_DISPLAY_PARAMS=true` is set. With it
  the query text and its parameter dictionary are in the `query` call's parameters.
- Each `async def` is recorded as returning a coroutine; the count is read from the probe's
  assertion in the test metadata, not from a return event.
- The recordings carry no HTTP server events for requests sent through `ASGITransport`; the
  route appears as a function call.

## What is in this folder

    REVIEW.md                    the AppMap behavioral review, findings first
    reproduce.sh                 unattended: preflight, both worktrees installed, step 0, probe under
                                 appmap-python, call tables per side (AGENT=0 for the no-agent control)
    bin/preflight.sh             dependency check run first by reproduce.sh
    bin/serve-once.py            starts the API with the component environment and answers two requests (step 0)
    files/appmap.yml             the recorder configuration
    files/search_runs_count_two_tenants_test.py   the stage 5 probe
    files/manifest.yaml          gold-trace entries for the two probe scenarios and the project's search test
    files/tree.py                route, storage calls and ClickHouse queries per recording
    files/traces/{base,head}/    the two probe recordings and test_return_all_runs
    files/evidence/              step 0 logs, baseline summary, query text per side, call tables,
                                 probe output without the agent, dated 2026-09-22

Nothing here is sent to the upstream project. The probe and configuration are added on top
of two of its existing commits in local worktrees.

## Reproduce the review

Needs Linux x86_64 with Docker, Python 3.12, Poetry, git, python3, and network to github.com,
PyPI and Docker Hub. About 15 minutes, most of it `poetry install`.

    git clone https://github.com/evlawler/goldtrace-examples
    cd goldtrace-examples/workflowai-run-search-count-spans-tenants
    ./reproduce.sh

Expected: `2 failed` on BASE with `assert 6 == 5` and `assert 5 == 4`, `3 passed` on HEAD, and the
count query in the BASE call table without `tenant_uid`. Then `AGENT=0 ./reproduce.sh` for the
same pass/fail with no agent.

Repositories, commits and pull request numbers are named. The people who wrote them are not.

Copyright 2026 Elizabeth Lawler. CC BY 4.0.
