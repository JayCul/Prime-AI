"""Central configuration, read once from the environment.

Kept deliberately small and boring: every other module imports from here
rather than reaching into os.environ directly, so there is exactly one
place to look when something is misconfigured.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parent

load_dotenv(dotenv_path=BACKEND_ROOT / ".env")

# --- Models ---------------------------------------------------------------
# Split by role. See docs/decisions.md: the Director does planning and
# synthesis (quality matters most), the specialists do structured
# extraction (speed matters most, and there are many of them).
DIRECTOR_MODEL = os.environ.get("PRIME_AI_DIRECTOR_MODEL", "gemini-2.5-pro")
SPECIALIST_MODEL = os.environ.get("PRIME_AI_SPECIALIST_MODEL", "gemini-2.5-flash")

# --- Partner integration --------------------------------------------------
PARALLEL_API_KEY = os.environ.get("PARALLEL_API_KEY", "")

# --- Project --------------------------------------------------------------
# Single-project demo (see docs/decisions.md). Defined ONCE here because it
# was previously declared in both seed_aurora.py and project_tools.py, and
# two sources of truth for an identifier is a silent-breakage waiting to
# happen.
PROJECT_ID = os.environ.get("PRIME_AI_PROJECT_ID", "aurora")

# --- Persistence ----------------------------------------------------------
DB_PATH = BACKEND_ROOT / os.environ.get("PRIME_AI_DB_PATH", "prime_ai.db")

# --- Orchestration --------------------------------------------------------
# Hard ceiling on one analysis run. A hung agent must not be able to wedge
# the studio indefinitely.
RUN_TIMEOUT_SECONDS = float(os.environ.get("PRIME_AI_RUN_TIMEOUT_SECONDS", "420"))

# --- CORS -----------------------------------------------------------------
FRONTEND_URL = os.environ.get("PRIME_AI_FRONTEND_URL", "http://localhost:5173")


def parallel_configured() -> bool:
    """Whether the Parallel integration can actually run. Callers use this
    to surface an honest 'not configured' state instead of pretending a
    research call succeeded."""
    return bool(PARALLEL_API_KEY)
