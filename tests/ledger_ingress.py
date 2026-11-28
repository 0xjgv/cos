"""A stand-in for the orchestrator's ingress, for suites that use the ledger but do not test it: a Ledger call runs
its verb in this process against <root>/<name>, as cos/durable/ledger.py does, one call at a time. test_ledger runs
the same verbs through a real restate-server."""
import json
import re
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cos.ledger import cli  # noqa: E402
from cos.ledger.store import Store  # noqa: E402

LOCK = threading.Lock()


def answer(root, path, body):
    """The reply to a POST of body to path, or None when it is no Ledger call."""
    m = re.fullmatch(r"/restate/call/Ledger/([^/]+)/(\w+)", path)
    if not m:
        return None
    folder = Path(root) / urllib.parse.unquote(m[1])
    with LOCK:
        if m[2] == "import":
            events = Store(folder).read()[0]
            return {"data": {"ledger": folder.name, "head": len(events)}, "text": f"imported {folder.name}"}
        out = cli.run(folder, body["argv"], body["actor"])
        staged = out.pop("events", None)
        if staged and m[2] == "append":
            Store(folder).commit(staged)
    return out


def serve(test, root):
    """Start one for test, its ledgers under root; its URL, for COS_RESTATE_INGRESS."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("content-length") or 0))
            out = answer(root, self.path, json.loads(body or b"null"))
            data = json.dumps(out).encode()
            self.send_response(404 if out is None else 200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return f"http://127.0.0.1:{server.server_port}"
