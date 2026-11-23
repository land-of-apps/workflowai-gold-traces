#!/usr/bin/env python3
"""Print the API-key route calls in a recording with the storage calls underneath and the test outcome."""
import json
import sys

WATCH = {"create_api_key", "delete_api_key", "list_api_keys", "create_api_key_for_organization",
         "delete_api_key_for_organization", "get_api_keys_for_organization", "_update_one", "_wrap_errors"}

for path in sys.argv[1:]:
    data = json.load(open(path))
    meta = data["metadata"]
    print(f"== {path.split('/')[-1]}  status={meta.get('test_status')}  commit={meta['git']['commit'][:9]}")
    seen = set()
    for event in data["events"]:
        if event["event"] != "call" or event.get("method_id") not in WATCH:
            continue
        key = (event.get("defined_class"), event["method_id"], event.get("lineno"))
        # the Python agent records each decorated coroutine once per dependency layer, keep one line each
        if event["method_id"] in ("create_api_key", "delete_api_key", "list_api_keys") and key in seen:
            continue
        seen.add(key)
        depth = 0 if event["method_id"] in ("create_api_key", "delete_api_key", "list_api_keys") else 2
        params = ", ".join(p["name"] for p in event.get("parameters", []) if p["name"] not in ("self",))
        print("  " * depth + f"{event.get('defined_class')}.{event['method_id']}({params})")
    failure = meta.get("test_failure")
    if failure:
        print("  test_failure:", failure["message"].splitlines()[0], "|", failure["message"].splitlines()[1] if len(failure["message"].splitlines()) > 1 else "")
    print()
