"""Who is asking, without making anyone sign in.

The hosted demo is a single deployment that several people open at once.
Everything except one row was already per-project, so the whole of the
sharing problem lived in a single global "which project is active"
record: one visitor uploading a screenplay silently changed what every
other visitor was looking at.

An anonymous id fixes that without authentication, which would be a lot
of machinery for a demo nobody needs an account for.

A HEADER rather than a cookie, deliberately. A cookie would have to be
sent cross-origin from Netlify to Cloud Run, which means
`credentials: "include"`, which forbids `Access-Control-Allow-Origin: *`
and forces an exact-origin CORS configuration that then breaks every
deploy preview. A header has none of those consequences.

The id identifies a workspace, not a person. It is generated in the
browser, never linked to anything about them, and carries no privileges:
knowing someone else's id would let you see the screenplay they
uploaded, so this separates people who are cooperating, not people who
are not.
"""

from __future__ import annotations

from contextvars import ContextVar

HEADER = "X-Prime-AI-Visitor"

# Shared workspace for anyone who sends no id: direct API callers, curl,
# and the health checks. It is also what the bundled demo lives in.
ANONYMOUS = "shared"

_current: ContextVar[str] = ContextVar("prime_ai_visitor", default=ANONYMOUS)


def set_current(visitor_id: str) -> None:
    _current.set(_clean(visitor_id))


def current() -> str:
    """The workspace this request, or the task it started, belongs to.

    Correct inside a background analysis as well as a request:
    asyncio.create_task copies the current context, so a run started by a
    request keeps that request's visitor for its whole life, long after
    the response has been sent.
    """
    return _current.get()


def _clean(raw: str | None) -> str:
    """Ids come from the network, and they end up in database keys.

    Restricted to a short, boring character set so a crafted header
    cannot collide with an internal key or smuggle anything strange into
    a row id.
    """
    if not raw:
        return ANONYMOUS
    kept = [c for c in raw.strip() if c.isalnum() or c in "-_"]
    cleaned = "".join(kept)[:64]
    return cleaned or ANONYMOUS


async def visitor_middleware(request, call_next):
    """Reads the id off each request and puts it on the context."""
    set_current(request.headers.get(HEADER, ""))
    return await call_next(request)
