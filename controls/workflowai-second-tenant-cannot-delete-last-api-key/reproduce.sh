#!/usr/bin/env bash
# Unattended reproduction of the WorkflowAI 548 review: two worktrees, step 0, the two-tenant probe
# under appmap-python on both sides, call tables per side. AGENT=0 runs the same probe with no agent.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
BASE=cec3b5c1688777dd44680a30178b795dd5c80bc7
HEAD=23b5db69ae1b5f14830a30ebab65bf2fb82387a0
PROBE=api/tests/component/api_keys/api_keys_two_tenants_test.py
WORK=${WORK:-$HOME/work/wai-548}
AGENT=${AGENT:-1}
PY=${PYTHON312:-$(command -v python3.12)}
OUT=$HERE/files/evidence/rerun-$(date +%F)
mkdir -p "$OUT"

"$HERE/bin/preflight.sh"

mkdir -p "$WORK"
[ -d "$WORK/repo" ] || git clone https://github.com/WorkflowAI/WorkflowAI.git "$WORK/repo"
for side in base head; do
  sha=$BASE; [ $side = head ] && sha=$HEAD
  [ -d "$WORK/wai-548-$side" ] || git -C "$WORK/repo" worktree add "$WORK/wai-548-$side" "$sha"
  cp "$HERE/files/appmap.yml" "$WORK/wai-548-$side/appmap.yml"
  cp "$HERE/files/api_keys_two_tenants_test.py" "$WORK/wai-548-$side/$PROBE"
done

# Storage the component tests expect: MongoDB 27017, ClickHouse 8123, Azurite 10000. Redis is not needed,
# the component conftest sets JOBS_BROKER_URL=memory://.
(cd "$WORK/wai-548-head" && docker compose up -d mongo clickhouse azurite)

for side in base head; do
  cd "$WORK/wai-548-$side"
  poetry env use "$PY" >/dev/null
  poetry install --no-interaction 2>&1 | tail -n 3 | tee "$OUT/install-$side.txt"
  [ $AGENT = 0 ] || poetry run pip install -q 'appmap>=3.0.1,<4'

  # Step 0, before any recording: the project's own component tests for this area, then the app answers a request.
  poetry run pytest api/tests/component/api_keys/api_keys_test.py -q -p no:warnings 2>&1 | tail -n 1 | tee "$OUT/step0-tests-$side.txt"
  PYTHONPATH=api poetry run python "$HERE/bin/serve-once.py" 2>&1 | grep '^GET' | tee "$OUT/step0-server-start-$side.txt"

  if [ $AGENT = 0 ]; then
    poetry run pytest "$PROBE" -q -p no:warnings 2>&1 | tee "$OUT/no-agent-control-$side.log" | tail -n 1
    [ ! -d tmp/appmap ] || [ -z "$(ls -A tmp/appmap 2>/dev/null)" ] || echo "note: tmp/appmap holds recordings from an earlier agent run"
  else
    rm -rf tmp/appmap
    poetry run appmap-python pytest "$PROBE" -q -p no:warnings 2>&1 | tee "$OUT/probe-$side.log" | tail -n 1
    mkdir -p "$OUT/traces/$side"; cp tmp/appmap/pytest/*.appmap.json "$OUT/traces/$side/"
    python3 "$HERE/files/tree.py" "$OUT/traces/$side"/*.appmap.json | tee "$OUT/$side-trees.txt"
  fi
  poetry run python - <<'EOF' | tee "$OUT/org-settings-api-key-indexes-$side.txt"
import pymongo
c = pymongo.MongoClient("mongodb://admin:admin@localhost:27017")
for ix in c["workflowai_int_test"]["org_settings"].list_indexes():
    if "api_key" in ix["name"]:
        print(ix["name"], ix.get("unique"), dict(ix.get("partialFilterExpression", {})))
EOF
done

echo "done: evidence in $OUT. Expected: BASE '2 failed' (500 on the second tenant's DELETE), HEAD '2 passed'."
