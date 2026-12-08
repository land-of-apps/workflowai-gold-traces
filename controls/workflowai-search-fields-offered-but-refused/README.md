# WorkflowAI: the search page offers metadata keys the search refuses

<!-- cover:start -->
## At a glance

WorkflowAI's run search page suggests the metadata keys found on a customer's runs, such as `user-agent`. On BASE, searching by a suggested key that contains a dash, space, slash or quote was refused with '400 Invalid nested field format': the page offered fields the search could not handle. PR 585 quotes the key in the query. **Web requests, database queries, user-facing errors.** Control case: the defect is on BASE and HEAD fixes it.

![What goes wrong](diagrams/issue-flow.svg)

## What the recordings show

Every call, query and exception below is from the AppMap recordings committed in this folder. The boxes quote the source line behind each step. Drawn with the `appmap-diagram` skill from getappmap/skills; the notes behind them are in [`diagrams/`](diagrams/), so they can be drawn again.

**Before** (BASE `9c649a266`): `to_clause` rejects the key `user-agent` with `BadRequestError`; no query runs. The test fails.

![sequence-base](diagrams/sequence-base.png)

**After** (HEAD `0ab1d7822`): `to_clause` builds `metadata['user-agent'] = …` and the search returns the run.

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
                   runs carry free-form metadata set by the customer's code
    stack          Python 3.12, FastAPI, clickhouse-connect, MongoDB 7, ClickHouse, Azurite, Poetry,
                   pytest component tests against real containers
    BASE           9c649a266   main before the change (committed 2025-06-25 19:53:51 UTC)
    HEAD           0ab1d7822   main after the change, the merge commit of pull request 585 (2025-06-25 20:56:33 UTC)
    PR under review "allow searching in unusual metadata keys": ClickhouseRun.to_clause stops rejecting metadata
                   keys that are not identifier paths and quotes them into the ClickHouse literal instead
    finding        latent on BASE, fixed by HEAD: the search-fields endpoint lists every metadata key on the
                   tenant's runs, the search endpoint answers 400 for any of them with a hyphen, a space or a quote
    queue          evlawler/appmap-rules, WorkflowAI row 585

The review of HEAD against BASE is in [REVIEW.md](REVIEW.md), written as the review the pull
request would have received before merge. This README records how it was produced, one
section per stage of the [protocol](../../PROTOCOL.md). A known-bug control: the probe was written
from the change's shape (a validation removed from a query builder) and from what the neighbouring
endpoint offers, before the PR's own fixture rows were read.

## What the application does

`GET /v1/{tenant}/agents/{id}/schemas/{n}/runs/search/fields` builds the field picker for the
runs page: schema fields, standard fields, and one `metadata.<key>` entry per distinct key found on
the tenant's runs in the last 90 days (`ClickhouseClient.aggregate_task_metadata_fields`).
`POST /v1/{tenant}/agents/{id}/runs/search` takes field queries and returns `{items, count}`;
each `metadata.<key>` query becomes `metadata['<key>'] = {v:String}` through
`ClickhouseRun.to_clause`.

## Stage 0: prerequisites, before AppMap

- Build: `poetry env use python3.12 && poetry install` in both worktrees, exit 0.
- The project's own tests: `docker compose up -d mongo clickhouse azurite`, then
  `poetry run pytest api/tests/component/search/search_runs_v1_test.py -q`: `46 passed` on BASE,
  `48 passed` on HEAD, the two new rows being the PR's (`files/evidence/step0-tests-{base,head}.txt`).
  Redis is not needed, the component conftest sets `JOBS_BROKER_URL=memory://`.
- App starts and answers a real request: `bin/serve-once.py` starts `api.main:app` under uvicorn
  with the component environment, `GET /openapi.json` 200, `GET /chiefofstaff.ai/api/keys` with the
  test JWT 200 `[]`, on both sides (`files/evidence/step0-server-start-{base,head}.txt`).
- The recorded tests reach the code without mocks: the search tests insert rows into the real
  ClickHouse `runs` table and a task and organisation into the real MongoDB, then send real
  requests through `ASGITransport` to the real app. Only outbound HTTP (analytics, LLM providers)
  is mocked.

All four held, so AppMap was set up.

## Stage 1: where the change is

`api/core/storage/clickhouse/models/runs.py`, `ClickhouseRun.to_clause`, `SearchField.METADATA`
branch: `query.validate_keypath()` (an identifier-path regex, 400 on mismatch) is replaced by
`escaped_key = query.key_path.replace("'", "''")` interpolated into `metadata['{escaped_key}']`.
A parametrised unit test with four injection-shaped keys, and two rows with a hyphenated and a
spaced key added to the component fixture and its expectations.

## Stage 2: the baseline on BASE

