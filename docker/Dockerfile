# syntax=docker/dockerfile:1
# FlagHuntX image: the dashboard, the cron fetcher, and the CTF toolchain the agents use.
# The container is the execution environment, so agents run their commands here, not on
# your host. Treat it as disposable.
# Pinned to bookworm: all the CTF apt packages below are in Debian 12 main.
# (The bare :3.11-slim tag now tracks trixie, where e.g. radare2 isn't installable from main.)
FROM python:3.11-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DEBIAN_FRONTEND=noninteractive \
    PWNLIB_NOTERM=1

# CTF tooling available to agents (see `flaghuntx doctor` in the running container).
# apt caches live in BuildKit cache mounts, so re-runs are fast and the image stays slim.
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends \
      bash coreutils findutils grep file binutils xxd \
      binwalk foremost libimage-exiftool-perl steghide \
      gdb ltrace strace \
      `# radare2 is no longer packaged in Debian; use gdb/objdump, or add r2 manually` \
      `# no scanners/fuzzers/crackers (nmap/sqlmap/ffuf/john) by design — Python + basics only` \
      tshark tcpdump \
      netcat-openbsd curl wget openssl ca-certificates git unzip p7zip-full \
      poppler-utils qpdf \
      build-essential libgmp-dev libmpfr-dev libmpc-dev libssl-dev \
      procps less

WORKDIR /app

# Install all third-party deps first, independent of the app source, so editing code never
# busts this (expensive) layer. Two groups, both source-independent:
#   - the project's own runtime deps (mirrors [project.dependencies] in pyproject.toml)
#   - the heavy CTF stack the agents use
# The pip cache mount makes re-runs fast too. Keep the runtime-dep list in sync with pyproject.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install \
      setuptools wheel \
      openai pydantic-settings fastapi uvicorn httpx brotli \
      pwntools pycryptodome z3-solver sympy gmpy2 requests pillow volatility3 \
      capstone pyelftools

# Then the project itself. Deps and the build backend (setuptools/wheel) are already present
# above, so --no-deps --no-build-isolation makes this a near-instant editable link with no
# network and no throwaway build env. Copying source last means a code change only re-runs this.
COPY pyproject.toml README.md ./
COPY flaghuntx ./flaghuntx
RUN --mount=type=cache,target=/root/.cache/pip pip install -e . --no-deps --no-build-isolation

COPY scripts ./scripts
COPY config.example.toml ./
RUN chmod +x scripts/*.sh 2>/dev/null || true

EXPOSE 8000

# Default: the dashboard. The fetcher service overrides the command in compose.
CMD ["flaghuntx"]
