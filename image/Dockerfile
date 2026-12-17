# Built from the repository root: docker build -f image/Dockerfile .

# Python and the configuration generator, installed by uv from uv.lock
FROM ghcr.io/astral-sh/uv:0.13.16-trixie-slim@sha256:dce01d925737ef4d4b47b0dcc31b52ab149f15210e4a464eaff21294e1475401 AS builder
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_INSTALL_DIR=/python \
    UV_PYTHON_PREFERENCE=only-managed
RUN uv python install 3.15
# The generator needs neither pip nor Tk nor the C headers: about 40 MB less in the image
RUN cd /python/cpython-3.15.*/ \
 && rm -rf include share lib/tcl* lib/tk* lib/itcl* lib/thread* lib/libtcl* lib/libtk* \
    lib/python3.15/ensurepip lib/python3.15/idlelib lib/python3.15/tkinter lib/python3.15/turtledemo \
    lib/python3.15/site-packages/pip lib/python3.15/site-packages/pip-*.dist-info
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY image/sekoia_concentrator image/sekoia_concentrator
RUN uv sync --frozen --no-dev --no-editable

# Official rsyslog image: Ubuntu LTS with the rsyslog project's own packages
# (Adiscon PPA). apt-get upgrade picks up the latest rsyslog and librelp
# published there at each build. Pinned by digest: Dependabot proposes each
# new image as a pull request, which runs the tests.
FROM rsyslog/rsyslog-minimal:2026-10@sha256:1b2cd946cc590e38ffa189f6a01e38d49029dff92aabd8cb09968ef4a1063d1b

USER root
# The rsyslog packages come from Launchpad, which sometimes drops downloads
RUN echo 'Acquire::Retries "5";' > /etc/apt/apt.conf.d/80-retries
RUN apt-get update && apt-get upgrade -y && apt-get install -y \
    rsyslog-gnutls \
    rsyslog-relp \
    ca-certificates \
    gettext-base \
    wget \
 && rm -rf /var/lib/apt/lists/*

RUN wget -O /SEKOIA-IO-intake.pem https://app.sekoia.io/assets/files/SEKOIA-IO-intake.pem

# Version shown at startup; the build workflow also reads it for the image tag
COPY VERSION /VERSION

# Setting default environement variables
ENV DISK_SPACE=32g
ENV MEMORY_MESSAGES=100000
ENV REGION=FRA1

# Setting up Rsyslog
# The configuration is generated at startup: drop the image's default one
RUN rm -f /etc/rsyslog.d/*.conf

COPY --from=builder /python /python
COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"

COPY image/logrotate/rsyslog-imstats /etc/logrotate.d/rsyslog-imstats
COPY image/entrypoint.sh entrypoint.sh

RUN chmod +x entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
CMD ["rsyslogd", "-n"]