**Recording depth.** `appmap.yml` (`files/appmap.yml`): `api.routers`, `api.services`,
`core.storage.clickhouse`, `core.domain.errors`. `APPMAP_DISPLAY_PARAMS=true` so the query text
and the `SearchQuery` passed to `to_clause` reach the trace.

**What was recorded.** The project's `test_return_all_runs` and `test_search_fields_suggestions`,
and the probe, seven recordings per side (`files/evidence/baseline-{base,head}-2026-09-22.txt`).

## Stage 3: apply the change

Same `appmap.yml`, same probe, same containers and agent on HEAD.

## Stage 4: review the drift and the coverage

The project's two tests reach `to_clause` for metadata on both sides and pass on both, with
identifier keys only, so the compare shows no drift. The change removes a validation from a
function that both search queries call, and the sibling endpoint hands out the very values that
validation was judging. Stage 5 asked whether those two agree.

## Stage 5: go deep on that area, on both branches

`files/search_runs_unusual_metadata_keys_test.py`, placed in `api/tests/component/search/`. It
seeds the project's five `searchable_runs.json` rows plus one run dated today whose metadata keys
are `user-agent`, `a key with a space`, `it's a key` and `back\slash`. One test asserts the fields
endpoint offers all four; one parametrised test searches by each and asserts the run comes back
with count 1.

BASE: `4 failed, 1 passed`, the fields endpoint offers all four and every search is `400 Bad
Request`. HEAD: `5 passed`. Same result without the agent on both sides
(`files/evidence/no-agent-control-{base,head}-2026-09-22.log`).

## Stage 6: compare and review

`files/tree.py` prints the route, the storage calls, the `SearchQuery` handed to `to_clause` and
each ClickHouse query with its parameters (`files/evidence/{base,head}-trees-2026-09-22.txt`):

    BASE   to_clause key_path='user-agent'   no query follows      400 Invalid nested field format
    HEAD   to_clause key_path='user-agent'   ... AND metadata['user-agent'] = {v2:String}   1 item, count 1
    HEAD   to_clause key_path="it's a key"   ... AND metadata['it''s a key'] = {v2:String}  1 item, count 1

The review is [REVIEW.md](REVIEW.md). One finding, latent on BASE, fixed by HEAD, low: the page
offers fields the search refuses.

**Which stage made the bug visible.** Stage 4 saw no drift, since the project's tests use only
identifier keys. Stage 5 found it by pairing the changed function with the endpoint that feeds it.

**Not an artifact of tracing.** The same probe under plain `poetry run pytest` gives the same
pass/fail on both sides.

## What the environment could not show

The client's field picker was not run. No key that escapes HEAD's quoted literal was searched for
beyond the four probe keys; see REVIEW.md.

## Tool limitations met

- clickhouse-connect calls are not recorded as SQL events by the Python agent, and parameter
  values are `<builtins.str object at ...>` unless `APPMAP_DISPLAY_PARAMS=true` is set.
- The `BadRequestError` is raised in `core.domain.search_query`, outside the recorded packages, so
  BASE's 400 appears as the test failure and as the absence of a `query` call, not as an exception
  event.
- The recordings carry no HTTP server events for requests sent through `ASGITransport`; the
  route appears as a function call.

## What is in this folder

    REVIEW.md                    the AppMap behavioral review, findings first
    reproduce.sh                 unattended: preflight, both worktrees installed, step 0, probe under
                                 appmap-python, call tables per side (AGENT=0 for the no-agent control)
    bin/preflight.sh             dependency check run first by reproduce.sh
    bin/serve-once.py            starts the API with the component environment and answers two requests (step 0)
    files/appmap.yml             the recorder configuration
    files/search_runs_unusual_metadata_keys_test.py   the stage 5 probe
    files/manifest.yaml          gold-trace entries for the probe scenarios and the project's two search tests
    files/tree.py                route, storage calls, to_clause input and ClickHouse queries per recording
    files/traces/{base,head}/    the five probe recordings and the two project tests
    files/evidence/              step 0 logs, baseline summary, call tables, probe output without the
                                 agent, dated 2026-09-22

Nothing here is sent to the upstream project. The probe and configuration are added on top
of two of its existing commits in local worktrees.

## Reproduce the review

Needs Linux x86_64 with Docker, Python 3.12, Poetry, git, python3, and network to github.com,
PyPI and Docker Hub. About 15 minutes, most of it `poetry install`.

    git clone https://github.com/evlawler/goldtrace-examples
    cd goldtrace-examples/workflowai-search-fields-offered-but-refused
    ./reproduce.sh

Expected: `4 failed` on BASE, each a `400 Bad Request` from `/runs/search`, `7 passed` on HEAD.
Then `AGENT=0 ./reproduce.sh` for the same pass/fail with no agent.

Repositories, commits and pull request numbers are named. The people who wrote them are not.

Copyright 2026 Elizabeth Lawler. CC BY 4.0.
