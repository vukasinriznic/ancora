# Backend image for Ancora (FastAPI). Built and run by docker-compose at the repo root.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Non-root runtime user.
RUN useradd --create-home --uid 1000 appuser

WORKDIR /app

# Install dependencies first for better layer caching.
# Normal TLS verification here — no --trusted-host (that was only a local workaround).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Application code (owned by the non-root user).
COPY --chown=appuser:appuser app ./app

USER appuser

EXPOSE 8000

# Readiness check: the DB-touching endpoint (runs SELECT 1). python is used because the
# slim image has no curl. start-period covers first boot + create_all.
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request, sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health/db', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
