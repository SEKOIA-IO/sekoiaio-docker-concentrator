"""Sends numbered syslog lines to the Forwarder's intake ports.

Usage: sender.py HOST PROTOCOL PORTS COUNT TAG [HOLD_SECONDS]

With RATE in the environment, sends at most RATE lines per second to each port.

PROTOCOL is tcp, udp or tls; PORTS is a comma-separated list. Sends COUNT lines
"<TAG> <n>" to each port. With HOLD_SECONDS, keeps the connections open and idle
for that long, sends COUNT more lines "<TAG>-after-hold <n>", then waits forever.
"""

import os
import socket
import ssl
import sys
import time

host, protocol, ports_arg, count_arg, tag = sys.argv[1:6]
ports = [int(port) for port in ports_arg.split(",")]
count = int(count_arg)
hold_seconds = float(sys.argv[6]) if len(sys.argv) > 6 else None
rate = float(os.environ.get("RATE", "0"))


def connect(port: int) -> socket.socket:
    if protocol == "udp":
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect((host, port))
        return sock
    for _ in range(60):
        try:
            sock = socket.create_connection((host, port), timeout=5)
            break
        except OSError:
            time.sleep(1)
    else:
        raise SystemExit(f"cannot connect to {host}:{port}")
    if protocol == "tls":
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        sock = context.wrap_socket(sock)
    return sock


def send(sockets: dict[int, socket.socket], label: str) -> None:
    for sock in sockets.values():
        start = time.monotonic()
        for n in range(1, count + 1):
            sock.sendall(f"<14>Dec 11 10:00:00 testhost testapp: {label} {n}\n".encode())
            if rate and (delay := start + n / rate - time.monotonic()) > 0:
                time.sleep(delay)


sockets = {port: connect(port) for port in ports}
send(sockets, tag)
if hold_seconds is not None:
    time.sleep(hold_seconds)
    send(sockets, f"{tag}-after-hold")
    while True:
        time.sleep(3600)
