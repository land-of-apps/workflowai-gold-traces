# WorkflowAI: the second tenant to delete its last API key gets a 500

<!-- cover:start -->
## At a glance

WorkflowAI keeps each organisation's API keys in a list on its MongoDB document, with a unique index on key ids. That index counted an empty list as the value 'null', so once one organisation deleted its only API key, every other organisation that tried to delete its last key got a 500 error. PR 548 replaces the index. **Resiliency, database, web requests.** Control case: the defect is on BASE and HEAD fixes it.

![What goes wrong](diagrams/issue-flow.svg)

## What the recordings show

Every call, query and exception below is from the AppMap recordings committed in this folder. The boxes quote the source line behind each step. Drawn with the `appmap-diagram` skill from getappmap/skills; the notes behind them are in [`diagrams/`](diagrams/), so they can be drawn again.

**Before** (BASE `cec3b5c16`): the first organisation's delete succeeds; the second organisation's `$pull` is refused by the unique index (duplicate null) and the request fails with 500.

![sequence-base](diagrams/sequence-base.png)

**After** (HEAD `23b5db69a`): the new index ignores empty lists, so both deletes succeed.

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
                   (organisations, tasks, runs), ClickHouse for run analytics, a Next.js client;
                   every organisation manages its own API keys under /{tenant}/api/keys
    stack          Python 3.12, FastAPI, pymongo async driver, MongoDB 7, ClickHouse, Azurite,
                   Poetry, pytest component tests against real containers
    BASE           cec3b5c16   main before the change (committed 2025-06-23 18:27:58 UTC)
    HEAD           23b5db69a   main after the change, the merge commit of pull request 548 (2025-06-23 18:29:22 UTC)
    PR under review "fix MongoDB API key index to prevent duplicate key errors": a new migration that
                   replaces the unique index on api_keys.id, plus a storage-level test
    finding        latent on BASE, fixed by HEAD: once one organisation has deleted its only API key,
                   every other organisation's attempt to delete its last key answers 500, the unique
                   index counting an empty api_keys array as the key value null
    queue          evlawler/appmap-rules, WorkflowAI row 548

The review of HEAD against BASE is in [REVIEW.md](REVIEW.md), written as the review the pull
request would have received before merge. This README records how it was produced, one
section per stage of the [protocol](../../PROTOCOL.md). A known-bug control: the probe was written
from the change's shape (an index whose partial filter changes) before the PR's own test was
read for its expected result.

## What the application does

`POST /{tenant}/api/keys` creates a key for the caller's organisation, `GET` lists them, `DELETE
/{tenant}/api/keys/{id}` removes one. Keys live in an `api_keys` array on the organisation's
document in `org_settings`; `MongoOrganizationStorage.create_api_key_for_organization` does a
`$push`, `delete_api_key_for_organization` a `$pull`. Two unique partial indexes guard the array,
one on `api_keys.hashed_key`, one on `api_keys.id`.

## Stage 0: prerequisites, before AppMap

- Build: `poetry env use python3.12 && poetry install` in both worktrees, exit 0 (Poetry warns that
  `configargparse 1.7` is yanked upstream; the install completes).
- The project's own tests: `docker compose up -d mongo clickhouse azurite`, then
  `poetry run pytest api/tests/component/api_keys -x -q` on BASE: `10 passed`
  (`files/evidence/baseline-2026-09-22.txt`). The Redis container did not start (host port 6379
  in use); the component conftest sets `JOBS_BROKER_URL=memory://` so it is not needed.
- App starts and answers a real request: `bin/serve-once.py` starts `api.main:app` under uvicorn
  with the component environment, `GET /openapi.json` 200, `GET /chiefofstaff.ai/api/keys` with the
  test JWT 200 `[]`, on both sides (`files/evidence/step0-server-start-{base,head}.txt`).
- The recorded tests reach the code without mocks: the component rig sends real requests through
  `ASGITransport` to the real app, storage is the real MongoDB (`workflowai_int_test`, dropped and
  migrated per session), only outbound HTTP (analytics, LLM providers) is mocked.

All four held, so AppMap was set up.

## Stage 1: where the change is

`api/core/storage/mongo/migrations/migrations/m2025_05_06_fix_api_key_id_index.py` (new): drop
`org_settings_api_key_id_index` (partial filter `api_keys: {$exists: true}`), create
`unique_api_key_id` (partial filter `api_keys.id: {$exists: true}`), with a rollback that restores
the old one. Registered at the end of `MIGRATIONS` in `migrate.py`. One new storage test with two
tenants.

## Stage 2: the baseline on BASE

**Recording depth.** `appmap.yml` (`files/appmap.yml`): `api.routers`, `api.services`,
`core.storage.mongo`, `core.domain.errors`, the pymongo async collection shallow.

**What was recorded.** `poetry run appmap-python pytest api/tests/component/api_keys`, 12
recordings per side including the probe (`files/evidence/baseline-2026-09-22.txt`).

## Stage 3: apply the change

Same `appmap.yml`, same probe, same containers and agent on HEAD. The migrations run in the
session fixture, so HEAD's database carries the new index before the first recording.

## Stage 4: review the drift and the coverage

