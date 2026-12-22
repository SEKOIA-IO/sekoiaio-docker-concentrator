#! /bin/bash

echo "Starting Entrypoint"
echo "Sekoia.io Forwarder $(cat /VERSION 2>/dev/null || echo unknown)"
rsyslogd -v | head -n 1 | sed "s/ *compiled with:$//"
dpkg-query -W -f='${Package} ${Version}\n' rsyslog rsyslog-relp rsyslog-gnutls librelp0 libgnutls30t64 libssl3t64 2>/dev/null
echo "Open files limit: $(ulimit -Sn) (soft), $(ulimit -Hn) (hard)"
echo ""

# Parse yaml intake file
python3 generate_config.py
ret=$?
if [ $ret -ne 0 ]; then
    # The ERROR lines above name the environment variable or the intake at fault
    echo -e "\n\nInvalid configuration: fix the errors above in the environment variables or intakes.yaml, and rerun the container."
    exit 1
fi

exec "$@"
