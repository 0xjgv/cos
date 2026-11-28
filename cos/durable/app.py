import asyncio
import sys
import time

import restate

from ..bin import ingress
from .owner import owner
from .ledger import ledger, ledger_dirs
from .poller import branch, poller, pr

REGISTER_S = 60

app = restate.app([pr, branch, poller, ledger, owner])


def serve(port):
    return asyncio.run(_serve(port))


async def _serve(port):
    uri = ingress.endpoint(port)
    server = asyncio.create_task(restate.serve(app, host="127.0.0.1", port=port))
    deadline = time.monotonic() + REGISTER_S
    while True:
        await asyncio.sleep(0.5)
        if server.done():
            return await server
        try:
            await asyncio.to_thread(ingress.register, uri)
            break
        except ingress.Error as e:
            if time.monotonic() > deadline:
                print(f"cos durable serve: {e}", file=sys.stderr)
                server.cancel()
                return 1
    print(f"registered {uri}", flush=True)
    try:
        rows = await asyncio.to_thread(ingress.query,
                                       "SELECT DISTINCT service_key FROM state WHERE service_name = 'Poller'")
    except ingress.Error as e:
        print(f"cos durable serve: Poller.start: {e}", file=sys.stderr, flush=True)
        rows = []
    for row in rows:
        try:
            await asyncio.to_thread(ingress.send, "Poller", row["service_key"], "start")
        except ingress.Error as e:
            print(f"cos durable serve: Poller.start: {e}", file=sys.stderr, flush=True)
    for folder in ledger_dirs():
        try:
            await asyncio.to_thread(ingress.start_ledger, folder)
        except ingress.Error as e:
            print(f"cos durable serve: Ledger.start: {e}", file=sys.stderr, flush=True)
    await server
    return 0
