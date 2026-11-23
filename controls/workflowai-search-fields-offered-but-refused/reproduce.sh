#!/usr/bin/env bash
# Unattended reproduction of the WorkflowAI 585 review: two worktrees, step 0, the unusual-metadata-key search probe
# under appmap-python on both sides, call tables per side. AGENT=0 runs the same probe with no agent.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
BASE=9c649a266a72efaea12e507922e1f14a85f0628e
HEAD=0ab1d782246e1556fa34d6038b8579e28b8819ee
PROBE=api/tests/component/search/search_runs_unusual_metadata_keys_test.py
WORK=${WORK:-$HOME/work/wai-585}
AGENT=${AGENT:-1}
PY=${PYTHON312:-$(command -v python3.12)}
OUT=$HERE/files/evidence/rerun-$(date +%F)
mkdir -p "$OUT"

"$HERE/bin/preflight.sh"

mkdir -p "$WORK"
[ -d "$WORK/repo" ] || git clone https://github.com/WorkflowAI/WorkflowAI.git "$WORK/repo"
for side in base head; do
  sha=$BASE; [ $side = head ] && sha=$HEAD
  [ -d "$WORK/wai-585-$side" ] || git -C "$WORK/repo" worktree add "$WORK/wai-585-$side" "$sha"
  cp "$HERE/files/appmap.yml" "$WORK/wai-585-$side/appmap.yml"
  cp "$HERE/files/search_runs_unusual_metadata_keys_test.py" "$WORK/wai-585-$side/$PROBE"
done

# Storage the component tests expect: MongoDB 27017, ClickHouse 8123, Azurite 10000. Redis is not needed,
# the component conftest sets JOBS_BROKER_URL=memory://.
(cd "$WORK/wai-585-head" && docker compose up -d mongo clickhouse azurite)

for side in base head; do
  cd "$WORK/wai-585-$side"
  poetry env use "$PY" >/dev/null
  poetry install --no-interaction 2>&1 | tail -n 3 | tee "$OUT/install-$side.txt"
  [ $AGENT = 0 ] || poetry run pip install -q 'appmap>=3.0.1,<4'

  # Step 0, before any recording: the project's own component tests for this area, then the app answers a request.
  poetry run pytest api/tests/component/search/search_runs_v1_test.py -q -p no:warnings 2>&1 | tail -n 1 | tee "$OUT/step0-tests-$side.txt"
  PYTHONPATH=api poetry run python "$HERE/bin/serve-once.py" 2>&1 | grep '^GET' | tee "$OUT/step0-server-start-$side.txt"

  if [ $AGENT = 0 ]; then
    poetry run pytest "$PROBE" -q -p no:warnings 2>&1 | tee "$OUT/no-agent-control-$side.log" | tail -n 1
    [ ! -d tmp/appmap ] || [ -z "$(ls -A tmp/appmap 2>/dev/null)" ] || echo "note: tmp/appmap holds recordings from an earlier agent run"
  else
    rm -rf tmp/appmap
    APPMAP_DISPLAY_PARAMS=true poetry run appmap-python pytest "$PROBE" "api/tests/component/search/search_runs_v1_test.py::test_return_all_runs" "api/tests/component/search/search_runs_v1_test.py::test_search_fields_suggestions" -q -p no:warnings 2>&1 | tee "$OUT/probe-$side.log" | tail -n 1
    mkdir -p "$OUT/traces/$side"; cp tmp/appmap/pytest/*.appmap.json "$OUT/traces/$side/"
    python3 "$HERE/files/tree.py" "$OUT/traces/$side"/*.appmap.json | tee "$OUT/$side-trees.txt"
  fi
done

echo "done: evidence in $OUT. Expected: BASE '4 failed' (each offered key is refused with 400), HEAD '7 passed'."
