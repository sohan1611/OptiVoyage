FROM python:3.14-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.26 /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock .python-version ./
COPY engine/pyproject.toml engine/pyproject.toml
COPY api/pyproject.toml api/pyproject.toml
RUN uv sync --frozen --no-dev --all-packages --all-extras --no-install-workspace
COPY engine/src engine/src
COPY api/src api/src
RUN uv sync --frozen --no-dev --all-packages --all-extras --no-editable

FROM python:3.14-slim AS runtime
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 optivoyage \
    && mkdir -p /data/artifacts \
    && chown -R optivoyage:optivoyage /data
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    OPTIVOYAGE_PRESET=small \
    OPTIVOYAGE_ARTIFACTS_DIR=/data/artifacts \
    OPTIVOYAGE_DATABASE_URL=sqlite:////data/optivoyage.db
VOLUME ["/data"]
USER optivoyage
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=600s --retries=6 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).close()"
# Bootstrap prepares the dataset and registers the forecaster on first boot,
# then reuses it; the API itself never trains at startup.
CMD ["sh", "-c", "python -m optivoyage bootstrap --preset \"$OPTIVOYAGE_PRESET\" --root \"$OPTIVOYAGE_ARTIFACTS_DIR\" && exec uvicorn optivoyage_api.main:create_app --factory --host 0.0.0.0 --port 8000"]
