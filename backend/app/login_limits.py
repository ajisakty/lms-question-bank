"""Limit wrong sign-in attempts, so passwords cannot be guessed by trying many of them (and the
slow password check cannot be used to make the server busy during an exam).

Kept in memory: a server restart clears every lock. Failures are counted per computer (IP):
- one ID number: LOGIN_MAX_FAILURES_PER_ACCOUNT wrong attempts within LOGIN_LOCK_SECONDS
- any ID numbers: LOGIN_MAX_FAILURES_PER_IP wrong attempts within LOGIN_LOCK_SECONDS
lock that computer (for that ID number / for every ID number) until the oldest of those attempts
is LOGIN_LOCK_SECONDS old. Other computers are not affected, so nobody can lock the Exam Manager
out by typing wrong passwords for the Exam Manager's ID number on a lab PC.
"""

import threading
import time
from collections import deque

from . import config

clock = time.monotonic  # replaced in tests

_lock = threading.Lock()
_failures: dict[tuple, deque[float]] = {}


def _limits(ip: str | None, id_number: str) -> list[tuple[tuple, int]]:
    return [
        (("account", ip, id_number), config.LOGIN_MAX_FAILURES_PER_ACCOUNT),
        (("ip", ip), config.LOGIN_MAX_FAILURES_PER_IP),
    ]


def _recent(key: tuple, now: float) -> deque[float]:
    """Failures of this key within the window (older ones are dropped)."""
    times = _failures.get(key, deque())
    while times and now - times[0] >= config.LOGIN_LOCK_SECONDS:
        times.popleft()
    if not times:
        _failures.pop(key, None)
    return times


def _wait(times: deque[float], limit: int, now: float) -> float:
    if len(times) < limit:
        return 0
    return times[-limit] + config.LOGIN_LOCK_SECONDS - now


def seconds_locked(ip: str | None, id_number: str) -> int:
    """How long this computer must wait before trying this ID number again (0 = not locked)."""
    with _lock:
        now = clock()
        wait = max(_wait(_recent(key, now), limit, now) for key, limit in _limits(ip, id_number))
    return max(0, int(wait + 0.999))  # round up: never say "0 seconds" while still locked


def record_failure(ip: str | None, id_number: str) -> bool:
    """Count one wrong attempt. True = this attempt started a lock."""
    with _lock:
        now = clock()
        started = False
        for key, limit in _limits(ip, id_number):
            times = _recent(key, now)
            times.append(now)
            _failures[key] = times
            started = started or len(times) == limit
    return started


def clear(ip: str | None, id_number: str) -> None:
    """Successful sign-in: forget the wrong attempts for this ID number from this computer.
    (The per-computer count stays, so trying many ID numbers is still limited.)"""
    with _lock:
        _failures.pop(("account", ip, id_number), None)


def reset() -> None:
    with _lock:
        _failures.clear()
