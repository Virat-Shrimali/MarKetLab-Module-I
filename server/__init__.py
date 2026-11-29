"""Server package for the MarketLab API."""

import sys
from pathlib import Path

# Vercel imports server from the repository root, so add the src-layout core package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
