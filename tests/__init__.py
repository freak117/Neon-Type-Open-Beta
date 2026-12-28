"""Regression checks, including the self-tests shipped with the desktop app."""
import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    app = str(Path(__file__).resolve().parents[1] / "app")
    if app not in sys.path:
        sys.path.insert(0, app)
