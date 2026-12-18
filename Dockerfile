# -----------------------------------------------------------------------------
# Container image for python-demo-app. Two stages:
#   1. "build": installs the Python packages into a virtual environment.
#   2. "runtime": a clean, small image with only that environment + the code.
# Build tools and pip caches from stage 1 never reach the final image.
#
# Build:  docker build -t python-demo-app:local --build-arg GIT_COMMIT=$(git rev-parse --short HEAD) .
# Run:    docker run --rm -p 8000:8000 -e APP_ENV=docker python-demo-app:local
# -----------------------------------------------------------------------------

# Pinned by DIGEST: the exact same base image on every build, even if the
# "3.13-slim" tag is moved. Update on purpose (new digest), then rebuild + test.
ARG PYTHON_IMAGE=python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

# ---- Stage 1: install dependencies ------------------------------------------
FROM ${PYTHON_IMAGE} AS build

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy ONLY the requirements first: Docker caches this layer, so changing
# the code doesn't reinstall every package on the next build.
COPY requirements.txt .
RUN pip install -r requirements.txt \
 && pip uninstall -y pip
# pip is only needed to INSTALL; removing it from the environment that ships
# means its bundled libraries (urllib3, msgpack...) aren't in the image.

# ---- Stage 2: the image that runs -------------------------------------------
FROM ${PYTHON_IMAGE} AS runtime

# Which commit this image was built from; shown by GET /version.
ARG GIT_COMMIT=unknown

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    PORT=8000 \
    GIT_COMMIT=${GIT_COMMIT}

# Security updates for the Debian system libraries (the base image can lag
# behind Debian's fixes), and remove the base image's own pip: the running
# app never installs anything. The vulnerability scan in CI checks the result.
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall -y pip

# A dedicated user with no password and no shell: the app never runs as root.
# A fixed numeric ID lets Kubernetes check "runAsNonRoot" without a lookup.
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY --chown=root:root app ./app

USER 10001:10001
EXPOSE 8000

# Docker's own health check (Kubernetes uses its probes instead). Uses
# Python itself, because the slim image has no curl.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health', timeout=2)"]

CMD ["python", "-m", "app"]
