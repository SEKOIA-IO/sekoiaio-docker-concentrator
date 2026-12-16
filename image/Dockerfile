# Official rsyslog image: Ubuntu LTS with the rsyslog project's own packages
# (Adiscon PPA). apt-get upgrade picks up the latest rsyslog and librelp
# published there at each build. Pinned by digest: Dependabot proposes each
# new image as a pull request, which runs the tests.
FROM rsyslog/rsyslog-minimal:2026-10@sha256:1b2cd946cc590e38ffa189f6a01e38d49029dff92aabd8cb09968ef4a1063d1b

USER root
RUN apt-get update && apt-get upgrade -y && apt-get install -y \
    rsyslog-gnutls \
    rsyslog-relp \
    ca-certificates \
    gettext-base \
    python3 \
    python3-yaml \
    python3-jinja2 \
    wget \
 && rm -rf /var/lib/apt/lists/*

RUN wget -O /SEKOIA-IO-intake.pem https://app.sekoia.io/assets/files/SEKOIA-IO-intake.pem

# Setting default environement variables
ENV DISK_SPACE=32g
ENV MEMORY_MESSAGES=100000
ENV REGION=FRA1

# Setting up Rsyslog
# The configuration is generated at startup: drop the image's default one
RUN rm -f /etc/rsyslog.d/*.conf

# Built from the repository root: docker build -f image/Dockerfile .
COPY image/logrotate/rsyslog-imstats /etc/logrotate.d/rsyslog-imstats
COPY image/entrypoint.sh entrypoint.sh
COPY image/sekoia_concentrator /app/sekoia_concentrator
ENV PYTHONPATH=/app

RUN chmod +x entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
CMD ["rsyslogd", "-n"]
