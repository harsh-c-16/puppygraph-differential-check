"""Wait for PuppyGraph to be ready, then upload schema.json through its REST API
(the same thing as "Upload Schema" in the web UI at http://localhost:8081).

Usage:  python upload_schema.py
"""
import base64
import json
import time
import urllib.error
import urllib.request

URL = "http://localhost:8081"
AUTH = "Basic " + base64.b64encode(b"puppygraph:puppygraph123").decode()


def ready():
    # GET /readyz returns 200 once PuppyGraph can accept a schema.
    try:
        return urllib.request.urlopen(URL + "/readyz", timeout=5).status == 200
    except (urllib.error.URLError, OSError):
        return False


def main():
    for _ in range(90):                      # up to ~7.5 minutes
        if ready():
            break
        time.sleep(5)
    else:
        raise SystemExit("PuppyGraph did not become ready. Check: docker logs puppygraph")

    req = urllib.request.Request(
        URL + "/schema", data=open("schema.json", "rb").read(), method="POST",
        headers={"Content-Type": "application/json", "Authorization": AUTH})
    try:
        reply = json.load(urllib.request.urlopen(req, timeout=300))
    except urllib.error.HTTPError as e:
        reply = json.loads(e.read() or b"{}")
    if not reply.get("ok", reply.get("Status") == "OK"):
        raise SystemExit(f"Schema upload failed: {json.dumps(reply)[:1000]}")
    print("schema uploaded")
    time.sleep(10)  # give the query engine a moment to load the new graph


if __name__ == "__main__":
    main()
