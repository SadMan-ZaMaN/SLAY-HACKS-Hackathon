"""How much of the computer the server may use.

A free host gives a small share of one processor (Render's free instance: 0.1 CPU), but inside the
container the libraries still see every core of the real machine. OpenCV and onnxruntime then start one
thread per core, and the solver 8, all taking turns on that small share; the photo read went from 0.6 s
to over a minute. Setting LINESATHI_CPUS (the Dockerfile sets 1) makes them all use that many
threads, and LINESATHI_SOLVER_TIME_FACTOR gives the solver's clock longer. Unset, nothing changes.
See chronicle/05-concepts/details/10-deployment-concepts.md.
"""

from __future__ import annotations

import os
import threading

import cv2


# Drawing a sample photo and reading a photo each hold pictures of about 100 MB. On a server with 512 MB
# only one may run at a time, so both take this lock, and a second visitor waits a few seconds.
ONE_PICTURE = threading.Lock()


def cpus() -> int | None:
    """LINESATHI_CPUS as a whole number of at least 1, or None if it isn't set."""
    value = os.environ.get("LINESATHI_CPUS", "").strip()
    if not value:
        return None
    count = int(value)
    if count < 1:
        raise ValueError(f"LINESATHI_CPUS must be 1 or more, not {value!r}")
    return count


def solver_time_factor() -> float:
    """LINESATHI_SOLVER_TIME_FACTOR, default 1: how many times longer the solver's clock may run than on a
    laptop. A question the plan cache hasn't seen is solved live; on 0.1 CPU, 2 seconds is too little to
    find any plan, so the Dockerfile for Render gives it 5 times as long (still under the app's 45-second
    limit for three rounds)."""
    value = os.environ.get("LINESATHI_SOLVER_TIME_FACTOR", "").strip()
    factor = float(value) if value else 1.0
    if factor <= 0:
        raise ValueError(f"LINESATHI_SOLVER_TIME_FACTOR must be above 0, not {value!r}")
    return factor


def limit_threads() -> None:
    """Tell OpenCV how many threads to use. Called once when the server starts."""
    count = cpus()
    if count is not None:
        cv2.setNumThreads(count)
