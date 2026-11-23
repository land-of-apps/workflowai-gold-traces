# Starts the API with the component-test environment (real Mongo/ClickHouse/Azurite) and answers one request.
import os, re, sys, ast, time, threading, urllib.request
src = open("api/tests/component/conftest.py").read()
m = re.search(r"patch\.dict\(\s*os\.environ,\s*(\{.*?\n\s*\}),", src, re.S)
env_src = m.group(1)
ns = {"MONGO_TEST_CONNECTION_STRING": "mongodb://admin:admin@localhost:27017/workflowai_int_test",
      "CLICKHOUSE_TEST_CONNECTION_STRING": "clickhouse://default:admin@localhost:8123/db_test"}
env = eval(env_src, ns)
os.environ.update(env)
os.environ["JOBS_BROKER_URL"] = "memory://"
import uvicorn
from api.main import app
cfg = uvicorn.Config(app, host="127.0.0.1", port=8765, log_level="warning")
server = uvicorn.Server(cfg)
t = threading.Thread(target=server.run, daemon=True); t.start()
for _ in range(60):
    try:
        r = urllib.request.urlopen("http://127.0.0.1:8765/openapi.json"); break
    except Exception: time.sleep(1)
print("GET /openapi.json", r.status)
req = urllib.request.Request("http://127.0.0.1:8765/chiefofstaff.ai/api/keys", headers={"Authorization": "Bearer " + re.search(r'_TEST_JWT = "([^"]+)"', src).group(1)})
r = urllib.request.urlopen(req); print("GET /chiefofstaff.ai/api/keys", r.status, r.read()[:120])
server.should_exit = True; t.join(5)
