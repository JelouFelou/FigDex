FROM ghcr.io/astral-sh/uv:0.12.23 AS uv
FROM python:3.13-slim
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
ENV PATH="/app/.venv/bin:$PATH" FIGDEX_DATA_DIR=/data
RUN groupadd --gid 10001 figdex && useradd --uid 10001 --gid figdex --no-create-home figdex \
    && mkdir /data && chown figdex:figdex /data
USER figdex
CMD ["sh", "-c", "python -m app.main && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
