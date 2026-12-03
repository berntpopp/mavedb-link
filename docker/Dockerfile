# syntax=docker/dockerfile:1
# Multi-stage Dockerfile for mavedb-link.

FROM python:3.14-slim@sha256:9aaa474097d094040649f2162a627c0049b408f52138d980916788d80f04802f AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends \
    build-essential \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV VIRTUAL_ENV="/opt/venv" \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /home/app/web
COPY uv.lock pyproject.toml README.md ./

# F-19: pin uv by digest from the official image (reproducible bootstrap) instead
# of a floating pip/uv upgrade. Anchor matches the fleet standard.
COPY --from=ghcr.io/astral-sh/uv:0.8.7@sha256:1e26f9a868360eeb32500a35e05787ffff3402f01a8dc8168ef6aee44aef0aab /uv /usr/local/bin/uv

RUN uv sync --frozen --no-dev --active --no-install-project


FROM python:3.14-slim@sha256:9aaa474097d094040649f2162a627c0049b408f52138d980916788d80f04802f AS prepared


ARG APP_VERSION=0.0.0
ARG VCS_REF=0000000000000000000000000000000000000000
ARG BUILD_DATE=1970-01-01T00:00:00Z
LABEL org.opencontainers.image.title="MaveDB Link" \
      org.opencontainers.image.description="MaveDB variant-effect MCP server for research use" \
      org.opencontainers.image.source="https://github.com/berntpopp/mavedb-link" \
      org.opencontainers.image.url="https://github.com/berntpopp/mavedb-link" \
      org.opencontainers.image.documentation="https://github.com/berntpopp/mavedb-link#docker" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.vendor="GeneFoundry" \
      org.genefoundry.research-use-only="true" \
      org.genefoundry.data-policy="code-only"
ENV VCS_REF="${VCS_REF}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/home/app/web" \
    MAVEDB_LINK_HOST=0.0.0.0 \
    MAVEDB_LINK_PORT=8000 \
    MAVEDB_LINK_TRANSPORT=unified \
    MAVEDB_LINK_MCP_PATH=/mcp \
    MAVEDB_LINK_MIRROR__DATA_DIR=/data/reference/current \
    MAVEDB_LINK_MIRROR__REFERENCE_ROOT=/data/reference \
    MAVEDB_LINK_CACHE__DB_PATH=/data/cache/mavedb_cache.sqlite \
    MAVEDB_LINK_GIT_SHA="${VCS_REF}" \
    MAVEDB_LINK_BUILT_AT="${BUILD_DATE}" \
    TMPDIR=/tmp

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean

RUN groupadd --system --gid 999 app && \
    useradd --system --uid 999 --gid app --home /home/app --create-home app && \
    mkdir -p /data && \
    chown -R app:app /data /home/app

COPY --from=builder /opt/venv /opt/venv

WORKDIR /home/app/web

COPY --chown=app:app ./mavedb_link ./mavedb_link
COPY --chown=app:app ./server.py ./mcp_server.py ./pyproject.toml ./README.md ./
COPY --chown=app:app ./docker/entrypoint.sh /usr/local/bin/entrypoint.sh

RUN /opt/venv/bin/pip install . --no-deps && chmod +x /usr/local/bin/entrypoint.sh \
    && rm -rf /usr/local/lib/python3.14/ensurepip \
              /usr/local/lib/python3.14/site-packages/pip \
              /usr/local/lib/python3.14/site-packages/pip-*.dist-info \
              /usr/local/bin/pip /usr/local/bin/pip3 /usr/local/bin/pip3.14 \
              /opt/venv/lib/python3.14/site-packages/pip \
              /opt/venv/lib/python3.14/site-packages/pip-*.dist-info \
              /opt/venv/bin/pip /opt/venv/bin/pip3 /opt/venv/bin/pip3.14 \
              /root/.cache/pip /home/app/web/mavedb_link \
    && find /usr/local/lib/python3.14 /opt/venv /home/app/web -type d -name __pycache__ -prune -exec rm -rf '{}' +

RUN find / -xdev -perm /6000 -exec chmod a-s '{}' + \
    && test -z "$(find / -xdev -perm /6000 -print -quit)"

RUN actual="$(find / -xdev -type f -links +1 -printf '%i %p\n' | sort -k2,2)" \
    && expected="$(printf '%s %s\n%s %s\n' \
         "$(stat -c '%i' /usr/bin/perl)" /usr/bin/perl \
         "$(stat -c '%i' /usr/bin/perl5.40.1)" /usr/bin/perl5.40.1 | sort -k2,2)" \
    && { test "$actual" = "$expected" || { printf 'unexpected hardlinks:\n%s\n' "$actual"; exit 1; }; } \
    && rm -f /usr/bin/perl5.40.1

FROM scratch AS production
COPY --from=prepared / /

ARG APP_VERSION=0.0.0
ARG VCS_REF=0000000000000000000000000000000000000000
ARG BUILD_DATE=1970-01-01T00:00:00Z
LABEL org.opencontainers.image.title="MaveDB Link" \
      org.opencontainers.image.description="MaveDB variant-effect MCP server for research use" \
      org.opencontainers.image.source="https://github.com/berntpopp/mavedb-link" \
      org.opencontainers.image.url="https://github.com/berntpopp/mavedb-link" \
      org.opencontainers.image.documentation="https://github.com/berntpopp/mavedb-link#docker" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.vendor="GeneFoundry" \
      org.genefoundry.research-use-only="true" \
      org.genefoundry.data-policy="code-only"
ENV VCS_REF="${VCS_REF}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/home/app/web" \
    MAVEDB_LINK_HOST=0.0.0.0 \
    MAVEDB_LINK_PORT=8000 \
    MAVEDB_LINK_TRANSPORT=unified \
    MAVEDB_LINK_MCP_PATH=/mcp \
    MAVEDB_LINK_MIRROR__DATA_DIR=/data/reference/current \
    MAVEDB_LINK_MIRROR__REFERENCE_ROOT=/data/reference \
    MAVEDB_LINK_CACHE__DB_PATH=/data/cache/mavedb_cache.sqlite \
    MAVEDB_LINK_GIT_SHA="${VCS_REF}" \
    MAVEDB_LINK_BUILT_AT="${BUILD_DATE}" \
    TMPDIR=/tmp

WORKDIR /home/app/web
USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --retries=3 --start-period=15s \
    CMD curl -f http://127.0.0.1:8000/health || exit 1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
