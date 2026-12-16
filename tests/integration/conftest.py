"""Fixtures that run the Forwarder image in Docker next to a fake intake and syslog senders.

The image under test is taken from CONCENTRATOR_IMAGE (default: sekoiaio-docker-concentrator:test).
"""

import os
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
lazy from collections.abc import Iterator

import pytest
import yaml

IMAGE = os.environ.get("CONCENTRATOR_IMAGE", "sekoiaio-docker-concentrator:test")
HELPERS = Path(__file__).parent / "helpers"
INTAKE_HOST = "intake.sekoia.io"  # endpoint of the default region, FRA1
RELP_HOST = f"relp.{INTAKE_HOST}"


def docker(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], check=check, capture_output=True, text=True)


def intake_key(n: int) -> str:
    return f"KEY{n:029d}"


def wait_for(condition, timeout: float, interval: float = 1.0, message: str = "condition"):
    deadline = time.monotonic() + timeout
    while True:
        result = condition()
        if result:
            return result
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out after {timeout}s waiting for {message}")
        time.sleep(interval)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Starts each slow test at once, on its own worker.

    pytest-xdist hands each worker two consecutive tests to start with: put each slow test
    first in its pair, the other one fast.
    """
    slow = [item for item in items if item.get_closest_marker("slow")]
    fast = [item for item in items if not item.get_closest_marker("slow")]
    paired = [test for pair in zip(slow, fast, strict=False) for test in pair]
    items[:] = paired + slow[len(fast) :] + fast[len(slow) :]


@pytest.fixture(scope="session")
def image() -> str:
    if docker("image", "inspect", IMAGE, check=False).returncode != 0:
        pytest.fail(f"image {IMAGE} not found: build it with `docker build -f image/Dockerfile -t {IMAGE} .`")
    return IMAGE


@pytest.fixture(scope="session")
def certs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A CA, the fake intake's certificate signed by it, and a self-signed certificate for TLS inputs."""
    directory = tmp_path_factory.mktemp("certs")

    def openssl(*args: str) -> None:
        subprocess.run(["openssl", *args], check=True, capture_output=True, cwd=directory)

    openssl(
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-days",
        "2",
        "-subj",
        "/CN=test-ca",
        "-keyout",
        "ca.key",
        "-out",
        "ca.crt",
    )
    openssl(
        "req",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-subj",
        f"/CN={INTAKE_HOST}",
        "-keyout",
        "intake.key",
        "-out",
        "intake.csr",
    )
    (directory / "intake.ext").write_text(f"subjectAltName=DNS:{INTAKE_HOST},DNS:{RELP_HOST}\n")
    openssl(
        "x509",
        "-req",
        "-in",
        "intake.csr",
        "-CA",
        "ca.crt",
        "-CAkey",
        "ca.key",
        "-CAcreateserial",
        "-days",
        "2",
        "-extfile",
        "intake.ext",
        "-out",
        "intake.crt",
    )
    openssl(
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-days",
        "2",
        "-subj",
        "/CN=forwarder",
        "-keyout",
        "server.key",
        "-out",
        "server.crt",
    )
    for path in directory.iterdir():
        path.chmod(0o644)
    return directory


