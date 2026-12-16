# LineSathi in one image: the React app built, then served by FastAPI with the API, in demo mode.
#
#   docker build -t linesathi .
#   docker run --rm -p 7860:7860 linesathi        then open http://localhost:7860
#
# Port 7860 and user 1000 are what Hugging Face Spaces expects; elsewhere they're harmless.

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
    LINESATHI_FRONTEND=/app/frontend/dist

EXPOSE 7860
WORKDIR /app/backend
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]
