"""ASGI package entry point for ``uvicorn server:app``."""

from .app import app

__all__ = ["app"]
