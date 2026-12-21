"""AI clients that are only built when first used.

The Claude and Gemini libraries are most of the server's start-up work. On the
free server, which sleeps when idle, loading them first made visitors wait, so
the server now answers first and loads them in the background (``preload``).
"""
from __future__ import annotations

import logging
import threading

logger = logging.getLogger("sanadi.ai")


class LazyClient:
    """Stands in for an SDK client and builds the real one on first use."""

    def __init__(self, build) -> None:
        self._build = build
        self._real = None
        self._lock = threading.Lock()

    def _get(self):
        with self._lock:
            if self._real is None:
                self._real = self._build()
            return self._real

    def __getattr__(self, name):
        return getattr(self._get(), name)


def preload(*clients) -> None:
    """Build the clients now, so the first AI question is not slow."""
    for client in clients:
        if isinstance(client, LazyClient):
            try:
                client._get()
            except Exception as exc:  # the first real request reports it too
                logger.warning("Could not prepare an AI client: %s", type(exc).__name__)
