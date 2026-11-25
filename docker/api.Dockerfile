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
    MALLOC_ARENA_MAX=2 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    OPTIVOYAGE_PRESET=small \
    OPTIVOYAGE_ARTIFACTS_DIR=/data/artifacts \
    OPTIVOYAGE_DATABASE_URL=sqlite:////data/optivoyage.db
USER optivoyage
# Render exposes service environment variables as Docker build arguments.
ARG OPTIVOYAGE_BAKE_PRESET=""
ARG OPTIVOYAGE_PROFILE=normal
ENV OPTIVOYAGE_BAKED_PRESET=$OPTIVOYAGE_BAKE_PRESET OPTIVOYAGE_PRESET=${OPTIVOYAGE_BAKE_PRESET:-small}
RUN if [ -n "$OPTIVOYAGE_BAKE_PRESET" ]; then \
      python -m optivoyage bootstrap --preset "$OPTIVOYAGE_BAKE_PRESET" --root "$OPTIVOYAGE_ARTIFACTS_DIR"; \
    fi
RUN if [ "$OPTIVOYAGE_PROFILE" = free ]; then \
      test "$OPTIVOYAGE_BAKE_PRESET" = tiny \
      && python -m optivoyage_api.services.bootstrap --preset tiny --root "$OPTIVOYAGE_ARTIFACTS_DIR" --report-path "$OPTIVOYAGE_ARTIFACTS_DIR/free-backtest.json" \
      && python -m optivoyage_api.services.demo_bake --root "$OPTIVOYAGE_ARTIFACTS_DIR"; \
    fi
ENV OPTIVOYAGE_PROFILE=$OPTIVOYAGE_PROFILE
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=600s --retries=6 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/api/v1/health', timeout=4).close()"
CMD ["python", "-m", "optivoyage_api", "--bootstrap", "--host", "0.0.0.0"]
