# syntax=docker/dockerfile:1.7
# Copyright 2026 ZeminRisk Contributors (Apache-2.0)
# Multi-stage production Dockerfile for ZeminRisk FastAPI + Rust zemin-core engine.

# ---------------------------------------------------------------------------
# Stage 1: Build native Rust PyO3 wheel (zemin_core) + Python 3.12 venv
# ---------------------------------------------------------------------------
FROM rust:1.85-slim-bookworm AS rust-toolchain

FROM python:3.12-slim-bookworm AS builder

COPY --from=rust-toolchain /usr/local/rustup /usr/local/rustup
COPY --from=rust-toolchain /usr/local/cargo /usr/local/cargo

ENV DEBIAN_FRONTEND=noninteractive \
    RUSTUP_HOME="/usr/local/rustup" \
    CARGO_HOME="/usr/local/cargo" \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    PATH="/usr/local/cargo/bin:/root/.local/bin:${PATH}"

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    ca-certificates \
    curl \
    libexpat1-dev \
    libgdal-dev \
    libgeos-dev \
    libproj-dev \
    pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Install uv for deterministic workspace dependency installation
COPY --from=ghcr.io/astral-sh/uv:0.6.10 /uv /uvx /usr/local/bin/

WORKDIR /build

# Copy workspace manifests first for Docker layer caching
COPY Cargo.toml Cargo.lock pyproject.toml uv.lock ./
COPY crates/zemin-core/Cargo.toml crates/zemin-core/pyproject.toml ./crates/zemin-core/
COPY crates/zemin-rt/Cargo.toml ./crates/zemin-rt/
COPY crates/zemin-desktop/Cargo.toml ./crates/zemin-desktop/
COPY packages/zemin-py/pyproject.toml ./packages/zemin-py/

# Copy source trees
COPY crates ./crates
COPY packages ./packages

# Create isolated production virtual environment & build release PyO3 extension
RUN uv venv /opt/venv --python /usr/local/bin/python3 \
    && VIRTUAL_ENV=/opt/venv uv pip install --no-cache ./packages/zemin-py maturin \
    && VIRTUAL_ENV=/opt/venv /opt/venv/bin/maturin build --release \
        --manifest-path crates/zemin-core/Cargo.toml \
        --interpreter /opt/venv/bin/python3 \
        --out /build/wheels \
    && VIRTUAL_ENV=/opt/venv uv pip install --no-cache --force-reinstall /build/wheels/*.whl \
    && VIRTUAL_ENV=/opt/venv uv pip uninstall maturin

# ---------------------------------------------------------------------------
# Stage 2: Minimal non-root runtime image
# ---------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}" \
    ZEMIN_DATA_DIR="/app/data/prod" \
    ZEMIN_CORS_ORIGINS="*"

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    libexpat1 \
    libgdal32 \
    libgeos-c1v5 \
    libproj25 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 zemin \
    && useradd --uid 10001 --gid 10001 --shell /usr/sbin/nologin --create-home zemin

WORKDIR /app

COPY --from=builder --chown=zemin:zemin /opt/venv /opt/venv
COPY --chown=zemin:zemin packages/zemin-py/zemin /app/packages/zemin-py/zemin

RUN mkdir -p /app/data/prod /app/data/real /tmp/zeminrisk_ops /tmp/zeminrisk_pmtiles \
    && chown -R zemin:zemin /app /tmp/zeminrisk_ops /tmp/zeminrisk_pmtiles

USER zemin

EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/healthz', timeout=3)" || exit 1

CMD ["uvicorn", "zemin.api:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1"]
