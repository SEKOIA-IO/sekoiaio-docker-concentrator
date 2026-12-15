# Official rsyslog image: Ubuntu LTS with the rsyslog project's own packages
# (Adiscon PPA). apt-get upgrade picks up the latest rsyslog and librelp
# published there at each build.
ARG RSYSLOG_IMAGE=rsyslog/rsyslog-minimal:2026-10

# librelp from the rsyslog project's archive, rebuilt with a fix not yet
# released: the client TLS handshake is bounded by the connect timeout
# (rsyslog/librelp#400, rsyslog/librelp#401). Drop this stage once a librelp
# release carries it: the patch then no longer applies and the build fails.
FROM ${RSYSLOG_IMAGE} AS librelp
USER root
RUN sed -i 's/^Types: deb$/Types: deb deb-src/' /etc/apt/sources.list.d/*.sources \
 && apt-get update \
 && apt-get install -y --no-install-recommends dpkg-dev devscripts fakeroot \
 && apt-get build-dep -y librelp
WORKDIR /build
COPY librelp/client-tls-handshake-timeout.patch /build/
RUN apt-get source librelp \
 && cd librelp-*/ \
 && patch -p1 < /build/client-tls-handshake-timeout.patch \
 && DEBEMAIL=noreply@sekoia.io DEBFULLNAME="Sekoia.io" dch --local +sekoia "Bound the client TLS handshake by the connect timeout (rsyslog/librelp#400)." \
 && EDITOR=true dpkg-source --commit . client-tls-handshake-timeout /build/client-tls-handshake-timeout.patch \
 && DEB_BUILD_OPTIONS=nocheck dpkg-buildpackage -b -uc -us -j"$(nproc)"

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

# Patched librelp, held so that an apt-get upgrade in the container keeps it
COPY --from=librelp /build/librelp0_*.deb /tmp/
RUN dpkg -i /tmp/librelp0_*.deb && apt-mark hold librelp0 && rm /tmp/librelp0_*.deb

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
