# AppMap behavioral review: WorkflowAI 548, fix MongoDB API key index to prevent duplicate key errors

    BASE   cec3b5c16   main before the change
    HEAD   23b5db69a   the merge commit of pull request 548
    scope  api/core/storage/mongo/migrations (one new migration, registered), one new storage test
    traces files/traces/{base,head}, recorded with appmap-python 3.0.1 from the component test rig
           against MongoDB 7, ClickHouse and Azurite in docker compose

## Findings

### 1. The second tenant to delete its last API key gets a 500 (latent on BASE, fixed by HEAD)

Severity: high. Any tenant that removes its only API key makes the same action fail for every
other tenant afterwards, and that includes the tenant's own attempt to rotate a key.

What the traces show (`files/traces/base/test_two_tenants_delete_their_last_api_key.appmap.json`):
tenant `chiefofstaff.ai` and tenant `notchiefofstaff.ai` each `POST /{tenant}/api/keys` (201,
`create_api_key_for_organization`, `_update_one` with `$push`). The first `DELETE` reaches
`delete_api_key_for_organization`, `_update_one` with `$pull`, 204. The second tenant's `DELETE`
reaches the same two calls and the recording stops there: no `list_api_keys` follows and the
test metadata carries `assert 500 == 204`. The project's log for the same run without the agent
names the cause (`files/evidence/no-agent-control-base-2026-09-22.log`):

    E11000 duplicate key error collection: workflowai_int_test.org_settings
    index: org_settings_api_key_id_index dup key: { api_keys.id: null }

The index on BASE (`files/evidence/org-settings-api-key-indexes-base.txt`) is
`org_settings_api_key_id_index`, unique on `api_keys.id`, partial filter `api_keys: {$exists: true}`.
An organisation whose `api_keys` array has become `[]` still matches the filter and is indexed
with the key value `null`. The first tenant to empty its array takes the `null` slot. The second
tenant's `$pull` would produce a second `null` and MongoDB refuses the update. The route wraps
it as `DuplicateValueError` and answers 500.

On HEAD the migration `FixAPIKeyIdIndexMigration` drops that index and creates `unique_api_key_id`
with the filter `api_keys.id: {$exists: true}`, so a document with an empty array is not indexed.
The same probe answers 204 for both deletes and both `GET /{tenant}/api/keys` return `[]`
(`files/traces/head/...`). The second probe scenario, the tenant creating a fresh key after
both arrays were emptied, also passes on HEAD and fails on BASE at the same second delete.

The sibling index on `api_keys.hashed_key` had already been corrected the same way in
migration `m2025_05_05_add_org_slack_and_hashed_key_indices` (filter `api_keys.hashed_key
$exists`), which is why only the `id` index still failed on BASE.

### Intended behaviour confirmed

- The migration is registered last in `MIGRATIONS` and runs on the fresh database the component
  rig builds; after it, `org_settings` carries `unique_api_key_id` and no
  `org_settings_api_key_id_index` (`files/evidence/org-settings-api-key-indexes-head.txt`).
- Single-tenant create, list and delete are unchanged: the project's `test_delete_api_key` records
  the same calls on both sides, 204 on both (`files/traces/{base,head}/test_delete_api_key.appmap.json`).
- Uniqueness of `api_keys.id` across tenants is kept: the index is still unique on HEAD.

### No unintended change

No other route, storage method or index differs between the two sides in the 12 recordings.

## Coverage

`FixAPIKeyIdIndexMigration.apply` appears in no test recording on HEAD: the component rig runs
all migrations in a session fixture before the first test is recorded. Its effect is observed
through the index listing and through the probe. `delete_api_key_for_organization` is reached by
the project's own `test_delete_api_key` on both sides, with one tenant, which is why the ordinary
compare shows no drift. The PR's own new test (`test_delete_last_api_key_duplicate`, in
`mongo_organizations_test.py`) exercises the storage layer directly; the probe here goes through
the HTTP routes so the consequence a customer sees, the 500, is on record.

## Limits of this review

- The Python agent records each `async def` as a call that returns a coroutine, so return values
  and the `DuplicateKeyError` raised inside the awaited body are not in the trace. The failure is
  read from the recording's test metadata (status, assertion) and from the project's own log of
  the same run without the agent.
- `pymongo.asynchronous.collection` was listed in `appmap.yml` but produced no events, so the
  `$push` and `$pull` operations are read from `_update_one`'s parameters and the source, not
  from a driver event.
- Rollback of the migration was not run.
