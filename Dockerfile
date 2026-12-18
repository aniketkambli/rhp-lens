FROM node:24-slim AS web
WORKDIR /web
COPY rhp-lens/web/package.json rhp-lens/web/package-lock.json ./
RUN npm ci
COPY rhp-lens/web/ ./
RUN npm run build

FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /srv/app
# llm-lens SDK is a path dependency (../llm-lens/sdk); the build context provides it at /srv/llm-lens/sdk
COPY llm-lens/sdk /srv/llm-lens/sdk
COPY rhp-lens/pyproject.toml rhp-lens/uv.lock ./
RUN uv sync --frozen --no-dev
COPY rhp-lens/rhplens ./rhplens
COPY rhp-lens/evals ./evals
COPY --from=web /web/dist ./web/dist
ENV PATH="/srv/app/.venv/bin:$PATH" HF_HOME=/srv/cache FASTEMBED_CACHE_PATH=/srv/cache
# download the embedding and rerank models at build time so the container starts offline
RUN mkdir -p /srv/cache && python -c "from rhplens.embed import _embedder, _reranker; _embedder(); _reranker()" && chown -R nobody /srv/cache
USER nobody
EXPOSE 8200
CMD ["uvicorn", "rhplens.api:app", "--host", "0.0.0.0", "--port", "8200", "--proxy-headers", "--forwarded-allow-ips=*"]
