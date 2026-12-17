"""Generates the rsyslog configuration from /intakes.yaml at container start."""

import sys
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

from sekoia_concentrator.config import ConfigError, Intake, Settings, load_intakes, load_settings
from sekoia_concentrator.spec import Protocol

INTAKES_FILE = Path("/intakes.yaml")
RSYSLOG_CONF = Path("/etc/rsyslog.conf")
RSYSLOG_D = Path("/etc/rsyslog.d")
EXTENDED_CONF = Path("/extended_conf")
# Certificate authorities that sign the intake: a file the customer mounts, else the system bundle
CUSTOM_CA_FILE = Path("/SEKOIA-IO-intake.pem")
SYSTEM_CA_FILE = Path("/etc/ssl/certs/ca-certificates.crt")

# The templates produce rsyslog configuration, not HTML: nothing to escape
TEMPLATES = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=False)  # noqa: S701


def render_context(intake: Intake, settings: Settings, intake_count: int) -> dict[str, Any]:
    """The variables of the intake templates."""
    context = intake.model_dump()
    context["name"] = intake.file_name
    context["default_queue_size"] = round(settings.memory_messages / intake_count)
    context["endpoint"] = settings.target
    context["relp_endpoint"] = settings.relp_target
    context["env"] = {"DISK_SPACE": settings.disk_space}
    if context["relp_output"] is None:
        context["relp_output"] = settings.relp_output
    # rsyslog spools to disk only once the messages that no worker has taken reach the high water mark
    # (90% of the queue), and a worker waiting for the intake to come back keeps its whole batch. With
    # 8 workers and the default batch of 1024, the queue was full before it reached that mark, and new
    # messages were dropped instead of spooled. Keep every worker's batch within half of the last 10%
    queue_size = intake.queue_size or context["default_queue_size"]
    context["relp_dequeue_batch_size"] = max(1, min(1024, queue_size // (20 * intake.relp_sessions)))
    return context


def generate(settings: Settings, intakes: list[Intake]) -> list[str]:
    """Writes the rsyslog configuration and returns the startup report."""
    ca_file = CUSTOM_CA_FILE if CUSTOM_CA_FILE.exists() else SYSTEM_CA_FILE
    rsyslog_conf = TEMPLATES.get_template("rsyslog.conf.j2").render(
        env={"DISK_SPACE": settings.disk_space}, ca_file=ca_file
    )
    RSYSLOG_CONF.write_text(rsyslog_conf)
    report = [
        f"Region: {settings.region}",
        f"Endpoint: {settings.target}",
        f"CA file: {ca_file}",
        "",
        "These Intakes have been set up",
        "-----------------------------",
    ]
    number = 1
    for intake in intakes:
        context = render_context(intake, settings, len(intakes))
        context["ca_file"] = ca_file
        queue_size = f"Queue size: {intake.queue_size or context['default_queue_size']}"
        if intake.stats:
            report += [
                "Forwarder monitoring is active",
                f"Intake key: {intake.intake_key}",
                queue_size,
                f"Disk space: {settings.disk_space}",
                "",
            ]
            config = TEMPLATES.get_template("stats.conf.j2").render(context)
            (RSYSLOG_D / f"stats_{intake.file_name}.conf").write_text(config)
            continue

        report += [
            f"Intake name: {intake.name}",
            f"Protocol: {intake.protocol}",
            f"Port: {intake.port}",
            f"Intake key: {intake.intake_key}",
            queue_size,
            f"Disk space: {settings.disk_space}",
            f"Output: RELP over TLS, window {intake.relp_window_size}, up to {intake.relp_sessions} sessions"
            if context["relp_output"]
            else "Output: syslog over TCP/TLS",
            "",
        ]
        template = "intake_tls.conf.j2" if intake.protocol == Protocol.TLS else "intake.conf.j2"
        config = TEMPLATES.get_template(template).render(context)
        (RSYSLOG_D / f"{number}_{intake.file_name}.conf").write_text(config)
        number += 1

    # Additional configuration of the customer
    if EXTENDED_CONF.exists():
        report.extend(
            f"Detected an additonal intake defined in file {path.name}"
            for path in sorted(EXTENDED_CONF.iterdir())
            if path.name.endswith(".conf")
        )
    return report


def main() -> None:
    # Check the environment and intakes.yaml both, to report all their problems at once
    errors: list[str] = []
    try:
        settings = load_settings()
    except ConfigError as error:
        errors += error.lines
    try:
        intakes = load_intakes(INTAKES_FILE)
    except ConfigError as error:
        errors += error.lines
    if errors:
        sys.stdout.write("".join(f"ERROR: {line}\n" for line in errors))
        sys.exit(1)
    report = generate(settings, intakes)
    sys.stdout.write("".join(f"{line}\n" for line in report))


if __name__ == "__main__":
    main()
