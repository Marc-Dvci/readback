# One image. Without a key it serves the saved runs, the case set and batch decoding with a saved reader;
# with READBACK_API_KEY in .env it also runs live decodes.
#   docker compose up demo   no keys                          http://localhost:8080
#   docker compose up app    live decodes, key from .env       http://localhost:8787

FROM node:22-bookworm-slim AS ksc
WORKDIR /ksc
COPY tools/ksc/package.json tools/ksc/package-lock.json tools/ksc/compile.mjs ./
RUN npm ci --omit=dev --no-audit --no-fund

FROM python:3.12-slim-bookworm AS app
ENV PYTHONUNBUFFERED=1 \
    APP_WEB_DIR=/app/web \
    READBACK_DATA_DIR=/app/data/runs
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ app/
COPY web/ web/
COPY cases/manifest.json cases/manifest.json
COPY cases/observed/ cases/observed/
COPY cases/files/ cases/files/
COPY runs/ runs/
# The Kaitai Struct compiler (JavaScript) checks the .ksy the agent writes.
COPY --from=ksc /usr/local/bin/node /usr/local/bin/node
COPY --from=ksc /ksc tools/ksc
RUN useradd --create-home appuser && mkdir -p /app/data/runs && chown -R appuser /app/data
USER appuser
EXPOSE 8787
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
    CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8787/api/health', timeout=4)"
CMD ["python", "-m", "uvicorn", "app.server:app", "--host", "0.0.0.0", "--port", "8787"]

FROM app AS demo
ENV READBACK_API_KEY=
