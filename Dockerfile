# API image for Hugging Face Docker Spaces (also runs on any Docker host).
FROM python:3.11-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libreoffice-writer-nogui fonts-dejavu fonts-liberation tesseract-ocr nginx-light \
 && rm -rf /var/lib/apt/lists/*

# Spaces run containers as uid 1000.
RUN useradd --create-home --uid 1000 user
WORKDIR /app

COPY requirements-base.txt requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Bake the embedding model in, so the first request does not download it.
RUN python -c "from sentence_transformers import SentenceTransformer as S; S('sentence-transformers/all-MiniLM-L6-v2').save('/opt/embed-model')" \
 && chmod -R a+rX /opt/embed-model \
 && rm -rf /root/.cache

COPY backend/ backend/
COPY data/embeddings/ data/embeddings/
COPY mock/ mock/
COPY deploy/hf-space/nginx.conf deploy/hf-space/start.sh deploy/hf-space/

ENV APP_ENV=production \
    EMBED_MODEL=/opt/embed-model \
    HF_HOME=/tmp/hf \
    HF_HUB_OFFLINE=1 \
    OUTPUTS_DIR=/tmp/outputs \
    HOME=/tmp \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER user
# Fail the build, not the first request, if the app user cannot search the library.
RUN python -c "from backend.retriever import retrieve; assert retrieve('employee stress')"
EXPOSE 7860
HEALTHCHECK --start-period=60s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:7860/health', timeout=5)"
CMD ["sh", "deploy/hf-space/start.sh"]
