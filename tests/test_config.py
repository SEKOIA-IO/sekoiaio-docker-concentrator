"""Configuration generated from intakes.yaml, checked without network."""

import re
from pathlib import Path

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
        ({"REGION": ""}, "intake.sekoia.io"),
    ],
)
def test_region_selects_the_endpoint(image, tmp_path, env, endpoint):
    intakes = [{"name": "a", "protocol": "tcp", "port": 20516, "intake_key": intake_key(1)}]

    result = render_config(image, tmp_path, intakes, env)

    assert result.returncode == 0, result.stderr
    assert f'target="{endpoint}"' in result.stdout


def test_invalid_intake_key_stops_the_container(image, tmp_path):
    intakes_file = tmp_path / "intakes.yaml"
    intakes_file.write_text(yaml.safe_dump({"intakes": [
        {"name": "a", "protocol": "tcp", "port": 20516, "intake_key": "not-a-valid-key"},
    ]}))
    intakes_file.chmod(0o644)

    result = docker("run", "--rm", "--network", "none", "-v", f"{intakes_file}:/intakes.yaml:ro", image,
                    "sh", "-c", "echo rsyslog started", check=False)

    assert result.returncode == 1
    assert "The Intake Key provided for Intake Name a is incorrect" in result.stdout
    assert "rsyslog started" not in result.stdout


TCP_INTAKE = {"name": "a", "protocol": "tcp", "port": 20516, "intake_key": intake_key(1)}


@pytest.mark.parametrize(
    ("value", "relp"),
    [
        ("true", True), ("True", True), ("1", True), ("yes", True), ("on", True),
        ("false", False), ("False", False), ("0", False), ("no", False), ("off", False), ("", False),
    ],
)
def test_relp_output_env_is_parsed_as_a_boolean(image, tmp_path, value, relp):
    result = render_config(image, tmp_path, [TCP_INTAKE], {"RELP_OUTPUT": value})

    assert result.returncode == 0, result.stdout + result.stderr
    assert ('type="omrelp"' in result.stdout) is relp
    assert ('type="omfwd"' in result.stdout) is not relp


@pytest.mark.parametrize(("env_value", "intake_value"), [("true", False), ("false", True)])
def test_relp_output_of_an_intake_overrides_the_env(image, tmp_path, env_value, intake_value):
    result = render_config(image, tmp_path, [{**TCP_INTAKE, "relp_output": intake_value}], {"RELP_OUTPUT": env_value})

    assert result.returncode == 0, result.stdout + result.stderr
    assert ('type="omrelp"' in result.stdout) is intake_value


def test_relp_output_env_that_is_not_a_boolean_keeps_relp_on_with_a_warning(image, tmp_path):
    command = "python3 generate_config.py && cat /etc/rsyslog.d/*.conf"

    result = render_config(image, tmp_path, [TCP_INTAKE], {"RELP_OUTPUT": "enabled"}, command=command)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "WARNING: environment variable RELP_OUTPUT: 'enabled' is not a boolean" in result.stdout
    assert 'type="omrelp"' in result.stdout


@pytest.mark.parametrize(
    ("env", "error"),
    [
        ({"MEMORY_MESSAGES": "lots"}, "ERROR: environment variable MEMORY_MESSAGES: Input should be a valid integer"),
        ({"MEMORY_MESSAGES": "0"}, "ERROR: environment variable MEMORY_MESSAGES: Input should be greater than or equal to 1"),
    ],
)
def test_invalid_environment_stops_the_container(image, tmp_path, env, error):
    result = render_config(image, tmp_path, [TCP_INTAKE], env, command="/entrypoint.sh echo rsyslog started")

    assert result.returncode == 1
    assert error in result.stdout
    assert "Invalid configuration: fix the errors above" in result.stdout
    assert "rsyslog started" not in result.stdout


def test_relp_output_warning_and_memory_messages_error_are_both_reported(image, tmp_path):
    env = {"RELP_OUTPUT": "enabled", "MEMORY_MESSAGES": "lots"}

    result = render_config(image, tmp_path, [TCP_INTAKE], env, command="python3 generate_config.py")

    assert result.returncode == 1
    assert "WARNING: environment variable RELP_OUTPUT:" in result.stdout
    assert "ERROR: environment variable MEMORY_MESSAGES:" in result.stdout


@pytest.mark.parametrize("env", [{"DISK_SPACE": "", "MEMORY_MESSAGES": ""}, {}], ids=["empty", "unset"])
def test_empty_or_unset_variables_take_the_default(image, certs, tmp_path, env):
    copy_certs(certs, tmp_path)
    # The image sets them with ENV: unset them for the second case
    unset = "unset DISK_SPACE MEMORY_MESSAGES; " if not env else ""
    render = "python3 generate_config.py >/dev/null && cat /etc/rsyslog.conf /etc/rsyslog.d/*.conf"

    result = render_config(image, tmp_path, ALL_KINDS, env, command=unset + render)

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count('queue.maxDiskSpace="32g"') == 6  # main queue + 5 rulesets, stats and TLS included
    assert result.stdout.count('queue.size="20000"') == 5  # 100000 split among the 5 intakes


def test_startup_report_shows_the_defaults_of_empty_variables(image, tmp_path):
    stats = {"name": "monitoring", "stats": True, "intake_key": intake_key(2)}
    env = {"REGION": "", "DISK_SPACE": ""}

    result = render_config(image, tmp_path, [TCP_INTAKE, stats], env, command="python3 generate_config.py")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Region: FRA1\nEndpoint: intake.sekoia.io\n" in result.stdout
    assert result.stdout.count("Disk space: 32g\n") == 2  # monitoring + intake


@pytest.mark.parametrize(
    ("env", "relp_host"),
    [
        ({}, "relp.intake.sekoia.io"),
        ({"REGION": "FRA1"}, "relp.intake.sekoia.io"),
        ({"REGION": "FRA2"}, "intake.fra2.sekoia.io"),
        ({"REGION": "MCO1"}, "intake.mco1.sekoia.io"),
        ({"REGION": "UAE1"}, "intake.uae1.sekoia.io"),
        ({"REGION": "USA1"}, "intake.usa1.sekoia.io"),
        ({"REGION": "SGP1"}, "intake.sgp1.sekoia.io"),
        ({"REGION": "OTHER", "ENDPOINT": "intake.example.org"}, "intake.example.org"),
        ({"REGION": "OTHER", "ENDPOINT": "syslog.example.org"}, "syslog.example.org"),
        ({"REGION": "OTHER", "ENDPOINT": "intake.sekoia.io"}, "relp.intake.sekoia.io"),
    ],
)
def test_relp_output_targets_the_relp_host_of_the_region(image, certs, tmp_path, env, relp_host):
    copy_certs(certs, tmp_path)
    intakes = [
        {"name": "tcp", "protocol": "tcp", "port": 20516, "intake_key": intake_key(1), "relp_output": True},
        {"name": "tls", "protocol": "tls", "port": 20517, "intake_key": intake_key(2), "relp_output": True},
    ]

    result = render_config(image, tmp_path, intakes, env)

    assert result.returncode == 0, result.stderr
    assert result.stdout.count(f'target="{relp_host}"') == 2
    assert result.stdout.count(f'tls.permittedpeer="{relp_host}"') == 2
