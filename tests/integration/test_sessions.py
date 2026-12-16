"""Input sessions whose sender vanished are closed, live idle ones are kept.

A sender that crashes or loses its network never closes its TCP sessions. Without
keepalive, each one holds a file descriptor forever, until the container reaches its
open-file limit and the Forwarder can no longer reconnect to the intake.
"""

from conftest import intake_key, wait_for

PORTS = [20516, 20517, 20518, 20519, 20520]
KEEPALIVE_DEADLINE = 150  # keepalive closes a dead session after 60 s idle + 3 probes 10 s apart
# The live sender starts idling a few seconds before the crash: it stays idle well past the
# 90 s keepalive takes to close the crashed sender's sessions
LIVE_IDLE = 120


def test_sessions_of_a_vanished_sender_are_closed_and_live_ones_kept(lab):
    lab.start_forwarder(
        [
            {"name": f"source {n}", "protocol": "tcp", "port": port, "intake_key": intake_key(n)}
            for n, port in enumerate(PORTS, start=1)
        ]
    )
    live = lab.start_sender("live", "tcp", PORTS, count=1, tag="live", hold_seconds=LIVE_IDLE)
    crashed = lab.start_sender("crashed", "tcp", PORTS, count=1, tag="crashed", hold_seconds=3600)
    lab.wait_frames(lambda frame: frame.endswith(("] live 1", "] crashed 1")), expected=2 * len(PORTS), timeout=60)
    open_files = lab.open_files()

    lab.crash(crashed)

    wait_for(
        lambda: lab.open_files() <= open_files - len(PORTS),
        KEEPALIVE_DEADLINE,
        interval=5,
        message="the crashed sender's sessions to be closed",
    )
    # The live sender stayed idle longer: its sessions are still open and deliver
    lab.wait_frames(lambda frame: "] live-after-hold 1" in frame, expected=len(PORTS), timeout=60)
    assert live in lab.containers
