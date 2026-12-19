"""Periodic cleanup of completed projects according to the local retention setting."""

import threading

from . import store

_WAKE = threading.Event()
_STOP = threading.Event()
_THREAD = None


def _work():
    while not _STOP.is_set():
        _WAKE.clear()
        try:
            store.cleanup_expired()
        except Exception as error:
            print(f"Storage cleanup failed: {error}")
        _WAKE.wait(3600)


def start():
    global _THREAD
    if _THREAD is None or not _THREAD.is_alive():
        _STOP.clear()
        _THREAD = threading.Thread(target=_work, daemon=True)
        _THREAD.start()


def wake():
    _WAKE.set()


def stop():
    _STOP.set()
    _WAKE.set()
