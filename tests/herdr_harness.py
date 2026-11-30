import json
import socketserver
import tempfile
import threading
from pathlib import Path


class HerdrRequest(socketserver.StreamRequestHandler):
    def handle(self):
        for line in self.rfile:
            request = json.loads(line)
            self.server.requests.append(request)
            result = self.server.results.get(request["method"])
            response = {"jsonrpc": "2.0", "id": request["id"]}
            if result is None:
                response["error"] = {"data": {"kind": "not_found"}}
            else:
                response["result"] = result
            self.wfile.write(json.dumps(response).encode() + b"\n")


def herdr_server(test, endpoint=None):
    """(socket, server): a stub core at endpoint, else in a private directory, for the test's lifetime."""
    if endpoint is None:
        folder = tempfile.TemporaryDirectory(prefix="cos-hc.")
        test.addCleanup(folder.cleanup)
        endpoint = Path(folder.name) / "hc.sock"
    else:
        test.addCleanup(Path(endpoint).unlink, missing_ok=True)
    server = socketserver.ThreadingUnixStreamServer(str(endpoint), HerdrRequest)
    server.results = {"terminal.list": {"terminals": []}}
    server.requests = []
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    return str(endpoint), server
