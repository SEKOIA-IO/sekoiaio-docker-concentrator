#!/usr/bin/env python

import os
import re

import yaml
from jinja2 import Environment, FileSystemLoader


def is_intake_key(intake_key: str) -> re.Match[str] | None:
    pattern = "^[a-zA-Z0-9]{16}"
    return re.search(pattern, intake_key)


def activate_monitoring(item: dict[str, str]) -> None:
    to_print.append("Forwarder monitoring is active")
    to_print.append("Intake key: " + str(item["intake_key"]))
    to_print.append("Queue size: " + str(item["queue_size"]) if "queue_size" in item else "Queue size: " + str(item["default_queue_size"]))
    to_print.append("Disk space: " + str(os.getenv("DISK_SPACE", "32g")))
    to_print.append("")
    config = template_stats.render(item, env=os.environ)
    filename = f"/etc/rsyslog.d/stats_{item['name']}.conf"
    with open(filename, "w") as f:
        f.write(config)

# Generate main rsyslog config file
filename = "/etc/rsyslog.conf"
with open(filename, "w") as f:
        f.write(Environment(loader=FileSystemLoader(".")).get_template("rsyslog.conf").render(env=os.environ))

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
region = os.getenv("REGION")
if region:
    region = region.lower()

if region in ["fra2", "mco1", "uae1", "usa1", "sgp1"]:
    endpoint = f"intake.{region}.sekoia.io"
elif region == "other":
    endpoint = os.getenv("ENDPOINT")
else:
    endpoint = "intake.sekoia.io"

i = 1
to_print = []
to_print.append("Region: " + str(os.getenv("REGION")))
to_print.append("Endpoint: " + str(endpoint))
to_print.append("")
to_print.append("These Intakes have been set up")
to_print.append("-----------------------------")

default_relp_output = bool(os.getenv("RELP_OUTPUT"))

# Generate one file per intake
for item in data.get("intakes", []):
    if not is_intake_key(item["intake_key"]):
        print(
            f"ERROR: The Intake Key provided for Intake Name {item['name']} is incorrect. Exiting..."
        )
        exit(1)

    item["default_queue_size"] = round(int(os.getenv("MEMORY_MESSAGES", 100000)) / len(data.get("intakes")))
    item["endpoint"] = endpoint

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
    to_print.append("Disk space: " + str(os.getenv("DISK_SPACE", "32g")))
    if item["relp_output"]:
        to_print.append(f"Output: RELP over TLS, window {item['relp_window_size']}, up to {item['relp_sessions']} sessions")
    else:
        to_print.append("Output: syslog over TCP/TLS")
    to_print.append("")

    if item["protocol"].lower() == "tls":
        config = template_tls.render(item, env=os.environ)
    else:
        config = template.render(item, env=os.environ)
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
