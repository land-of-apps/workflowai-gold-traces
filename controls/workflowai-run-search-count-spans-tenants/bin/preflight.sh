#!/usr/bin/env bash
# Check every dependency by name before anything runs, so a missing tool is never read as a finding.
set -u
fail=0
need() { command -v "$1" >/dev/null 2>&1 || { echo "missing: $1"; fail=1; }; }
need git; need docker; need curl; need python3; need poetry
PY=${PYTHON312:-$(command -v python3.12 || true)}
[ -n "$PY" ] || { echo "python 3.12 required (WorkflowAI pins >=3.12,<3.13); set PYTHON312=/path/to/python3.12"; fail=1; }
docker info >/dev/null 2>&1 || { echo "docker daemon not reachable (MongoDB, ClickHouse, Azurite come from docker compose)"; fail=1; }
[ $fail = 0 ] && echo "preflight ok: $($PY --version), poetry $(poetry --version 2>/dev/null | awk '{print $3}'), docker $(docker version --format '{{.Server.Version}}' 2>/dev/null)"
exit $fail
