"""Backward-compatible alias for the renamed Gura Loop runtime.

Prefer importing from ``gura_loop``. This package remains so older local
commands and receipts that reference ``gura_codex_loop`` do not break abruptly.
"""

from __future__ import annotations

from importlib import import_module

_pkg = import_module("gura_loop")
__path__ = list(_pkg.__path__)  # type: ignore[attr-defined]
__all__ = getattr(_pkg, "__all__", [])

