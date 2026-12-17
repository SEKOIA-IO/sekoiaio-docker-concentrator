"""Generates the rsyslog configuration from /intakes.yaml at container start."""

import os
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, FileSystemLoader

INTAKES_FILE = Path("/intakes.yaml")
RSYSLOG_CONF = Path("/etc/rsyslog.conf")
RSYSLOG_D = Path("/etc/rsyslog.d")
EXTENDED_CONF = Path("/extended_conf")
# Certificate authorities that sign the intake: a file the customer mounts, else the system bundle
CUSTOM_CA_FILE = Path("/SEKOIA-IO-intake.pem")
SYSTEM_CA_FILE = Path("/etc/ssl/certs/ca-certificates.crt")
REGIONS_WITH_OWN_ENDPOINT = ("fra2", "mco1", "uae1", "usa1", "sgp1")
INTAKE_KEY = re.compile("^[a-zA-Z0-9]{16}")

# The templates produce rsyslog configuration, not HTML: nothing to escape
TEMPLATES = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=False)  # noqa: S701


def endpoint_of_region(region: str | None, custom_endpoint: str | None) -> str | None:
    region = region.lower() if region else region
    if region in REGIONS_WITH_OWN_ENDPOINT:
        return f"intake.{region}.sekoia.io"
    if region == "other":
        return custom_endpoint
    return "intake.sekoia.io"


def queue_size_line(item: dict[str, Any]) -> str:
    return f"Queue size: {item['queue_size'] if 'queue_size' in item else item['default_queue_size']}"


def write_stats_config(item: dict[str, Any], report: list[str]) -> None:
    report.extend(
        [
            "Forwarder monitoring is active",
            f"Intake key: {item['intake_key']}",
            queue_size_line(item),
            f"Disk space: {os.getenv('DISK_SPACE', '32g')}",
            "",
        ]
    )
    config = TEMPLATES.get_template("stats.conf.j2").render(item, env=os.environ)
    (RSYSLOG_D / f"stats_{item['name']}.conf").write_text(config)


def main() -> None:
    ca_file = CUSTOM_CA_FILE if CUSTOM_CA_FILE.exists() else SYSTEM_CA_FILE
    RSYSLOG_CONF.write_text(TEMPLATES.get_template("rsyslog.conf.j2").render(env=os.environ, ca_file=ca_file))

    with INTAKES_FILE.open() as intakes_file:
        data = yaml.safe_load(intakes_file)

    endpoint = endpoint_of_region(os.getenv("REGION"), os.getenv("ENDPOINT"))
    default_relp_output = bool(os.getenv("RELP_OUTPUT"))
    intakes = data.get("intakes", [])
    report = [
        f"Region: {os.getenv('REGION')}",
        f"Endpoint: {endpoint}",
        f"CA file: {ca_file}",
        "",
        "These Intakes have been set up",
        "-----------------------------",
    ]

    # One file per intake
    number = 1
    for item in intakes:
        if not INTAKE_KEY.search(item["intake_key"]):
            sys.stdout.write(
                f"ERROR: The Intake Key provided for Intake Name {item['name']} is incorrect. Exiting...\n"
            )
            sys.exit(1)

        item["default_queue_size"] = round(int(os.getenv("MEMORY_MESSAGES", "100000")) / len(intakes))
        item["endpoint"] = endpoint

        name_origin = item["name"]
        item["name"] = item["name"].replace(" ", "_").lower()

        if item.get("stats") is not None and item.get("stats") is not False:
            write_stats_config(item, report)
            continue

        item.setdefault("relp_output", default_relp_output)
        if not isinstance(item["relp_output"], bool):
            raise SystemExit(f"Intake {name_origin!r}: relp_output must be a YAML boolean")
        # RELP waits for acknowledgments once this many messages are in flight: its throughput is at most
        # this many messages per round trip, so 128 (the librelp default) caps it at ~500 msg/s at 200 ms
        item.setdefault("relp_window_size", 1024)
        # Each queue worker opens its own RELP session. rsyslog starts extra workers only while the queue
        # holds a backlog and stops them once it is drained, so idle intakes keep a single session
        item.setdefault("relp_sessions", 8)
        # rsyslog spools to disk only once the messages that no worker has taken reach the high water mark
        # (90% of the queue), and a worker waiting for the intake to come back keeps its whole batch. With
        # 8 workers and the default batch of 1024, the queue was full before it reached that mark, and new
        # messages were dropped instead of spooled. Keep every worker's batch within half of the last 10%
        queue_size = int(item.get("queue_size") or item["default_queue_size"])
        item["relp_dequeue_batch_size"] = max(1, min(1024, queue_size // (20 * int(item["relp_sessions"]))))

        report.extend(
            [
                f"Intake name: {name_origin}",
                f"Protocol: {item['protocol']}",
                f"Port: {item['port']}",
                f"Intake key: {item['intake_key']}",
                queue_size_line(item),
                f"Disk space: {os.getenv('DISK_SPACE', '32g')}",
            ]
        )
        if item["relp_output"]:
            report.append(
                f"Output: RELP over TLS, window {item['relp_window_size']}, up to {item['relp_sessions']} sessions"
            )
        else:
            report.append("Output: syslog over TCP/TLS")
        report.append("")

        template = "intake_tls.conf.j2" if item["protocol"].lower() == "tls" else "intake.conf.j2"
        config = TEMPLATES.get_template(template).render(item, env=os.environ, ca_file=ca_file)
        (RSYSLOG_D / f"{number}_{item['name']}.conf").write_text(config)
        number += 1

    # Additional configuration of the customer
    if EXTENDED_CONF.exists():
        report.extend(
            f"Detected an additonal intake defined in file {path.name}"
            for path in EXTENDED_CONF.iterdir()
            if path.name.endswith(".conf")
        )

    sys.stdout.write("".join(f"{line}\n" for line in report))


if __name__ == "__main__":
    main()
