FROM ghcr.io/astral-sh/uv:0.13.12 AS uv
FROM python:3.13.18-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN chown 1000:1000 /app
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_CACHE_DIR=/tmp/uv-cache
COPY --from=uv /uv /bin/uv
COPY --chown=1000:1000 pyproject.toml uv.lock .python-version ./
USER 1000:1000
RUN uv sync --locked --no-dev --no-install-project --no-cache
COPY --chown=1000:1000 src/ ./src/
RUN mkdir -p /app/monitoring/output
CMD ["uv", "run", "--no-sync", "python", "-m", "src.fastapi", "--env-file", "/dev/null"]
