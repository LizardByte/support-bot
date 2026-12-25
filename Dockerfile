# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.14 AS uv

FROM python:3.15-alpine AS base
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
ENV VIRTUAL_ENV=/opt/venv
ENV PATH="${VIRTUAL_ENV}/bin:${PATH}"

FROM base AS dependencies
WORKDIR /app/
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    --mount=source=pyproject.toml,target=pyproject.toml \
    --mount=source=uv.lock,target=uv.lock \
    --mount=source=README.md,target=README.md \
    UV_LINK_MODE=copy uv sync --frozen --no-build --no-dev --no-install-project --python python --no-python-downloads

FROM dependencies AS tests
WORKDIR /workspace/
RUN apk add --no-cache git
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    --mount=source=pyproject.toml,target=pyproject.toml \
    --mount=source=uv.lock,target=uv.lock \
    --mount=source=README.md,target=README.md \
    UV_LINK_MODE=copy uv sync --locked --no-build --no-install-project --extra dev --python python --no-python-downloads

COPY pyproject.toml ./
COPY src/ src/
COPY assets/ assets/
COPY tests/ tests/

# Replay the Reddit cassettes with placeholder credentials.
RUN --network=none GITHUB_PYTEST=true \
    GRAVATAR_EMAIL=pytest@example.invalid \
    praw_check_for_updates=false \
    PRAW_CLIENT_ID=pytest \
    PRAW_CLIENT_SECRET=pytest \
    REDDIT_USERNAME=pytest \
    REDDIT_PASSWORD=pytest \
    python -m pytest --offline tests && touch /pytest-passed

FROM base

# CI args
ARG BRANCH
ARG BUILD_VERSION
ARG COMMIT
# note: BUILD_VERSION may be blank

ENV BRANCH=${BRANCH}
ENV BUILD_VERSION=${BUILD_VERSION}
ENV COMMIT=${COMMIT}

SHELL ["/bin/sh", "-o", "pipefail", "-c"]

VOLUME /data

# Require pytest to pass before assembling the runtime image.
RUN --mount=source=.,target=/build-src \
    --mount=from=tests,source=/pytest-passed,target=/pytest-passed \
    --mount=from=dependencies,source=/opt/venv,target=/build-venv <<_SETUP
#!/bin/sh
set -e

# install system dependencies
apk add --no-cache git

# create non-root user
addgroup -g 1000 supportbot
adduser -D -u 1000 -G supportbot -s /bin/sh supportbot

mkdir -p /app /data
cp -a /build-src/pyproject.toml /build-src/uv.lock /build-src/README.md \
  /build-src/src /build-src/assets /app/
cp -a /build-venv "${VIRTUAL_ENV}"

# write the version to the version file
printf '%s\n' '"""Version information for support-bot."""' '' "__version__ = \"${BUILD_VERSION}\"" \
  > /app/src/common/version.py

# set ownership of app and data directories
chown -R supportbot:supportbot /app /data "${VIRTUAL_ENV}"
_SETUP

WORKDIR /app/

# switch to non-root user
USER 1000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD ["python", "-m", "src.common.healthcheck"]

CMD ["python", "-m", "src"]
