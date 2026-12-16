"""Configuration options of the Forwarder, generated from forwarder.yaml by scripts/generate_spec.py: do not edit."""

# ruff: noqa: E501

from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictBool
from pydantic_settings import BaseSettings, SettingsConfigDict


def _not_bool(value: Any) -> Any:  # noqa: ANN401 (validators receive any input)
    if isinstance(value, bool):
        raise ValueError("expected a number, not a boolean")
    return value


def _upper(value: Any) -> Any:  # noqa: ANN401
    return value.upper() if isinstance(value, str) else value


def _lower(value: Any) -> Any:  # noqa: ANN401
    return value.lower() if isinstance(value, str) else value


# Endpoint of each region
REGIONS = {
    "FRA1": "intake.sekoia.io",
    "FRA2": "intake.fra2.sekoia.io",
    "MCO1": "intake.mco1.sekoia.io",
    "UAE1": "intake.uae1.sekoia.io",
    "USA1": "intake.usa1.sekoia.io",
    "SGP1": "intake.sgp1.sekoia.io",
}


class Region(StrEnum):
    FRA1 = "FRA1"
    FRA2 = "FRA2"
    MCO1 = "MCO1"
    UAE1 = "UAE1"
    USA1 = "USA1"
    SGP1 = "SGP1"
    OTHER = "OTHER"


class Protocol(StrEnum):
    TCP = "tcp"
    UDP = "udp"
    TLS = "tls"


class Environment(BaseSettings):
    """Environment variables of the container."""

    model_config = SettingsConfigDict(env_ignore_empty=True)

    region: Annotated[Region, BeforeValidator(_upper)] = Field(
        default=Region.FRA1,
        description="Region of your Sekoia.io community, case-insensitive. `OTHER` sends the events to `ENDPOINT`.",
    )
    endpoint: str | None = Field(
        default=None,
        pattern="^[A-Za-z0-9.-]+$",
        description="Host to send the events to. Required when `REGION` is `OTHER`, ignored otherwise.",
    )
    memory_messages: int = Field(
        default=100000,
        ge=1,
        description="Messages kept in memory, shared between the intakes that have no `queue_size`.",
    )
    disk_space: str = Field(
        default="32g",
        pattern="^[0-9]+[kKmMgGtTpPeE]?$",
        description="Disk space each intake queue can use once its memory part is full, with an optional rsyslog size suffix: `k`, `m`, `g`, `t`, `p`, `e` (powers of 1000) or `K`, `M`, `G`, `T`, `P`, `E` (powers of 1024).",
    )
    relp_output: bool = Field(
        default=False,
        description="Send the events of the intakes without `relp_output` with RELP over TLS (port 11514) instead of syslog over TLS (port 10514). Accepts `true`, `false`, `1`, `0`, `yes`, `no`, `on`, `off`.",
    )


class IntakeFields(BaseModel):
    """Fields of an entry of intakes in intakes.yaml."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        pattern='^[^/"\\\\]+$',
        description='Name of the intake. Lowercased with spaces replaced by `_`, it names the rsyslog queue and files: it must be unique, and cannot contain `/`, `"` or `\\`.',
    )
    intake_key: str = Field(pattern="^[a-zA-Z0-9]{16}", description="Intake key of the intake in Sekoia.io.")
    protocol: Annotated[Protocol, BeforeValidator(_lower)] | None = Field(
        default=None,
        description="How the sources send their events to the Forwarder: `tcp`, `udp` or `tls`, case-insensitive. Required except with `stats`. `tls` needs a certificate in `/certs`.",
    )
    port: Annotated[int, BeforeValidator(_not_bool)] | None = Field(
        default=None,
        ge=1,
        le=65535,
        description="Port the Forwarder listens on for this intake. Required except with `stats`. Unique per transport: `tcp` and `tls` intakes share the TCP ports.",
    )
    tls_key_name: str = Field(
        default="server",
        pattern="^[A-Za-z0-9._-]+$",
        description="With `protocol` `tls`, the private key of the Forwarder is `/certs/<tls_key_name>.key`.",
    )
    tls_cert_name: str = Field(
        default="server",
        pattern="^[A-Za-z0-9._-]+$",
        description="With `protocol` `tls`, the certificate of the Forwarder is `/certs/<tls_cert_name>.crt`.",
    )
    tls_ca_name: str = Field(
        default="server",
        pattern="^[A-Za-z0-9._-]+$",
        description="With `protocol` `tls`, the CA certificate is `/certs/<tls_ca_name>.crt`.",
    )
    queue_size: Annotated[int, BeforeValidator(_not_bool)] | None = Field(
        default=None,
        ge=1,
        description="Messages kept in memory for this intake, instead of its share of `MEMORY_MESSAGES`.",
    )
    debug: StrictBool = Field(default=False, description="Print every message the intake receives and sends.")
    relp_output: StrictBool | None = Field(
        default=None,
        description="Send the events of this intake with RELP over TLS (`true`) or syslog over TLS (`false`). Defaults to `RELP_OUTPUT`.",
    )
    relp_window_size: Annotated[int, BeforeValidator(_not_bool)] = Field(
        default=1024,
        ge=1,
        description="RELP messages sent before the Forwarder waits for an acknowledgment. Caps the throughput at this many messages per round trip to Sekoia.io.",
    )
    relp_sessions: Annotated[int, BeforeValidator(_not_bool)] = Field(
        default=8,
        ge=1,
        description="RELP sessions the intake opens in parallel to drain a backlog. Messages sent in parallel sessions can reach Sekoia.io out of order.",
    )
    stats: StrictBool = Field(
        default=False,
        description="Send the Forwarder's health metrics to this intake, of the `Sekoia.io Forwarder Logs` format, instead of receiving events.",
    )


# The only fields an entry with stats: true can have
STATS_FIELDS = frozenset({"name", "intake_key", "queue_size", "stats"})
