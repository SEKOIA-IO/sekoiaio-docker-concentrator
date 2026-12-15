# librelp 1.12.0 blocks forever in the client TLS handshake when the server never
# answers (rsyslog/librelp#400): rebuild Ubuntu's package with the fix proposed
# upstream (rsyslog/librelp#401) until a fixed version reaches Ubuntu.
FROM ubuntu:26.04 AS librelp
RUN sed -i 's/^Types: deb$/Types: deb deb-src/' /etc/apt/sources.list.d/ubuntu.sources \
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

FROM ubuntu:26.04

RUN apt-get update && apt-get install -y \
    rsyslog \
    rsyslog-gnutls \
    rsyslog-relp \
    gettext-base \
    python3 \
    python3-yaml \
    python3-jinja2 \
    wget

COPY --from=librelp /build/librelp0_*.deb /tmp/
RUN dpkg -i /tmp/librelp0_*.deb && apt-mark hold librelp0 && rm /tmp/librelp0_*.deb

RUN wget -O /SEKOIA-IO-intake.pem https://app.sekoia.io/assets/files/SEKOIA-IO-intake.pem

# Setting default environement variables
ENV DISK_SPACE=32g
ENV MEMORY_MESSAGES=100000
ENV REGION=FRA1

# Setting up Rsyslog
RUN rm -rf /etc/rsyslog.d/50-default.conf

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
