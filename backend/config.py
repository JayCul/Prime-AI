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

# --- Credentials ----------------------------------------------------------


def _materialise_service_account() -> None:
    """Writes an inlined service-account key to disk for ADC to find.

    Vertex AI authenticates through Application Default Credentials. That
    is `gcloud auth application-default login` locally, but a container on
    Render has no gcloud and no browser to log in with, and the Google
    libraries only accept a FILE path via GOOGLE_APPLICATION_CREDENTIALS.

    So the deployment pastes the key JSON into GOOGLE_CREDENTIALS_JSON and
    this writes it out at import time, before anything Google-shaped
    loads. Written with owner-only permissions, outside the directory the
    app serves from, and skipped entirely when a real credentials file is
    already configured.
    """
    inline = os.environ.get("GOOGLE_CREDENTIALS_JSON", "").strip()
    if not inline or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
        return

    target = Path(os.environ.get("GOOGLE_CREDENTIALS_PATH", "/tmp/prime-ai-gcp.json"))
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(inline, encoding="utf-8")
        os.chmod(target, 0o600)
    except OSError as exc:  # pragma: no cover - depends on the host FS
        # Loud, because the alternative is every model call failing later
        # with an authentication error that says nothing about the cause.
        raise RuntimeError(
            f"Could not write service-account credentials to {target}: {exc}"
        ) from exc

    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(target)


_materialise_service_account()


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
# A Postgres DSN (Neon, Supabase, anything) switches the store to Postgres
# and makes the local SQLite path irrelevant. Set in deployment, unset
# locally so development needs no database server.
#
# Named DATABASE_URL because that is what every Postgres host, Neon
# included, calls the variable it hands you.
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

# The SQLite fallback, used only when DATABASE_URL is unset. Relative
# paths resolve inside the backend directory, which is what you want
# locally; an absolute path wins outright (pathlib discards the left
# operand) for anyone who wants the file elsewhere.
#
# This is NOT how deployment persists data. A container's filesystem is
# ephemeral, so a SQLite file there is erased by every restart; set
# DATABASE_URL instead.
DB_PATH = BACKEND_ROOT / os.environ.get("PRIME_AI_DB_PATH", "prime_ai.db")

# --- Orchestration --------------------------------------------------------
# How many specialists may run at once. Four locally, where memory is not
# scarce and the parallel fan-out is what makes a demo quick.
#
# A small container is different: each concurrent agent holds its own
# model client and conversation state, and a 512MB instance has little
# room. Set this to 1 there to trade demo speed for surviving the run.
MAX_CONCURRENCY = int(os.environ.get("PRIME_AI_MAX_CONCURRENCY", "4"))

# Hard ceiling on one analysis run. A hung agent must not be able to wedge
# the studio indefinitely.
RUN_TIMEOUT_SECONDS = float(os.environ.get("PRIME_AI_RUN_TIMEOUT_SECONDS", "420"))

# --- CORS -----------------------------------------------------------------
# Comma-separated, because a deployed frontend has more than one origin
# worth allowing: Netlify gives every branch and every deploy preview its
# own hostname. "*" is accepted and is the default, since the app sends no
# cookies or auth headers, and locking a hackathon demo to an origin
# nobody has provisioned yet fails closed for no security benefit.
FRONTEND_URL = os.environ.get("PRIME_AI_FRONTEND_URL", "http://localhost:5173")

_origins_raw = os.environ.get("PRIME_AI_ALLOWED_ORIGINS", "*").strip()
ALLOWED_ORIGINS: list[str] = (
    ["*"]
    if _origins_raw == "*"
    else [origin.strip().rstrip("/") for origin in _origins_raw.split(",") if origin.strip()]
)


def parallel_configured() -> bool:
    """Whether the Parallel integration can actually run. Callers use this
    to surface an honest 'not configured' state instead of pretending a
    research call succeeded."""
    return bool(PARALLEL_API_KEY)
