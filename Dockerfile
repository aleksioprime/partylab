FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PARTYLAB_DATA=/var/lib/partylab/live
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=secret,id=pip_config,target=/etc/pip.conf \
    pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 partylab \
    && useradd --uid 10001 --gid partylab --no-create-home partylab \
    && install -d -o partylab -g partylab -m 0750 /var/lib/partylab
COPY backend/ backend/
COPY --from=frontend /build/dist frontend/dist/
USER partylab
EXPOSE 8317
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8317/healthz', timeout=3).close()"]
CMD ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8317", "--no-access-log"]
