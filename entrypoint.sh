#! /bin/bash

echo "Starting Entrypoint"
echo "Sekoia.io Forwarder ${CONCENTRATOR_VERSION:-unknown}"
rsyslogd -v | head -n 1 | sed "s/ *compiled with:$//"
dpkg-query -W -f='${Package} ${Version}\n' rsyslog rsyslog-relp rsyslog-gnutls librelp0 libgnutls30t64 libssl3t64 2>/dev/null
echo ""

# Parse yaml intake file
python3 generate_config.py
ret=$?
if [ $ret -ne 0 ]; then
    # If the the YAML is not as expected
    echo -e "\n\nError in the file intakes.yaml. Verify is as expected and rerun the container."
    exit 1
fi

exec "$@"
