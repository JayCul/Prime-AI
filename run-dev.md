# Running Prime AI in development

Two processes. Run each in its own terminal from the repo root.

## Backend (port 8100)

```bash
cd backend
.venv/Scripts/python.exe -m uvicorn app:app --port 8100 --reload
```

**Use `--reload`.** Without it, editing a Python file has no effect until
you restart by hand, and the symptom is confusing: the app keeps running
old code while the file on disk looks correct. This cost real debugging
time during development - a fixed API call kept failing because the
server predated the fix.

Config is read once at import (`config.py` loads `.env`), so a change to
`.env` - including adding `PARALLEL_API_KEY` - always needs a restart
even with `--reload`.

## Frontend (port 5173)

```bash
cd frontend
npm run dev
```

Vite hot-reloads on save; no restart needed.

The port is pinned with `--strictPort`. Without it Vite silently moves to
5174 when 5173 is taken, which is how two dev servers ended up running at
once: one from an earlier session on 5173 and a second on 5174, with
edits landing in one and the browser pointed at the other. A second
`npm run dev` now fails with a clear message instead.

## Checks

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
npm --prefix frontend run typecheck
```

`npm run typecheck` runs `tsc -b`. Do not substitute `tsc --noEmit`
against `tsconfig.json`: that file only holds project references, so the
command silently checks nothing and reports success on genuinely broken
code.

## Is it actually configured?

```bash
curl -s http://localhost:8100/health
```

`parallel_configured` tells you whether external research can really run.
When it is false the Research Agent reports that it could not check
rather than answering from memory, so a missing key degrades the result
honestly instead of silently faking it.
