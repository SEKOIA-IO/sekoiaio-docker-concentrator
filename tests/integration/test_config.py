"""Configuration generated from intakes.yaml, checked without network."""

import re
lazy from pathlib import Path

import pytest
import yaml
from conftest import docker, intake_key, render_config

ALL_KINDS = [
    {"name": "tcp intake", "protocol": "tcp", "port": 20516, "intake_key": intake_key(1)},
    {"name": "udp intake", "protocol": "udp", "port": 20517, "intake_key": intake_key(2)},
    {"name": "tls intake", "protocol": "tls", "port": 20518, "intake_key": intake_key(3)},
    {"name": "relp intake", "protocol": "tcp", "port": 20519, "intake_key": intake_key(4), "relp_output": True},
    {"name": "monitoring", "stats": True, "intake_key": intake_key(5)},
]


def copy_certs(certs: Path, tmp_path: Path) -> None:
    for name in ("server.crt", "server.key"):
        (tmp_path / name).write_bytes((certs / name).read_bytes())
        (tmp_path / name).chmod(0o644)


def test_every_intake_kind_produces_a_valid_rsyslog_configuration(image, certs, tmp_path):
    copy_certs(certs, tmp_path)

    result = render_config(image, tmp_path, ALL_KINDS, {"DISK_SPACE": "5g"}, validate=True)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "End of config validation run" in result.stderr


def test_generated_configuration(image, certs, tmp_path):
    copy_certs(certs, tmp_path)

    result = render_config(image, tmp_path, ALL_KINDS, {"DISK_SPACE": "5g", "MEMORY_MESSAGES": "5000"})

    assert result.returncode == 0, result.stderr
    config = result.stdout
    # Dead input sessions are closed by TCP keepalive
    assert re.search(r'load="imtcp"\s+KeepAlive="on"', config)
    # Every intake queue and the monitoring queue are capped on disk
    assert config.count('queue.maxDiskSpace="5g"') == 6  # main queue + 5 rulesets
    # TCP sources are not slowed down at 70% of the queue, so that it reaches the disk (90%)
    assert config.count('queue.lightDelayMark="0"') == 4  # the intakes, not the monitoring queue
    # MEMORY_MESSAGES is split among the intakes
    assert config.count('queue.size="1000"') == 5
    # Outputs: RELP for the intake that asks for it, TCP+TLS for the others
    assert config.count('type="omrelp"') == 1
    assert 'target="relp.intake.sekoia.io"' in config
    assert config.count('StreamDriverPermittedPeers="intake.sekoia.io"') == 4  # 3 intakes + monitoring
    # A syslog output whose intake stops reading is aborted after 60 s (RELP has no such option)
    assert config.count('tcp_user_timeout="60000"') == 4
    assert 'StreamDriver.Name="gtls"' in config  # TLS input


def test_custom_queue_size(image, tmp_path):
    intakes = [{"name": "a", "protocol": "tcp", "port": 20516, "intake_key": intake_key(1), "queue_size": 1234}]

    result = render_config(image, tmp_path, intakes)

    assert result.returncode == 0, result.stderr
    assert 'queue.size="1234"' in result.stdout


@pytest.mark.parametrize(
    ("env", "endpoint"),
    [
        ({}, "intake.sekoia.io"),
        ({"REGION": "FRA1"}, "intake.sekoia.io"),
        ({"REGION": "FRA2"}, "intake.fra2.sekoia.io"),
        ({"REGION": "MCO1"}, "intake.mco1.sekoia.io"),
        ({"REGION": "UAE1"}, "intake.uae1.sekoia.io"),
        ({"REGION": "USA1"}, "intake.usa1.sekoia.io"),
        ({"REGION": "SGP1"}, "intake.sgp1.sekoia.io"),
        ({"REGION": "OTHER", "ENDPOINT": "syslog.example.org"}, "syslog.example.org"),
    ],
)
def test_region_selects_the_endpoint(image, tmp_path, env, endpoint):
    intakes = [{"name": "a", "protocol": "tcp", "port": 20516, "intake_key": intake_key(1)}]

    result = render_config(image, tmp_path, intakes, env)

    assert result.returncode == 0, result.stderr
    assert f'target="{endpoint}"' in result.stdout


def test_invalid_intake_key_stops_the_container(image, tmp_path):
    intakes_file = tmp_path / "intakes.yaml"
    intakes_file.write_text(
        yaml.safe_dump(
            {
                "intakes": [
                    {"name": "a", "protocol": "tcp", "port": 20516, "intake_key": "not-a-valid-key"},
                ]
            }
        )
    )
    intakes_file.chmod(0o644)

    result = docker(
        "run",
        "--rm",
        "--network",
        "none",
        "-v",
        f"{intakes_file}:/intakes.yaml:ro",
        image,
        "sh",
        "-c",
        "echo rsyslog started",
        check=False,
    )

    assert result.returncode == 1
    assert "The Intake Key provided for Intake Name a is incorrect" in result.stdout
    assert "rsyslog started" not in result.stdout


TLS_AND_RELP = [
    {"name": "tls output", "protocol": "tcp", "port": 20516, "intake_key": intake_key(1)},
    {"name": "relp output", "protocol": "tcp", "port": 20517, "intake_key": intake_key(2), "relp_output": True},
]


def test_outputs_trust_the_system_bundle_by_default(image, tmp_path):
    result = render_config(image, tmp_path, TLS_AND_RELP)

    assert result.returncode == 0, result.stderr
    assert 'defaultNetstreamDriverCAFile="/etc/ssl/certs/ca-certificates.crt"' in result.stdout
    # The RELP output already used it (#66): guards against a regression
    assert 'tls.cacert="/etc/ssl/certs/ca-certificates.crt"' in result.stdout
    assert "SEKOIA-IO-intake.pem" not in result.stdout


def test_outputs_trust_a_mounted_ca_file(image, certs, tmp_path):
    ca_file = tmp_path / "custom-ca.pem"
    ca_file.write_bytes((certs / "ca.crt").read_bytes())
    ca_file.chmod(0o644)

    result = render_config(image, tmp_path, TLS_AND_RELP, ca_file=ca_file)

    assert result.returncode == 0, result.stderr
    assert 'defaultNetstreamDriverCAFile="/SEKOIA-IO-intake.pem"' in result.stdout
    assert 'tls.cacert="/SEKOIA-IO-intake.pem"' in result.stdout
    assert "ca-certificates.crt" not in result.stdout


def test_image_ships_no_ca_file_of_its_own(image, tmp_path):
    result = render_config(image, tmp_path, TLS_AND_RELP, command="test ! -e /SEKOIA-IO-intake.pem")

    assert result.returncode == 0
