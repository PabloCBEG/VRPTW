"""Vercel entrypoint: exposes the platform's FastAPI app (backend/vrpplatform/api.py).

Vercel's FastAPI preset looks for a top-level `app` in app.py. Locally keep using
`uvicorn vrpplatform.api:app` from backend/ or Docker Compose (see README).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))

from vrpplatform.api import app  # noqa: E402,F401
