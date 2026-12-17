# LineSathi in one image: the React app built, then served by FastAPI with the API, in demo mode.
#
#   docker build -t linesathi .
#   docker run --rm -p 7860:7860 linesathi        then open http://localhost:7860
#
# Made for Render's free web service (0.1 CPU, 512 MB): one thread per library, a longer clock for the
# solver, and the demo's plans answered from a recorded cache (backend/app/machine.py, plan_cache.py).
# Render tells the server which port to use in $PORT; without it, 7860.

# ---- Stage 1: build the frontend. Node is only needed here, so it doesn't end up in the final image.
FROM node:24-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- Stage 2: the server.
FROM python:3.13-slim

# No .pyc files in the image, and log lines appear at once instead of sitting in a buffer
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN useradd --create-home --uid 1000 user
WORKDIR /app

# Requirements first: this layer is rebuilt only when requirements.txt changes, not on every code change
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/app backend/app
COPY --from=web /web/dist frontend/dist

# The demo's database is written at run time, so it goes in a folder the app's user owns
RUN mkdir /app/data && chown user:user /app/data
USER user

ENV LINESATHI_DEMO=1 \
    LINESATHI_DB=/app/data/demo.db \
    LINESATHI_FRONTEND=/app/frontend/dist \
    LINESATHI_CPUS=1 \
    LINESATHI_SOLVER_TIME_FACTOR=5 \
    LINESATHI_PLAN_CACHE=1 \
    MALLOC_ARENA_MAX=2 \
    MALLOC_MMAP_THRESHOLD_=1048576

# Memory, for the free instance's 512 MB. The C allocator would keep a pool of memory for each of the
# server's threads (MALLOC_ARENA_MAX: two pools in all), and after the first big picture is freed it would
# start keeping big pictures in pools it never gives back (MALLOC_MMAP_THRESHOLD_: anything over 1 MB is
# always given back when freed).

EXPOSE 7860
WORKDIR /app/backend
# The shell form, so ${PORT:-7860} is filled in when the container starts
CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}
