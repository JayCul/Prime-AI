"""Screenplay upload: the real entry point for a user's own film.

Accepts .txt/.fountain directly and .pdf via text extraction. The
extracted text is stored on the Project, and the Creative Agent reads it
through the get_screenplay_text tool.

Deliberately strict about failure: a PDF that yields no extractable text
(scanned pages, image-only exports) is rejected with a clear explanation
rather than accepted as an empty screenplay that would make every
downstream agent quietly analyse nothing.
"""

from __future__ import annotations

import asyncio
import io

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

from api.deps import get_repo
from domain.enums import AgentRole, EventType
from domain.models import Project
from orchestration import events
from persistence import active_project, repository as repo_mod
from persistence.active_project import current_project_id
from persistence.agent_roster import seed_agents

router = APIRouter(prefix="/api/script", tags=["script"])

MAX_BYTES = 8 * 1024 * 1024  # a feature screenplay is far smaller than this
TEXT_SUFFIXES = (".txt", ".fountain", ".md")
# Below this, an "extracted" PDF is almost certainly image-only.
MIN_USABLE_CHARS = 400


def _extract_pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages).strip()


class PastedScript(BaseModel):
    text: str
    title: str = "Pasted screenplay"


@router.post("/paste")
async def paste_script(body: PastedScript) -> dict:
    """Accepts a screenplay pasted directly, as an alternative to
    uploading a file. Same validation and the same downstream path."""
    text = (body.text or "").strip()
    if not text:
        raise HTTPException(400, "No text was provided.")
    if len(text) > MAX_BYTES:
        raise HTTPException(413, "That screenplay is too large to paste; upload it as a file.")
    if len(text) < MIN_USABLE_CHARS:
        raise HTTPException(
            422,
            f"That looks too short to analyse ({len(text)} characters). "
            f"Paste at least {MIN_USABLE_CHARS} characters of screenplay.",
        )

    name = (body.title or "Pasted screenplay").strip() or "Pasted screenplay"
    return _apply_screenplay(text, name)


@router.post("/upload")
async def upload_script(file: UploadFile = File(...)) -> dict:
    data = await file.read()
    if not data:
        raise HTTPException(400, "The uploaded file is empty.")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"File is larger than {MAX_BYTES // (1024 * 1024)}MB.")

    name = (file.filename or "screenplay").strip()
    lower = name.lower()

    if lower.endswith(".pdf"):
        try:
            # PDF text extraction is synchronous CPU work. Running it
            # inline in this async endpoint blocks the event loop and
            # stalls everything else, including the SSE stream - observed
            # in testing as an adjacent request failing to connect at all.
            text = await asyncio.to_thread(_extract_pdf_text, data)
        except Exception as exc:
            raise HTTPException(400, f"Could not read that PDF: {exc}")
        if len(text) < MIN_USABLE_CHARS:
            raise HTTPException(
                422,
                "That PDF contains almost no extractable text, so it is probably a scan "
                "or image-only export. Please upload a text-based PDF or a .txt file.",
            )
    elif lower.endswith(TEXT_SUFFIXES):
        try:
            text = data.decode("utf-8", errors="replace").strip()
        except Exception as exc:
            raise HTTPException(400, f"Could not decode that file: {exc}")
    else:
        raise HTTPException(
            415, "Unsupported file type. Upload a .pdf, .txt, .fountain or .md screenplay."
        )

    if len(text) < MIN_USABLE_CHARS:
        raise HTTPException(422, "That screenplay looks too short to analyse.")

    return _apply_screenplay(text, name)


def _readable_title(source_name: str) -> str:
    """Turns a filename into something presentable for the header.

    "the-last-signal.txt" -> "The Last Signal"

    This is only a PLACEHOLDER. The Script Ingest agent derives the real
    title from the screenplay's own text during the next analysis and
    overwrites it. Showing a raw uppercased filename in the meantime made
    the header look like a bug.
    """
    stem = source_name.rsplit(".", 1)[0] if "." in source_name else source_name
    cleaned = stem.replace("-", " ").replace("_", " ").strip()
    if not cleaned:
        return source_name
    # Preserve deliberate capitalisation; only title-case all-lower input.
    return cleaned.title() if cleaned.islower() else cleaned


