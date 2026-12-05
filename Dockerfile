# syntax=docker/dockerfile:1
FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    GROUNDED_CORPUS=/app/demo-corpus

WORKDIR /app

RUN pip install uv

COPY pyproject.toml README.md ./
COPY src ./src
COPY demo-corpus ./demo-corpus
COPY eval/corpus ./eval/corpus

# Install the serving extra and pre-fetch the embedding model so the
# container runs offline after build.
RUN uv pip install --system ".[serve]" \
 && python -c "from fastembed import TextEmbedding; m = TextEmbedding('BAAI/bge-small-en-v1.5'); list(m.embed(['warmup']))"

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/healthz', timeout=3)"

CMD ["grounded-serve", "--host", "0.0.0.0"]