`FixAPIKeyIdIndexMigration.apply` is in 0 of 12 HEAD recordings (it runs before recording
starts). `delete_api_key_for_organization` is reached by the project's `test_delete_api_key` on
both sides, one tenant, same calls, 204 on both
(`files/traces/{base,head}/test_delete_api_key.appmap.json`). So the changed area looked covered
and the compare showed nothing. What the index change is about is two documents, not one:
stage 5 was required for a second tenant.

## Stage 5: go deep on that area, on both branches

`files/api_keys_two_tenants_test.py`, placed in `api/tests/component/api_keys/`, through the HTTP
routes with the rig's test JWT and the second-tenant JWT the run tests already use. Two
scenarios:

1. each tenant creates one key and deletes it; both `DELETE`s expected 204, both lists `[]`;
2. the same, then the second tenant creates a new key; expected to be its only key.

BASE: `2 failed`, both at the second tenant's `DELETE`, `assert 500 == 204`; the project's log
shows `E11000 duplicate key error ... index: org_settings_api_key_id_index dup key: { api_keys.id:
null }`. HEAD: `2 passed`. Same result without the agent on both sides
(`files/evidence/no-agent-control-{base,head}-2026-09-22.log`).

## Stage 6: compare and review

`files/tree.py` prints the route calls with the storage calls underneath and the test outcome
(`files/evidence/{base,head}-trees.txt`). Scenario 1, the second delete onward:

    BASE   api.routers.api_keys.delete_api_key
             MongoOrganizationStorage.delete_api_key_for_organization
               PartialStorage._update_one            ($pull)
           test_failure: assert 500 == 204           (no list_api_keys follows)
    HEAD   api.routers.api_keys.delete_api_key
             MongoOrganizationStorage.delete_api_key_for_organization
               PartialStorage._update_one            ($pull)
           api.routers.api_keys.list_api_keys
             MongoOrganizationStorage.get_api_keys_for_organization   x2, both []

The index listings explain the difference (`files/evidence/org-settings-api-key-indexes-*.txt`):

    BASE   org_settings_api_key_id_index  unique  {api_keys: {$exists: true}}
    HEAD   unique_api_key_id              unique  {api_keys.id: {$exists: true}}

With the BASE filter an organisation whose array is `[]` is still indexed, under `null`. The
first tenant to empty its array owns that entry; the second tenant's `$pull` would create a
duplicate and is refused.

The review is [REVIEW.md](REVIEW.md). One finding, latent on BASE, fixed by HEAD, high: it
takes one organisation deleting its only key to break key deletion for everyone else.

**Which stage made the bug visible.** Stage 5. The project's tests and the BASE compare cover
one tenant, and one tenant can never hit a uniqueness conflict with itself.

**Not an artifact of tracing.** The same probe under plain `poetry run pytest` gives the same
pass/fail on both sides.

## What the environment could not show

The client's handling of the 500 on the API-keys page was not observed. Migration rollback was
not run.

## Tool limitations met

- The Python agent records each `async def` as returning a coroutine; awaited return values and
  the `DuplicateKeyError` raised inside `_update_one` are not in the trace. The failure is read
  from the recording's test metadata and from the project's own log of the no-agent run.
- `pymongo.asynchronous.collection` listed in `appmap.yml` produced no events, so the MongoDB
  operations are read from `_update_one`'s parameters and the source.
- The recordings carry no HTTP server events for requests sent through `ASGITransport`; the
  routes appear as function calls.

## What is in this folder

    REVIEW.md                    the AppMap behavioral review, findings first
    reproduce.sh                 unattended: preflight, both worktrees installed, step 0, probe under
                                 appmap-python, call tables and index listings per side (AGENT=0 for the no-agent control)
    bin/preflight.sh             dependency check run first by reproduce.sh
    bin/serve-once.py            starts the API with the component environment and answers two requests (step 0)
    files/appmap.yml             the recorder configuration
    files/api_keys_two_tenants_test.py   the stage 5 probe
    files/manifest.yaml          gold-trace entries for the two probe scenarios and the project's delete test
    files/tree.py                route calls, storage calls, test outcome per recording
    files/traces/{base,head}/    the two probe recordings and test_delete_api_key
    files/evidence/              step 0 logs, baseline summary and coverage, call tables, index listings,
                                 probe output without the agent, dated 2026-09-22

Nothing here is sent to the upstream project. The probe and configuration are added on top
of two of its existing commits in local worktrees.

## Reproduce the review

Needs Linux x86_64 with Docker, Python 3.12, Poetry, git, python3, and network to github.com,
PyPI and Docker Hub. About 15 minutes, most of it `poetry install`.

    git clone https://github.com/evlawler/goldtrace-examples
    cd goldtrace-examples/workflowai-second-tenant-cannot-delete-last-api-key
    ./reproduce.sh

Expected: `2 failed` on BASE with `assert 500 == 204` at the second tenant's delete, `2 passed`
on HEAD, `org_settings_api_key_id_index` listed on BASE and `unique_api_key_id` on HEAD. Then
`AGENT=0 ./reproduce.sh` for the same pass/fail with no agent.

Repositories, commits and pull request numbers are named. The people who wrote them are not.

Copyright 2026 Elizabeth Lawler. CC BY 4.0.
