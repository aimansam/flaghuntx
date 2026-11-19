# FlagHuntX image: the dashboard, the cron fetcher, and the CTF toolchain the agents use.
# The container is the execution environment, so agents run their commands here, not on
# your host. Treat it as disposable.
# Pinned to bookworm: all the CTF apt packages below are in Debian 12 main.
# (The bare :3.11-slim tag now tracks trixie, where e.g. radare2 isn't installable from main.)
FROM python:3.11-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DEBIAN_FRONTEND=noninteractive \
    PWNLIB_NOTERM=1

# CTF tooling available to agents (see `flaghuntx doctor` in the running container).
RUN apt-get update && apt-get install -y --no-install-recommends \
      bash coreutils findutils grep file binutils xxd \
      binwalk foremost libimage-exiftool-perl steghide \
      gdb ltrace strace \
      `# radare2 is no longer packaged in Debian; use gdb/objdump, or add r2 manually` \
      `# no scanners/fuzzers/crackers (nmap/sqlmap/ffuf/john) by design — Python + basics only` \
      tshark tcpdump \
      netcat-openbsd curl wget openssl ca-certificates git unzip p7zip-full \
      poppler-utils qpdf \
      build-essential libgmp-dev libmpfr-dev libmpc-dev libssl-dev \
      procps less \
  && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install the package first (better layer caching), then the CTF Python stack.
COPY pyproject.toml README.md ./
COPY flaghuntx ./flaghuntx
RUN pip install -e . \
 && pip install pwntools pycryptodome z3-solver sympy gmpy2 requests pillow volatility3 \
                capstone pyelftools

COPY scripts ./scripts
COPY config.example.toml ./
RUN chmod +x scripts/*.sh 2>/dev/null || true

EXPOSE 8000

# Default: the dashboard. The fetcher service overrides the command in compose.
CMD ["flaghuntx", "serve", "--host", "0.0.0.0", "--port", "8000"]
