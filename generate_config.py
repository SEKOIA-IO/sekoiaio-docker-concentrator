#!/usr/bin/env python

import os
import re
import sys
from typing import Any

import yaml
from jinja2 import Environment, FileSystemLoader
from pydantic import Field, ValidationError, ValidatorFunctionWrapHandler, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment variables of the container. An empty variable counts as unset: the defaults are the ENV of the image."""

    model_config = SettingsConfigDict(env_ignore_empty=True)

    region: str = "FRA1"
    endpoint: str | None = None
    # A string such as "false" or "0" must not turn RELP on: pydantic parses booleans
    relp_output: bool = False
    memory_messages: int = Field(default=100000, ge=1)
    disk_space: str = "32g"

    @field_validator("relp_output", mode="wrap")
    @classmethod
    def keep_relp_on_for_other_words(cls, value: Any, parse: ValidatorFunctionWrapHandler) -> bool:
        """Until 2.7.13 any non-empty value turned RELP on: 2.7.x keeps that for non-booleans, 3.0 rejects them."""
        try:
            return parse(value)
        except ValidationError:
            print(f"WARNING: environment variable RELP_OUTPUT: {value!r} is not a boolean, RELP stays on. "
                  "Set it to true or false: version 3.0 will refuse this value.")
            return True


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        for detail in error.errors():
            name = str(detail["loc"][0]).upper()
            print(f"ERROR: environment variable {name}: {detail['msg']}")
        sys.exit(1)


settings = load_settings()
# The templates read DISK_SPACE from env: give them the validated value, with its default
template_env = {**os.environ, "DISK_SPACE": settings.disk_space}


def is_intake_key(intake_key: str) -> re.Match[str] | None:
    pattern = "^[a-zA-Z0-9]{16}"
    return re.search(pattern, intake_key)


def activate_monitoring(item: dict[str, str]) -> None:
    to_print.append("Forwarder monitoring is active")
    to_print.append("Intake key: " + str(item["intake_key"]))
    to_print.append("Queue size: " + str(item["queue_size"]) if "queue_size" in item else "Queue size: " + str(item["default_queue_size"]))
    to_print.append("Disk space: " + settings.disk_space)
    to_print.append("")
    config = template_stats.render(item, env=template_env)
    filename = f"/etc/rsyslog.d/stats_{item['name']}.conf"
    with open(filename, "w") as f:
        f.write(config)

# Generate main rsyslog config file
filename = "/etc/rsyslog.conf"
with open(filename, "w") as f:
        f.write(Environment(loader=FileSystemLoader(".")).get_template("rsyslog.conf").render(env=template_env))

# Open input config file
with open("intakes.yaml", "r") as fyaml:
    data = yaml.safe_load(fyaml)

# Load jinja template
template = Environment(loader=FileSystemLoader(".")).get_template("template.j2")
template_tls = Environment(loader=FileSystemLoader(".")).get_template("template_tls.j2")
template_stats = Environment(loader=FileSystemLoader(".")).get_template(
    "stats_template.j2"
)

# Identify the region
region = settings.region
if region:
    region = region.lower()

if region in ["fra2", "mco1", "uae1", "usa1", "sgp1"]:
    endpoint = f"intake.{region}.sekoia.io"
elif region == "other":
    endpoint = settings.endpoint
else:
    endpoint = "intake.sekoia.io"

i = 1
to_print = []
to_print.append("Region: " + str(settings.region))
to_print.append("Endpoint: " + str(endpoint))
to_print.append("")
to_print.append("These Intakes have been set up")
to_print.append("-----------------------------")

default_relp_output = settings.relp_output

# Generate one file per intake
for item in data.get("intakes", []):
    if not is_intake_key(item["intake_key"]):
        print(
            f"ERROR: The Intake Key provided for Intake Name {item['name']} is incorrect. Exiting..."
        )
        exit(1)

    item["default_queue_size"] = round(settings.memory_messages / len(data.get("intakes")))
    item["endpoint"] = endpoint
    # Every region serves RELP on its intake host, port 11514; in FRA1 its certificate is for relp.intake.sekoia.io
    item["relp_endpoint"] = "relp.intake.sekoia.io" if endpoint == "intake.sekoia.io" else endpoint

    name_origin = item["name"]
    item["name"] = item["name"].replace(" ", "_").lower()

    if item.get("stats") is not None and item.get("stats") is not False:
        activate_monitoring(item)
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

    to_print.append("Intake name: " + str(name_origin))
    to_print.append("Protocol: " + str(item["protocol"]))
    to_print.append("Port: " + str(item["port"]))
    to_print.append("Intake key: " + str(item["intake_key"]))
    to_print.append("Queue size: " + str(item["queue_size"]) if "queue_size" in item else "Queue size: " + str(item["default_queue_size"]))
    to_print.append("Disk space: " + settings.disk_space)
    if item["relp_output"]:
        to_print.append(f"Output: RELP over TLS, window {item['relp_window_size']}, up to {item['relp_sessions']} sessions")
    else:
        to_print.append("Output: syslog over TCP/TLS")
    to_print.append("")

    if item["protocol"].lower() == "tls":
        config = template_tls.render(item, env=template_env)
    else:
        config = template.render(item, env=template_env)
    filename = f"/etc/rsyslog.d/{i}_{item['name']}.conf"
    with open(filename, "w") as f:
        f.write(config)
    i = i + 1

# Check additional conf
XTENDED_CONF = "/extended_conf/"
if os.path.exists(XTENDED_CONF):
    for file in os.listdir(XTENDED_CONF):
        if file.endswith(".conf"):
            to_print.append(
                "Detected an additonal intake defined in file {}".format(file)
            )

for line in to_print:
    print(line)
