# Finace API (FastAPI). Used by docker-compose.yml; can also run on its own.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# OCR and PDF tools for statements and receipt photos.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr poppler-utils curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt backend/requirements-optional.txt backend/
# The server has no graphics card: PyTorch's CPU build saves several GB.
RUN pip install --extra-index-url https://download.pytorch.org/whl/cpu -r backend/requirements.txt -r backend/requirements-optional.txt

COPY backend backend
COPY documents documents

RUN useradd --create-home finace && chown -R finace /app
USER finace

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=180s --retries=3 CMD curl -fs http://127.0.0.1:8000/health || exit 1
# Proxy headers are trusted only from FORWARDED_ALLOW_IPS (the website/nginx
# container in docker-compose.yml), so visitors can't fake their address.
ENV FORWARDED_ALLOW_IPS=127.0.0.1
CMD ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
