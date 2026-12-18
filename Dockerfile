# Global Awareness: the website (API + pages) in one small image. Build from the repository root:  docker build -t global-awareness .
# NOT built or run during development (the workspace had no Docker daemon): read docs/DEPLOYMENT.md before relying on it.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

# A user with no login shell and no home: the process cannot write anywhere but /tmp.
RUN useradd --system --uid 10001 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin ga

WORKDIR /srv/app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

COPY backend/alembic.ini backend/alembic.ini
COPY backend/migrations backend/migrations
COPY backend/app backend/app
COPY frontend frontend
COPY data data

USER ga
WORKDIR /srv/app/backend
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

# check-config refuses to start with an unsafe production setup (see docs/DEPLOYMENT.md). One worker: the rate limits are kept in memory.
# GA_TRUSTED_PROXY is the address of the reverse proxy; only it may say who the visitor really is (X-Forwarded-For).
CMD ["sh", "-c", "python -m app.cli check-config && exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips \"${GA_TRUSTED_PROXY:-127.0.0.1}\" --no-server-header"]
