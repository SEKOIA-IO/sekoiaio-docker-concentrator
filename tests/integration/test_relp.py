"""RELP output: throughput settings and what the startup log tells about them."""

import contextlib

import pytest
from conftest import HELPERS, docker, intake_key, render_config, wait_for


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


def test_relp_batches_leave_room_for_the_queue_to_spool_to_disk(image, tmp_path):
    intakes = [
        {
            "name": "default",
            "protocol": "udp",
            "port": 20516,
            "intake_key": intake_key(1),
            "relp_output": True,
            "queue_size": 10000,
        },
        {
            "name": "one",
            "protocol": "udp",
            "port": 20517,
            "intake_key": intake_key(2),
            "relp_output": True,
            "queue_size": 10000,
            "relp_sessions": 1,
        },
        {
            "name": "large",
            "protocol": "udp",
            "port": 20518,
            "intake_key": intake_key(3),
            "relp_output": True,
            "queue_size": 1000000,
        },
        {
            "name": "tiny",
            "protocol": "udp",
            "port": 20519,
            "intake_key": intake_key(4),
            "relp_output": True,
            "queue_size": 100,
        },
    ]

    result = render_config(image, tmp_path, intakes)

    assert result.returncode == 0, result.stderr
    rulesets = {line.split('"')[1]: line for line in result.stdout.splitlines() if line.startswith("ruleset(")}
    assert 'queue.dequeueBatchSize="62"' in rulesets["ruleset-default"]
    assert 'queue.dequeueBatchSize="500"' in rulesets["ruleset-one"]
    assert 'queue.dequeueBatchSize="1024"' in rulesets["ruleset-large"]
    assert 'queue.dequeueBatchSize="1"' in rulesets["ruleset-tiny"]


@pytest.mark.parametrize("protocol", ["udp", "tcp"])
def test_relp_backlog_larger_than_the_memory_queue_survives_an_intake_outage(lab, protocol):
    """During an outage the queue spills to disk once its memory part is full: nothing is lost.

    A TCP source is not held back meanwhile: rsyslog slows it down to one message per second from
    queue.lightDelayMark (70% by default), below the 90% at which the queue starts using the disk.
    """
    lab.start_relp_intake()
    lab.start_forwarder(
        [
            {
                "name": "source",
                "protocol": protocol,
                "port": 20516,
                "intake_key": intake_key(5),
                "relp_output": True,
                "queue_size": 2000,
            }
        ]
    )
    lab.send(protocol, [20516], count=1, tag="before-outage")
    wait_for(
        lambda: any("before-outage" in frame for frame in lab.relp_frames()),
        60,
        message="the first message at the RELP intake",
    )

    lab.stop_relp_intake()
    # A steady stream, as from a firewall: 6000 messages in 30 seconds, three times the memory queue.
    # UDP cannot be slowed down: what the queue does not take is lost.
    sender = lab._run(
        "sender",
        "-e",
        "RATE=200",
        "-v",
        f"{HELPERS}:/helpers:ro",
        "--entrypoint",
        "python3",
        lab.image,
        "/helpers/sender.py",
        lab.forwarder,
        protocol,
        "20516",
        "6000",
        "during-outage",
    )
    wait_for(
        lambda: docker("inspect", "-f", "{{.State.Running}}", sender).stdout.strip() == "false",
        60,
        message="the sender to finish",
    )
    # A TCP source held back at 70% of the queue would keep it below the 90% where the disk is used
    spooled = "ls /var/spool/rsyslog | grep -c '^sekoia_source_queue'"
    wait_for(
        lambda: docker("exec", lab.forwarder, "sh", "-c", spooled, check=False).stdout.strip() not in ("", "0"),
        30,
        message="the queue to spill to disk",
    )
    lab.restart_relp_intake()

    def received() -> set[int]:
        return {int(frame.rsplit(" ", 1)[1]) for frame in lab.relp_frames() if "during-outage" in frame}

    with contextlib.suppress(AssertionError):
        wait_for(lambda: len(received()) == 6000, 180, interval=5, message="every message sent during the outage")
    missing = set(range(1, 6001)) - received()
    assert not missing, f"{len(missing)} of 6000 messages lost, first missing: {min(missing)}"
