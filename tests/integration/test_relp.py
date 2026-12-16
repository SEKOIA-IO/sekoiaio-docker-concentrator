"""RELP output: throughput settings and what the startup log tells about them."""

import pytest
from conftest import intake_key, render_config


def test_startup_log_shows_each_intake_output_and_relp_window(image, tmp_path):
    intakes = [
        {"name": "plain", "protocol": "tcp", "port": 20516, "intake_key": intake_key(1)},
        {"name": "relp", "protocol": "tcp", "port": 20517, "intake_key": intake_key(2), "relp_output": True},
        {
            "name": "busy",
            "protocol": "tcp",
            "port": 20518,
            "intake_key": intake_key(3),
            "relp_output": True,
            "relp_window_size": 4096,
        },
    ]

    result = render_config(image, tmp_path, intakes, command="python3 -m sekoia_concentrator")

    assert result.returncode == 0, result.stderr
    assert "Intake name: plain\n" in result.stdout
    assert result.stdout.count("Output: syslog over TCP/TLS\n") == 1
    assert result.stdout.count("Output: RELP over TLS, window 1024, up to 8 sessions\n") == 1
    assert result.stdout.count("Output: RELP over TLS, window 4096, up to 8 sessions\n") == 1


@pytest.mark.parametrize("protocol", ["tcp", "tls"])
def test_relp_window_defaults_to_1024_and_can_be_raised(image, tmp_path, protocol):
    intakes = [
        {"name": "default", "protocol": protocol, "port": 20516, "intake_key": intake_key(1), "relp_output": True},
        {
            "name": "busy",
            "protocol": protocol,
            "port": 20517,
            "intake_key": intake_key(2),
            "relp_output": True,
            "relp_window_size": 4096,
        },
    ]

    result = render_config(image, tmp_path, intakes)

    assert result.returncode == 0, result.stderr
    config = result.stdout
    assert config.count('windowSize="1024"') == 1
    assert config.count('windowSize="4096"') == 1


@pytest.mark.parametrize("protocol", ["tcp", "tls"])
def test_only_relp_intakes_get_parallel_sessions(image, tmp_path, protocol):
    intakes = [
        {"name": "plain", "protocol": protocol, "port": 20516, "intake_key": intake_key(1)},
        {"name": "relp", "protocol": protocol, "port": 20517, "intake_key": intake_key(2), "relp_output": True},
        {
            "name": "busy",
            "protocol": protocol,
            "port": 20518,
            "intake_key": intake_key(3),
            "relp_output": True,
            "relp_sessions": 2,
        },
    ]

    result = render_config(image, tmp_path, intakes)

    assert result.returncode == 0, result.stderr
    rulesets = {line.split('"')[1]: line for line in result.stdout.splitlines() if line.startswith("ruleset(")}
    assert "queue.workerThreads" not in rulesets["ruleset-plain"]
    assert 'queue.workerThreads="8"' in rulesets["ruleset-relp"]
    assert 'queue.workerThreads="2"' in rulesets["ruleset-busy"]
