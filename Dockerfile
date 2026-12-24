# Render checks out the repository before building. Use the repository root as context.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* && useradd -m -u 1000 user
WORKDIR /app
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r /tmp/requirements.txt
COPY --chown=user backend/ /app/backend/
COPY --chown=user data/ /app/data/
COPY --chown=user *.md /app/
USER user
ENV HOME=/home/user PYTHONUNBUFFERED=1 HF_HUB_DISABLE_TELEMETRY=1 PORT=7860
WORKDIR /app/backend
RUN python -m canon.pipeline
RUN python -m canon.intelligence.data
COPY --from=web /web/dist/ /app/frontend/dist/
# Keep the full matcher at build time. Render's 512 MB worker serves its outputs.
ENV CANON_LOW_MEMORY=1 POLARS_MAX_THREADS=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MALLOC_ARENA_MAX=2
EXPOSE 7860
CMD ["sh", "-c", "exec python -m uvicorn canon.api.app:app --host 0.0.0.0 --port \"$PORT\""]
