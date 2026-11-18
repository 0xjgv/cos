"""Read owner metadata under the same file lock used to acquire ownership."""

import fcntl
import json


def read_owner(lease):
    lease.seek(0)
    try:
        owner = json.load(lease)
    except ValueError:
        return {}
    return owner if isinstance(owner, dict) else {}


def write_owner(lease, owner):
    lease.seek(0)
    lease.truncate()
    json.dump(owner, lease)
    lease.flush()


def lease_status(path):
    try:
        with path.open() as lease:
            try:
                fcntl.flock(lease, fcntl.LOCK_SH | fcntl.LOCK_NB)
                running = False
            except BlockingIOError:
                running = True
            return running, read_owner(lease)
    except FileNotFoundError:
        return False, {}
