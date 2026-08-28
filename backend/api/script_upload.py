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

    repo = get_repo()
    project = repo.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    if project is None:
        raise HTTPException(404, "project not found")

    # Clear everything that describes the DEMO film. Leaving Aurora's
    # scenes, cast, budget, locations and constraints in place next to
    # someone else's screenplay is how the specialists ended up analysing
    # a real script against the wrong film's production data.
    for collection in (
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
    ):
        repo.clear_collection(collection, PROJECT_ID)

    project.screenplay_text = text
    project.screenplay_source_name = name
    project.screenplay_ingested = False
    project.is_demo = False
    # Placeholders until the Script Ingest agent derives the real values
    # from the screenplay itself. Deliberately not left as "Aurora".
    project.name = name.rsplit(".", 1)[0]
    project.codename = project.name.upper()
    project.genre = ""
    project.logline = ""
    project.synopsis = ""
    # Production figures belong to the demo, not to an arbitrary upload.
    project.total_budget = 0.0
    project.target_shoot_days = 0
    project.principal_photography_start = None
    repo.put(repo_mod.PROJECTS, project)

    events.emit(
        PROJECT_ID,
        EventType.PROJECT_CREATED,
        f"Screenplay uploaded: {name} ({len(text):,} characters). "
        "Demo production data cleared; the script will be broken down on the next analysis.",
        actor=AgentRole.STUDIO_DIRECTOR,
        detail={"filename": name, "characters": len(text)},
    )

    return {
        "uploaded": True,
        "filename": name,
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
