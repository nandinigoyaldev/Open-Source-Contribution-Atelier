# ├─────────────────────────────────────────────────────┤
# │  Stage 1 — Builder (Compile wheel packages)         │
# ├─────────────────────────────────────────────────────┤
FROM python:3.11-slim AS builder

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    g++ \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-prod.txt ./
RUN pip wheel --no-cache-dir --wheel-dir=/wheels -r requirements.txt

# ├─────────────────────────────────────────────────────┤
# │  Stage 2 — Base Runtime (Minimal slim image)        │
# ├─────────────────────────────────────────────────────┤
FROM python:3.11-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir /wheels/* && rm -rf /wheels

# Unprivileged user for the dev and production stages. docker-compose.yml passes
# APP_UID / APP_GID so a bind-mounted source tree stays writable on Linux.
ARG APP_UID=1001
ARG APP_GID=1001

# --non-unique: a host group id (20 on macOS) can already exist in the image.
RUN test "$APP_UID" -ne 0 && test "$APP_GID" -ne 0 \
    && groupadd --non-unique --gid "$APP_GID" appgroup \
    && useradd --non-unique --uid "$APP_UID" --gid appgroup --shell /bin/bash --create-home appuser \
    && mkdir -p media staticfiles quarantine backups archives export_files \
    && chown -R appuser:appgroup /app

# ├─────────────────────────────────────────────────────┤
# │  Stage 3 — Development                              │
# ├─────────────────────────────────────────────────────┤
FROM base AS dev

COPY --chown=appuser:appgroup manage.py ./
COPY --chown=appuser:appgroup config/ ./config/
COPY --chown=appuser:appgroup apps/ ./apps/
COPY --chown=appuser:appgroup schemas/ ./schemas/
COPY --chown=appuser:appgroup plugins/ ./plugins/
COPY --chown=appuser:appgroup data/ ./data/

EXPOSE 8000
USER appuser

CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]

# ├─────────────────────────────────────────────────────┤
# │  Stage 4 — Production                               │
# ├─────────────────────────────────────────────────────┤
FROM base AS production

COPY --chown=appuser:appgroup manage.py ./
COPY --chown=appuser:appgroup config/ ./config/
COPY --chown=appuser:appgroup apps/ ./apps/
COPY --chown=appuser:appgroup schemas/ ./schemas/
COPY --chown=appuser:appgroup plugins/ ./plugins/
COPY --chown=appuser:appgroup data/ ./data/

# Render scans port 10000 by default and honours the PORT env var when set.
# Default to 10000 here (not 8000) so the container is reachable even when the
# platform does not inject PORT; an explicit PORT always wins.
ENV PORT=10000
EXPOSE 10000
USER appuser

CMD ["sh", "-c", "echo '[startup] applying database migrations' && python manage.py migrate --noinput && echo '[startup] seeding lessons' && python manage.py seed_lessons && echo \"[startup] starting Daphne on 0.0.0.0:${PORT:-10000}\" && exec daphne -b 0.0.0.0 -p \"${PORT:-10000}\" --proxy-headers config.asgi:application"]
