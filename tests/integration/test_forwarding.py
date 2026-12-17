"""Logs sent to the Forwarder reach the intake, framed and tagged with the intake key."""

import pytest
from conftest import intake_key


@pytest.mark.parametrize("protocol", ["tcp", "udp", "tls"])
def test_logs_are_forwarded_with_the_intake_key(lab, protocol):
    lab.start_forwarder([{"name": "source", "protocol": protocol, "port": 20516, "intake_key": intake_key(7)}])

    lab.send(protocol, [20516], count=5, tag=f"{protocol}-message")

    frames = lab.wait_frames(lambda frame: f"{protocol}-message" in frame, expected=5, timeout=60)
    for n, frame in enumerate(sorted(frames, key=lambda f: int(f.rsplit(" ", 1)[1])), start=1):
        assert frame.startswith("<14>1 ")
        assert frame.endswith(f'LOG [SEKOIA@53288 intake_key="{intake_key(7)}"] {protocol}-message {n}')


def test_each_intake_uses_its_own_key(lab):
    lab.start_forwarder(
        [
            {"name": "first", "protocol": "tcp", "port": 20516, "intake_key": intake_key(1)},
            {"name": "second", "protocol": "tcp", "port": 20517, "intake_key": intake_key(2)},
        ]
    )

    lab.send("tcp", [20516], count=3, tag="to-first")
    lab.send("tcp", [20517], count=3, tag="to-second")

    frames = lab.wait_frames(lambda frame: "to-" in frame, expected=6, timeout=60)
    assert all(f'intake_key="{intake_key(1)}"] to-first' in f for f in frames if "to-first" in f)
    assert all(f'intake_key="{intake_key(2)}"] to-second' in f for f in frames if "to-second" in f)