def render_config(
    image: str,
    tmp_path: Path,
    intakes: list[dict],
    env: dict[str, str] | None = None,
    validate: bool = False,
    command: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Runs the configuration generator in the image and prints the generated rsyslog configuration.

    With COMMAND, runs that shell command in the container instead.
    """
    intakes_file = tmp_path / "intakes.yaml"
    intakes_file.write_text(yaml.safe_dump({"intakes": intakes}))
    intakes_file.chmod(0o644)
    command = command or "python3 -m sekoia_concentrator >/dev/null && cat /etc/rsyslog.conf /etc/rsyslog.d/*.conf"
    if validate:
        command += " >/dev/null && rsyslogd -N1"
    env_args = [arg for key, value in (env or {}).items() for arg in ("-e", f"{key}={value}")]
    return docker(
        "run",
        "--rm",
        "--network",
        "none",
        *env_args,
        "-v",
        f"{intakes_file}:/intakes.yaml:ro",
        "-v",
        f"{tmp_path}:/certs:ro",
        "--entrypoint",
        "sh",
        image,
        "-c",
        command,
        check=False,
    )


@dataclass
class Lab:
    """A Docker network holding a fake intake, a Forwarder and syslog senders."""

    image: str
    certs: Path
    tmp_path: Path
    name: str = field(default_factory=lambda: f"concentrator-test-{uuid.uuid4().hex[:8]}")
    containers: list[str] = field(default_factory=list)
    forwarder: str = ""

    def start(self) -> None:
        # Internal: no route out of the lab, so a Forwarder can never reach the real intake
        docker("network", "create", "--internal", self.name)
        intake = self._run(
            "intake",
            "--network-alias",
            INTAKE_HOST,
            "-v",
            f"{self.certs}:/certs:ro",
            "-v",
            f"{HELPERS}:/helpers:ro",
            "--entrypoint",
            "python3",
            self.image,
            "-u",
            "/helpers/fake_intake.py",
        )
        wait_for(lambda: "LISTEN" in docker("logs", intake).stdout, 30, message="the fake intake")
        self.intake = intake

    def start_relp_intake(self) -> None:
        """Starts a fake RELP intake: rsyslog with imrelp over TLS, printing each message it receives."""
        self.relp_intake = self._run(
            "relp-intake",
            "--network-alias",
            RELP_HOST,
            "-v",
            f"{self.certs}:/certs:ro",
            "-v",
            f"{HELPERS}:/helpers:ro",
            "--entrypoint",
            "rsyslogd",
            self.image,
            "-n",
            "-f",
            "/helpers/relp_intake.conf",
            "-i",
            "/tmp/rsyslogd.pid",  # noqa: S108 (inside the container)
        )
        self.wait_relp_intake()

    def wait_relp_intake(self) -> None:
        script = "awk '$2 ~ /:2CFA$/ && $4 == \"0A\"' /proc/net/tcp /proc/net/tcp6"
        wait_for(
            lambda: docker("exec", self.relp_intake, "sh", "-c", script, check=False).stdout.strip(),
            30,
            message="the fake RELP intake to listen",
        )

    def stop_relp_intake(self) -> None:
        """Takes the RELP intake down: its name still resolves, to a container that refuses connections."""
        docker("stop", "-t", "0", self.relp_intake)
        self.relp_intake_down = self._run(
            "relp-intake-down", "--network-alias", RELP_HOST, "--entrypoint", "sleep", self.image, "infinity"
        )

    def restart_relp_intake(self) -> None:
        docker("rm", "-f", self.relp_intake_down)
        docker("start", self.relp_intake)
        self.wait_relp_intake()

    def relp_frames(self) -> list[str]:
        return [
            line[len("FRAME ") :]
            for line in docker("logs", self.relp_intake).stdout.splitlines()
            if line.startswith("FRAME ")
        ]

    def stop(self) -> None:
        for container in self.containers:
            docker("rm", "-f", container, check=False)
        docker("network", "rm", self.name, check=False)

    def _run(self, role: str, *args: str) -> str:
        container = f"{self.name}-{role}"
        self.containers.append(container)
        docker("run", "-d", "--name", container, "--network", self.name, *args)
        return container

    def start_forwarder(self, intakes: list[dict], *, ulimit: str | None = None) -> str:
        intakes_file = self.tmp_path / "intakes.yaml"
        intakes_file.write_text(yaml.safe_dump({"intakes": intakes}))
        intakes_file.chmod(0o644)
        ulimit_args = ["--ulimit", f"nofile={ulimit}"] if ulimit else []
        self.forwarder = self._run(
            "forwarder",
            *ulimit_args,
            "-v",
            f"{intakes_file}:/intakes.yaml:ro",
            "-v",
            f"{self.certs}/ca.crt:/etc/ssl/certs/ca-certificates.crt:ro",
            "-v",
            f"{self.certs}:/certs:ro",
            self.image,
        )
        for intake in intakes:
            if "port" in intake:
                self.wait_listening(intake["port"], "udp" if intake["protocol"] == "udp" else "tcp")
        return self.forwarder

    def wait_listening(self, port: int, protocol: str) -> None:
        tables = f"/proc/net/{protocol} /proc/net/{protocol}6"
        state = "07" if protocol == "udp" else "0A"
        script = f"awk '$2 ~ /:{port:04X}$/ && $4 == \"{state}\"' {tables}"
        wait_for(
            lambda: docker("exec", self.forwarder, "sh", "-c", script, check=False).stdout.strip(),
            30,
            message=f"the Forwarder to listen on {protocol}/{port}",
        )

    def send(self, protocol: str, ports: list[int], count: int, tag: str) -> None:
        """Sends COUNT lines to each port and returns once they are written."""
        docker(
            "run",
            "--rm",
            "--network",
            self.name,
            "-v",
            f"{HELPERS}:/helpers:ro",
            "--entrypoint",
            "python3",
            self.image,
            "/helpers/sender.py",
            self.forwarder,
            protocol,
            ",".join(map(str, ports)),
            str(count),
            tag,
        )

    def start_sender(
        self, role: str, protocol: str, ports: list[int], count: int, tag: str, hold_seconds: float
    ) -> str:
        """Starts a sender that keeps its connections open, idle for HOLD_SECONDS, then sends again."""
        return self._run(
            role,
            "-v",
            f"{HELPERS}:/helpers:ro",
            "--entrypoint",
            "python3",
            self.image,
            "/helpers/sender.py",
            self.forwarder,
            protocol,
            ",".join(map(str, ports)),
            str(count),
            tag,
            str(hold_seconds),
        )

    def crash(self, container: str) -> None:
        """Removes a container without letting it close its connections (no FIN, no RST)."""
        docker("network", "disconnect", self.name, container)
        docker("rm", "-f", container)

    def frames(self) -> list[str]:
        return [
            line[len("FRAME ") :]
            for line in docker("logs", self.intake).stdout.splitlines()
            if line.startswith("FRAME ")
        ]

    def wait_frames(self, predicate, expected: int, timeout: float) -> list[str]:
        return wait_for(
            lambda: (
                (matching := [f for f in self.frames() if predicate(f)]) and len(matching) >= expected and matching
            ),
            timeout,
            message=f"{expected} frames at the intake",
        )

    def logs(self, container: str | None = None) -> str:
        result = docker("logs", container or self.forwarder)
        return result.stdout + result.stderr

    def open_files(self) -> int:
        return int(docker("exec", self.forwarder, "sh", "-c", "ls /proc/1/fd | wc -l").stdout)


@pytest.fixture
def lab(image: str, certs: Path, tmp_path: Path) -> Iterator[Lab]:
    lab = Lab(image=image, certs=certs, tmp_path=tmp_path)
    try:
        lab.start()
        yield lab
    finally:
        lab.stop()
