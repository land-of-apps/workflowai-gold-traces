# workflowai gold trace examples

<!-- cover:start -->
## The issues in this repository

Each issue has its own folder with its own README and `reproduce.sh`. Pick one, open its folder, and follow "Reproduce it". The pictures are drawn from the recordings in that folder.

### [WorkflowAI: the run-search count includes other tenants' runs](controls/workflowai-run-search-count-spans-tenants/)

WorkflowAI stores every customer's AI runs in one ClickHouse database and filters by tenant. On BASE, the run search returned the right rows, but the total count beside them was computed without the tenant filter, so a customer's search reported a count that included other customers' runs. PR 696 adds the tenant to the count query. **Security, data isolation, database queries.** Control case: the defect is on BASE and HEAD fixes it.

[![What goes wrong](controls/workflowai-run-search-count-spans-tenants/diagrams/issue-flow.svg)](controls/workflowai-run-search-count-spans-tenants/)

<details><summary>Show the before and after traces</summary>

**Before** (BASE `62d2dc2fa`): the rows are fetched for the tenant, then `count_filtered_task_runs` builds a WHERE clause without the tenant. The test fails.

![sequence-base](controls/workflowai-run-search-count-spans-tenants/diagrams/sequence-base.png)

**After** (HEAD `2c8981522`): the same calls; the count's WHERE clause now starts with `tenant_uid = 1`.

![sequence-head](controls/workflowai-run-search-count-spans-tenants/diagrams/sequence-head.png)

</details>

Reproduce: [controls/workflowai-run-search-count-spans-tenants/](controls/workflowai-run-search-count-spans-tenants/) (see its README).

### [WorkflowAI: the search page offers metadata keys the search refuses](controls/workflowai-search-fields-offered-but-refused/)

WorkflowAI's run search page suggests the metadata keys found on a customer's runs, such as `user-agent`. On BASE, searching by a suggested key that contains a dash, space, slash or quote was refused with '400 Invalid nested field format': the page offered fields the search could not handle. PR 585 quotes the key in the query. **Web requests, database queries, user-facing errors.** Control case: the defect is on BASE and HEAD fixes it.

[![What goes wrong](controls/workflowai-search-fields-offered-but-refused/diagrams/issue-flow.svg)](controls/workflowai-search-fields-offered-but-refused/)

<details><summary>Show the before and after traces</summary>

**Before** (BASE `9c649a266`): `to_clause` rejects the key `user-agent` with `BadRequestError`; no query runs. The test fails.

![sequence-base](controls/workflowai-search-fields-offered-but-refused/diagrams/sequence-base.png)

**After** (HEAD `0ab1d7822`): `to_clause` builds `metadata['user-agent'] = …` and the search returns the run.

![sequence-head](controls/workflowai-search-fields-offered-but-refused/diagrams/sequence-head.png)

</details>

Reproduce: [controls/workflowai-search-fields-offered-but-refused/](controls/workflowai-search-fields-offered-but-refused/) (see its README).

### [WorkflowAI: the second tenant to delete its last API key gets a 500](controls/workflowai-second-tenant-cannot-delete-last-api-key/)

WorkflowAI keeps each organisation's API keys in a list on its MongoDB document, with a unique index on key ids. That index counted an empty list as the value 'null', so once one organisation deleted its only API key, every other organisation that tried to delete its last key got a 500 error. PR 548 replaces the index. **Resiliency, database, web requests.** Control case: the defect is on BASE and HEAD fixes it.

[![What goes wrong](controls/workflowai-second-tenant-cannot-delete-last-api-key/diagrams/issue-flow.svg)](controls/workflowai-second-tenant-cannot-delete-last-api-key/)

<details><summary>Show the before and after traces</summary>

**Before** (BASE `cec3b5c16`): the first organisation's delete succeeds; the second organisation's `$pull` is refused by the unique index (duplicate null) and the request fails with 500.

![sequence-base](controls/workflowai-second-tenant-cannot-delete-last-api-key/diagrams/sequence-base.png)

**After** (HEAD `23b5db69a`): the new index ignores empty lists, so both deletes succeed.

![sequence-head](controls/workflowai-second-tenant-cannot-delete-last-api-key/diagrams/sequence-head.png)

</details>

Reproduce: [controls/workflowai-second-tenant-cannot-delete-last-api-key/](controls/workflowai-second-tenant-cannot-delete-last-api-key/) (see its README).
<!-- cover:end -->

AppMap gold trace review cases for workflowai: each case folder holds the setup files Devin wrote (appmap.yml, the gold trace manifest, focused tests, setup scripts), the recordings, the review, and a `reproduce.sh` that rebuilds it.

How every case is built is in [PROTOCOL.md](PROTOCOL.md). Folder layout is the same as the original `evlawler/goldtrace-examples` repository, so relative paths in the scripts still work.

## Cases

- [`controls/workflowai-run-search-count-spans-tenants`](controls/workflowai-run-search-count-spans-tenants) — from `main`
- [`controls/workflowai-search-fields-offered-but-refused`](controls/workflowai-search-fields-offered-but-refused) — from `main`
- [`controls/workflowai-second-tenant-cannot-delete-last-api-key`](controls/workflowai-second-tenant-cannot-delete-last-api-key) — from `main`

Copied from `evlawler/goldtrace-examples` on 2026-11-23. That repository is unchanged and still holds the full history and Devin's original branches.