def _apply_screenplay(text: str, source_name: str) -> dict:
    """Loads a screenplay as a NEW film and makes it the active one.

    This used to overwrite the single hardcoded project and delete its
    scenes, characters, locations, budget and schedule. Analysing a second
    screenplay therefore destroyed the first, and there was no way back to
    it: the analysis history still listed the run, but the film behind it
    was gone.

    Creating a project per screenplay removes that whole class of problem.
    The old isolation concern is handled by construction rather than by
    clearing: a new project starts empty, so an uploaded script cannot be
    analysed against another film's cast and budget because that data was
    never in its scope to begin with.

    Shared by the file upload and paste endpoints so the two cannot drift.
    """
    repo = get_repo()

    from api import visitor

    title = _readable_title(source_name)
    project = Project(
        # Owned by whoever uploaded it, so the hosted demo can be used by
        # several people at once without them seeing each other's films.
        owner_id=visitor.current(),
        name=title,
        codename=title.upper(),
        screenplay_text=text,
        screenplay_source_name=source_name,
        screenplay_ingested=False,
        is_demo=False,
        # An uploaded screenplay comes with no approved budget, no shoot
        # length and no start date. Inventing any of them would be the
        # application asserting something nobody told it.
        total_budget=0.0,
        target_shoot_days=0,
        principal_photography_start=None,
    )
    repo.put(repo_mod.PROJECTS, project)

    # Every project needs its own agent roster. Agent ids were previously
    # "agent_<role>" with no project in them, so a second project's agents
    # would have collided with the first project's rows and overwritten
    # their status and task counts.
    seed_agents(repo, project.id)

    active_project.set_current_project_id(project.id)

    events.emit(
        project.id,
        EventType.PROJECT_CREATED,
        f"Screenplay loaded as a new project: {source_name} ({len(text):,} characters). "
        "It will be broken down on the next analysis.",
        actor=AgentRole.STUDIO_DIRECTOR,
        detail={"filename": source_name, "characters": len(text), "project_id": project.id},
    )

    return {
        "uploaded": True,
        "filename": source_name,
        "characters": len(text),
        "preview": text[:400],
        "project_id": project.id,
        "project_name": project.name,
    }


@router.get("/status")
async def script_status() -> dict:
    project = get_repo().get(repo_mod.PROJECTS, current_project_id(), Project)
    text = project.screenplay_text if project else ""
    return {
        "has_screenplay": bool(text),
        "characters": len(text),
        "preview": text[:400],
        "source_name": project.screenplay_source_name if project else "",
        "is_demo": project.is_demo if project else True,
    }


@router.delete("")
async def clear_script() -> dict:
    """Puts the studio back on the bundled demo film.

    Two bugs lived here, and either one alone was enough to make the
    Remove button do nothing.

    The path was registered as "/" under a "/api/script" prefix, so the
    real route was "/api/script/" while the frontend called
    "/api/script". FastAPI answered with a 307 to the slashed form, and a
    browser will not follow a redirect on a CORS preflight, so the
    request never arrived.

    The body was also left behind by the move to one project per
    screenplay. It reseeded Aurora, which was right when an upload
    overwrote the single project and destroyed its data. Now an upload
    creates its OWN project, so reseeding the demo does nothing to the
    film actually in focus: the screenplay stayed loaded and the button
    appeared dead even when the request did arrive.

    Removing now means "stop working on this upload and go back to the
    demo". The uploaded project is NOT deleted - it stays in the project
    switcher with its analyses intact, because destroying someone's work
    is not what a button labelled Remove should do.
    """
    import config
    from persistence import active_project
    from persistence.seed_aurora import seed

    repo = get_repo()
    project = repo.get(repo_mod.PROJECTS, current_project_id(), Project)

    # Ensure the demo exists to go back to, without disturbing it if it
    # is already there.
    seed(repo)
    active_project.clear()

    events.emit(
        config.PROJECT_ID,
        EventType.PROJECT_CREATED,
        f"Switched back to the bundled Project Aurora demo"
        + (f", leaving '{project.name}' in the project list." if project and not project.is_demo else "."),
        actor=AgentRole.STUDIO_DIRECTOR,
    )
    return {
        "cleared": True,
        "restored": "Project Aurora",
        "kept_project": None if not project or project.is_demo else project.id,
    }
