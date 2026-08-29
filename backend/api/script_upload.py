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
from persistence import repository as repo_mod
from tools.project_tools import PROJECT_ID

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
    """Loads a screenplay into the project, whatever its origin.

    Shared by the file upload and the paste endpoints so the two cannot
    drift apart: both must clear the demo film's data, or a real script
    ends up analysed against Aurora's cast and budget.
    """
    repo = get_repo()
    project = repo.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    if project is None:
        raise HTTPException(404, "project not found")

    # Mutate the project record FIRST, before touching anything
    # destructive. Ordering matters: an earlier version cleared the demo
    # collections and then raised while updating the project, which left
    # the app with no film at all and no way back. Everything that can
    # fail now happens while the data is still intact.
    project.screenplay_text = text
    project.screenplay_source_name = source_name
    project.screenplay_ingested = False
    project.is_demo = False
    # Placeholders until the Script Ingest agent derives the real values
    # from the screenplay itself. Deliberately not left as "Aurora".
    project.name = _readable_title(source_name)
    project.codename = project.name.upper()
    project.genre = ""
    project.logline = ""
    project.synopsis = ""
    # Production figures belong to the demo, not to an arbitrary upload.
    project.total_budget = 0.0
    project.target_shoot_days = 0
    project.principal_photography_start = None

    # Clearing the DEMO film's data and saving the new project record must
    # happen together or not at all. Doing them as separate writes left a
    # gutted project when the second step failed, with no way back.
    #
    # Leaving Aurora's scenes, cast, budget, locations and constraints in
    # place next to someone else's screenplay is the other failure this
    # guards against: it is how the specialists once ended up analysing a
    # real script against the wrong film's production data.
    repo.replace_collections_and_put(
        PROJECT_ID,
        (
            repo_mod.SCENES,
            repo_mod.CHARACTERS,
            repo_mod.LOCATIONS,
            repo_mod.CAST,
            repo_mod.CREW,
            repo_mod.CONSTRAINTS,
            repo_mod.RISKS,
            repo_mod.CONTINUITY,
            repo_mod.BUDGETS,
            repo_mod.SCHEDULES,
            repo_mod.RESEARCH,
            repo_mod.MEMORY,
            repo_mod.REQUIREMENTS,
        ),
        repo_mod.PROJECTS,
        project,
    )

    events.emit(
        PROJECT_ID,
        EventType.PROJECT_CREATED,
        f"Screenplay loaded: {source_name} ({len(text):,} characters). "
        "Demo production data cleared; the script will be broken down on the next analysis.",
        actor=AgentRole.STUDIO_DIRECTOR,
        detail={"filename": source_name, "characters": len(text)},
    )

    return {
        "uploaded": True,
        "filename": source_name,
        "characters": len(text),
        "preview": text[:400],
        "demo_data_cleared": True,
    }


@router.get("/status")
async def script_status() -> dict:
    project = get_repo().get(repo_mod.PROJECTS, PROJECT_ID, Project)
    text = project.screenplay_text if project else ""
    return {
        "has_screenplay": bool(text),
        "characters": len(text),
        "preview": text[:400],
        "source_name": project.screenplay_source_name if project else "",
        "is_demo": project.is_demo if project else True,
    }


@router.delete("/")
async def clear_script() -> dict:
    """Reverts to the bundled demo film.

    A full reseed, not just clearing the text: the upload wiped Aurora's
    scenes, cast, budget and constraints, so they have to come back or
    the app would be left with no film at all.
    """
    from persistence.seed_aurora import seed

    repo = get_repo()
    seed(repo, force=True)
    events.emit(
        PROJECT_ID,
        EventType.PROJECT_CREATED,
        "Reverted to the bundled Project Aurora demo.",
        actor=AgentRole.STUDIO_DIRECTOR,
    )
    return {"cleared": True, "restored": "Project Aurora"}
