# Multi-stage build for smaller final image
ARG DOCKERHUB_REGISTRY=docker.io
ARG BASE_IMAGE_TAG=3.14-slim
FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim AS builder

# Set environment variables for build stage
ENV PYTHONDONTWRITEBYTECODE=TRUE
ENV PYTHONUNBUFFERED=TRUE
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy

# Create Python virtual environment
COPY requirements/ ./requirements/
RUN uv venv .venv \
    && uv pip install --upgrade pip \
    && uv pip install -r requirements/production.txt \
    && uv cache clean

# Runtime stage - minimal runtime image
FROM ${DOCKERHUB_REGISTRY}/library/python:${BASE_IMAGE_TAG} AS runtime

# Set runtime environment variables
ENV LC_ALL=C.UTF-8 \
    LANG=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/.venv/bin:$PATH"

# Install only runtime dependencies
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
    libpq5 \
    postgresql-client \
    && apt-get autoremove -y \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# Copy the virtual environment
COPY --from=builder /.venv /.venv

VOLUME /static

# Set working directory
WORKDIR /app

# Copy application code
COPY --exclude=.venv --exclude=.scripts . /app

# Set permissions for scripts
RUN chmod +x /app/production/entrypoint.sh

EXPOSE 8000

CMD ["/app/production/entrypoint.sh"]
