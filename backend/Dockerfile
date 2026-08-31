# Prime AI backend, for Cloud Run.
#
# A Dockerfile rather than a buildpack so the Python version and the
# start command are stated here and cannot drift: an earlier Render
# deployment silently ran a different Python than the one this code is
# tested on, because the version was specified in a way the platform
# ignored.

FROM python:3.13-slim

# Faster, quieter, and no stale .pyc layers.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first, so a code change does not reinstall them. psycopg
# ships binary wheels, so no build toolchain is needed.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Cloud Run sends SIGTERM and expects a prompt exit. The app closes its
# Postgres pool on shutdown; without that, psycopg's non-daemon worker
# threads hold the process open and the platform escalates to SIGKILL.
#
# One worker on purpose. The runner holds "is an analysis in progress" in
# process memory, so a second worker would have its own copy and could
# start a concurrent run that neither knows about.
ENV PORT=8080
CMD exec uvicorn app:app --host 0.0.0.0 --port ${PORT} --workers 1 --timeout-graceful-shutdown 20
