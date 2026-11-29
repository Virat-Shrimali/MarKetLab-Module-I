"""Vercel entrypoint for the MarketLab API.

Vercel loads its entrypoint by file path and installs dependencies from ``uv.lock`` without
installing this project, so neither ``server/__init__.py`` nor an installed ``marketlab_core`` can be
relied on. This file puts the repository root (for ``server``) and ``src/`` (for ``marketlab_core``)
on ``sys.path`` before importing the app.
Local runs and tests do not use this file (pytest sets ``pythonpath = ["src", "."]``).
"""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
for _path in (_ROOT, _ROOT / "src"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from server.main import app  # noqa: E402  (must follow the sys.path change)

__all__ = ["app"]
