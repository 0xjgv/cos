"""Per-process cache of read-only executable stub scripts and fast tree copies for tests.

Symlinking each test's stub path to a cached read-only (0555) target avoids fresh-inode executable scans on macOS
when many tests in one unit create identical stubs; scripts derive their test dir from $0 / __file__ or an env var."""
import atexit
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_DIR = None
_CACHE = {}


def link(path, text):
    """Write executable text once per distinct content in this process and symlink path to it."""
    global _DIR
    if text not in _CACHE:
        if _DIR is None:
            _DIR = Path(tempfile.mkdtemp(prefix="cos-stubs-"))
            atexit.register(shutil.rmtree, _DIR, True)
        target = _DIR / f"s{len(_CACHE)}"
        target.write_text(text)
        target.chmod(0o555)
        _CACHE[text] = target
    path = Path(path)
    path.unlink(missing_ok=True)
    path.symlink_to(_CACHE[text])


def copytree(src, dst):
    """Copy directory src to dst (which must not exist), using APFS copy-on-write clones on macOS when available."""
    dst = Path(dst)
    if sys.platform == "darwin" and not dst.exists() and not dst.is_symlink():
        if subprocess.run(["cp", "-cRp", str(src), str(dst)], stderr=subprocess.DEVNULL).returncode == 0:
            return
        if dst.is_symlink() or dst.is_file():
            dst.unlink()
        elif dst.is_dir():
            shutil.rmtree(dst)
    shutil.copytree(src, dst, symlinks=True)
