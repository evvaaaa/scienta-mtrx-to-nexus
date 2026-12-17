FROM python:3.12-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.17 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY README.md LICENSE ./
COPY src/ src/
# The build context deliberately excludes Git history.
ARG VERSION=0+unknown
RUN SETUPTOOLS_SCM_PRETEND_VERSION_FOR_SCIENTA_MTRX_TO_NEXUS="${VERSION}" \
    uv sync --locked --no-dev --no-editable

FROM python:3.12-slim-bookworm AS runtime
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:${PATH}" PYTHONUNBUFFERED=1
USER 10001:10001
ENTRYPOINT ["scienta-mtrx-to-nexus", "service", "/input", "/output"]
