# Official rsyslog image: Ubuntu LTS with the rsyslog project's own packages
# (Adiscon PPA). apt-get upgrade picks up the latest rsyslog and librelp
# published there at each build.
ARG RSYSLOG_IMAGE=rsyslog/rsyslog-minimal:2026-10
FROM ${RSYSLOG_IMAGE}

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

COPY generate_config.py generate_config.py
COPY rsyslog-imstats /etc/logrotate.d/rsyslog-imstats
COPY rsyslog.conf rsyslog.conf
COPY entrypoint.sh entrypoint.sh
COPY intakes.yaml intakes.yaml
COPY template.j2 template.j2
COPY template_tls.j2 template_tls.j2
COPY stats_template.j2 stats_template.j2

RUN chmod +x entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
CMD ["rsyslogd", "-n"]
