FROM python:3.12.16-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/app/.venv/bin:$PATH

WORKDIR /app
RUN pip install --no-cache-dir uv==0.13.8
COPY pyproject.toml uv.lock alembic.ini ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
COPY migrations ./migrations
RUN uv sync --locked --no-dev

USER 10001
EXPOSE 8000
# Keep-alive exceeds Gateway pool max-idle-time (15s) so Gateway always closes idle sockets first.
CMD ["uvicorn", "homecare_ai.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-keep-alive", "65"]
