#! /bin/bash

echo "Starting Entrypoint"
echo "Sekoia.io Forwarder $(cat /VERSION 2>/dev/null || echo unknown)"
rsyslogd -v | head -n 1 | sed "s/ *compiled with:$//"
dpkg-query -W -f='${Package} ${Version}\n' rsyslog rsyslog-relp rsyslog-gnutls librelp0 libgnutls30t64 libssl3t64 2>/dev/null
echo "Open files limit: $(ulimit -Sn) (soft), $(ulimit -Hn) (hard)"
echo ""

if [ ! -f /intakes.yaml ]; then
    echo "ERROR: /intakes.yaml is missing. Mount your intakes.yaml at /intakes.yaml (see the docker-compose folder)."
    exit 1
fi

# Parse yaml intake file
python3 -m sekoia_concentrator
ret=$?
if [ $ret -ne 0 ]; then
    # If the the YAML is not as expected
    echo -e "\n\nError in the file intakes.yaml. Verify is as expected and rerun the container."
    exit 1
fi

exec "$@"
