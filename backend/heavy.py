# heavy.py — Run memory-hungry programs (LibreOffice, file parsing) one at a time.
#
# The API shares 512 MB with them. If memory still runs out, the kernel should
# stop the child and not the API, so children volunteer to be killed first.

import os
import signal
import subprocess
import threading

_slot = threading.Lock()
_SHELL = '{ echo 1000 > /proc/self/oom_score_adj; } 2>/dev/null; exec nice -n 10 "$@"'


class Busy(Exception):
    """Another heavy program kept the slot for too long."""


class Killed(Exception):
    """The program was killed from outside, which in practice means out of memory."""


def run(command: list[str], timeout: float, wait: float = -1, keep_env: tuple[str, ...] = (),
        extra_env: dict[str, str] | None = None, cwd: str | None = None) -> bytes:
    """Run the command and return its output. Raises Busy, Killed or subprocess.TimeoutExpired."""
    if not _slot.acquire(timeout=wait):
        raise Busy
    try:
        process = subprocess.Popen(
            ["/bin/sh", "-c", _SHELL, "sh", *command], cwd=cwd,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True,
            # These programs read untrusted files and never need the API key, so they do not get it.
            env={k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TMPDIR", "MALLOC_ARENA_MAX", *keep_env)}
            | (extra_env or {}))
        try:
            output, _ = process.communicate(timeout=timeout)
        except BaseException:
            os.killpg(process.pid, signal.SIGKILL)  # includes grandchildren
            process.communicate()
            raise
    finally:
        _slot.release()
    if process.returncode in (-signal.SIGKILL, 128 + signal.SIGKILL):
        raise Killed
    return output
