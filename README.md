# workflowai gold trace examples

AppMap gold trace review cases for workflowai: each case folder holds the setup files Devin wrote (appmap.yml, the gold trace manifest, focused tests, setup scripts), the recordings, the review, and a `reproduce.sh` that rebuilds it.

How every case is built is in [PROTOCOL.md](PROTOCOL.md). Folder layout is the same as the original `evlawler/goldtrace-examples` repository, so relative paths in the scripts still work.

## Cases

- [`controls/workflowai-run-search-count-spans-tenants`](controls/workflowai-run-search-count-spans-tenants) — from `main`
- [`controls/workflowai-search-fields-offered-but-refused`](controls/workflowai-search-fields-offered-but-refused) — from `main`
- [`controls/workflowai-second-tenant-cannot-delete-last-api-key`](controls/workflowai-second-tenant-cannot-delete-last-api-key) — from `main`

Copied from `evlawler/goldtrace-examples` on 2026-11-23. That repository is unchanged and still holds the full history and Devin's original branches.
