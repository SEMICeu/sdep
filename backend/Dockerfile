#
# Multi-stage build
#

# -- Stage 1 - prepare

# Default to public Docker Hub image, can be overridden with --build-arg to refer to a custom image registry (such as Harbor)
ARG PYTHON_IMAGE=python:3.14-slim

FROM ${PYTHON_IMAGE} AS builder
LABEL "maintainer"="ICTU"

# Build tools, for packages that have no prebuilt wheel
# --no-install-recommends: only these packages, not the extras they recommend.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    make \
    git \
    build-essential \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Copy uv binary from the official image (cached locally by Docker after first pull).
# Into /bin, not /usr/local/bin: the runtime stage copies /usr/local/bin and needs no uv.
COPY --from=ghcr.io/astral-sh/uv:0.12.21 /uv /uvx /bin/

# Ensure that all uv commands compile bytecode
ENV UV_COMPILE_BYTECODE=1

# Install packages
WORKDIR /backend
COPY ./pyproject.toml ./uv.lock /backend/

# Do not use venv
ENV UV_PROJECT_ENVIRONMENT="/usr/local/"
# Increase HTTP timeout for slow network connections
ENV UV_HTTP_TIMEOUT=300
RUN uv sync --frozen --no-install-project --no-dev

# -- Stage 2 - runtime (final image with build artifacts and without source code)

FROM ${PYTHON_IMAGE}

# Pass IMAGE_TAG (injected from build environment/pipeline). Served as the release
# version (`info.version`, `API-Version`), so the local default is valid semver.
ARG IMAGE_TAG=0.0.0-dev
ENV IMAGE_TAG=${IMAGE_TAG}

WORKDIR /backend

# Debian security fixes land before the base image is rebuilt, so apply them here.
# --no-install-recommends: no extra packages that an upgrade only recommends.
# No libpq (psycopg[binary] bundles its own), no curl (probes use httpGet, compose urllib).
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder stage
COPY --from=builder /usr/local/lib/python3.14/site-packages /usr/local/lib/python3.14/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Remove pip — not needed at runtime, reduces CVE surface
RUN rm -rf /usr/local/lib/python3.14/site-packages/pip* /usr/local/bin/pip*

# Copy application files
COPY ./alembic.ini /backend/alembic.ini
COPY ./alembic /backend/alembic
COPY ./app /backend/app

# Apply defense in depth by running as a non-root user, including when the
# Kubernetes platform does not assign a UID automatically.
# Numeric, so a runAsNonRoot check can verify it, and in group 0, which also
# works with an arbitrary UID that a platform may assign. The app only reads its files.
# No setuid/setgid bits: nothing in the container can raise its privileges.
RUN useradd --uid 10001 --gid 0 --no-create-home --shell /usr/sbin/nologin app \
    && find / -xdev -perm /6000 -type f -exec chmod a-s {} +
USER 10001

EXPOSE 8000

# A proxy can reuse an idle connection just as uvicorn closes it (default after 5s),
# and the client then gets a 502. So keep it open longer than the proxy does (nginx: 60s).
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --no-server-header --timeout-keep-alive 75"]
