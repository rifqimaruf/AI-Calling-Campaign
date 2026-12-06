FROM ghcr.io/astral-sh/uv:0.8.0 AS uv
FROM python:3.12-slim

WORKDIR /opt/calling-demo
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project --no-cache
COPY alembic.ini ./
COPY app/ ./app/
COPY campaigns/ ./campaigns/
COPY migrations/ ./migrations/
COPY scripts/__init__.py scripts/seed_dashboard.py scripts/run_cloud_demo.py ./scripts/

USER 10001:10001
EXPOSE 8080
CMD ["/opt/calling-demo/.venv/bin/python", "-m", "scripts.run_cloud_demo"]
