FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock .python-version ./
COPY engine/pyproject.toml engine/pyproject.toml
COPY api/pyproject.toml api/pyproject.toml
RUN uv sync --frozen --no-dev --all-extras --package optivoyage-api --no-install-workspace
COPY engine/src engine/src
COPY api/src api/src
RUN uv sync --frozen --no-dev --all-extras --package optivoyage-api \
    && useradd --create-home --uid 10001 optivoyage \
    && mkdir -p /app/artifacts \
    && chown optivoyage:optivoyage /app/artifacts
USER optivoyage
EXPOSE 8000
CMD ["uvicorn", "optivoyage_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
