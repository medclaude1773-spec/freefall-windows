"""Native Windows desktop GUI for Freefall (PySide6 + Freefall Python engine)."""

from __future__ import annotations

__all__ = ["launch"]


def launch() -> int:
    from .app import main

    return main()
