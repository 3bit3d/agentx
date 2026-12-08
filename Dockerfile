# AgentX in a container, for a VPS or a home server. See docs/deploy.md.

# 1. the web interface
FROM node:22-bookworm-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 2. the server
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    AGENTX_HOST=0.0.0.0 AGENTX_PORT=8787 \
    AGENTX_DATA_DIR=/data/data AGENTX_BRAINS_DIR=/data/brains \
    HOME=/data/home NPM_CONFIG_PREFIX=/data/npm-global PATH=/data/npm-global/bin:$PATH
# Node.js runs the personal Zalo bridge and the Claude Code / Codex CLIs; git and ffmpeg are used by tools
RUN apt-get update \
 && apt-get install -y --no-install-recommends nodejs npm git ca-certificates ffmpeg \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ backend/
COPY tools/ tools/
RUN cd tools/zalo-personal && npm install --omit=dev --no-audit --no-fund
COPY --from=web /src/frontend/dist frontend/dist
RUN useradd -m -u 1000 agentx && mkdir -p /data && chown -R agentx /data /app/tools
USER agentx
VOLUME /data
EXPOSE 8787
WORKDIR /app/backend
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8787/api/health')"
CMD ["python", "-m", "agentx"]
