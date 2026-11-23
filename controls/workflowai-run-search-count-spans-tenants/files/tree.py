#!/usr/bin/env python3
"""Print the search route call in a recording, the ClickHouse queries sent underneath, and the test outcome.

Record with APPMAP_DISPLAY_PARAMS=true so the query text and its parameters are in the trace.
"""
import json
import sys

ROUTES = {"search_runs"}
STORAGE = {"search_task_runs", "count_filtered_task_runs", "_search_where", "_runs", "fetch_cached_run"}

for path in sys.argv[1:]:
    data = json.load(open(path))
    meta = data["metadata"]
    print(f"== {path.split('/')[-1]}  status={meta.get('test_status')}  commit={meta['git']['commit'][:9]}")
    seen = set()
    for event in data["events"]:
        if event["event"] != "call":
            continue
        method = event.get("method_id")
        cls = event.get("defined_class", "")
        if method in ROUTES:
            key = (cls, method, event.get("lineno"))
            if key in seen:
                continue
            seen.add(key)
            print(f"{cls}.{method}")
        elif method in STORAGE and cls.endswith("ClickhouseClient"):
            print(f"    {cls.split('.')[-1]}.{method}")
        elif method == "query" and cls.endswith("ClickhouseClient"):
            params = {p["name"]: p.get("value") for p in event.get("parameters", [])}
            sql = " ".join(str(params.get("query", "")).split())
            if sql.startswith("SELECT tenant_uid"):
                sql = "SELECT <columns>" + sql[sql.index(" FROM"):]
            print(f"        query: {sql}")
            print(f"        parameters: {params.get('parameters')}  settings: {params.get('settings')}")
    failure = meta.get("test_failure")
    if failure:
        lines = failure["message"].splitlines()
        print("  test_failure:", lines[0], "|", lines[1] if len(lines) > 1 else "")
    print()
