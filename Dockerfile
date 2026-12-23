# API image for Render, Hugging Face Docker Spaces, or any other Docker host.
FROM python:3.11-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libreoffice-writer-nogui fonts-dejavu fonts-liberation tesseract-ocr nginx-light \
 && rm -rf /var/lib/apt/lists/*

# Spaces run containers as uid 1000.
RUN useradd --create-home --uid 1000 user
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Bake the embedding model in, so nothing is downloaded at runtime. Chroma checks its hash.
ENV EMBED_MODEL_DIR=/opt/embed-model
COPY backend/__init__.py backend/config.py backend/embedder.py backend/
RUN python -c "from backend.embedder import Embedder; Embedder().embed('test')" \
 && rm "$EMBED_MODEL_DIR/onnx.tar.gz" \
 && chmod -R a+rX "$EMBED_MODEL_DIR"

COPY backend/ backend/
COPY data/embeddings/ data/embeddings/
COPY mock/ mock/
COPY deploy/nginx.conf deploy/start.sh deploy/

# MALLOC_ARENA_MAX: fewer malloc pools, so threads leave less unused memory behind.
ENV APP_ENV=production \
    OUTPUTS_DIR=/tmp/outputs \
    HOME=/tmp \
    MALLOC_ARENA_MAX=2 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER user
# Fail the build, not the first request, if the app user cannot search the library.
RUN python -c "from backend.retriever import retrieve; assert retrieve('employee stress')"
# Render sets PORT. Everywhere else it is 7860.
EXPOSE 7860
HEALTHCHECK --start-period=120s --timeout=15s CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', 7860), timeout=10)"
CMD ["sh", "deploy/start.sh"]
