"""The container log tells which build runs, with which limits and towards which endpoint."""

from pathlib import Path

from conftest import docker, intake_key, render_config, wait_for

VERSION = (Path(__file__).parents[2] / "VERSION").read_text().strip()


def test_startup_log_shows_versions_and_limits(lab):
    lab.start_forwarder(
        [{"name": "Source", "protocol": "tcp", "port": 20516, "intake_key": intake_key(1)}], ulimit="4096:8192"
    )

    logs = wait_for(
        lambda: "These Intakes have been set up" in (log := lab.logs()) and log, 30, message="the startup log"
    )

    rsyslog = docker("exec", lab.forwarder, "rsyslogd", "-v").stdout.splitlines()[0].split()[1]
    librelp = docker("exec", lab.forwarder, "dpkg-query", "-W", "-f=${Version}", "librelp0").stdout
    assert f"Sekoia.io Forwarder {VERSION}\n" in logs
    assert f"rsyslogd  {rsyslog} " in logs
    assert "compiled with" not in logs
    assert f"librelp0 {librelp}\n" in logs
    assert "Open files limit: 4096 (soft), 8192 (hard)\n" in logs
    assert "Region: FRA1\nEndpoint: intake.sekoia.io\nCA file: /etc/ssl/certs/ca-certificates.crt\n" in logs


def test_startup_log_shows_the_region_and_its_endpoint(image, tmp_path):
    intakes = [{"name": "a", "protocol": "tcp", "port": 20516, "intake_key": intake_key(1)}]

    result = render_config(image, tmp_path, intakes, {"REGION": "FRA2"}, command="python3 -m sekoia_concentrator")

    assert result.returncode == 0, result.stderr
    assert "Region: FRA2\nEndpoint: intake.fra2.sekoia.io\n" in result.stdout
