"""Reads and checks the configuration of the Forwarder: the environment and intakes.yaml.

The options come from spec.py, generated from forwarder.yaml. This module adds the checks that span several
options, and turns validation errors into messages that name the variable, the intake and the field at fault.
"""

from collections import Counter
from typing import Any, Self
lazy from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator
lazy from pydantic_core import ErrorDetails

from sekoia_concentrator.spec import REGIONS, STATS_FIELDS, Environment, IntakeFields, Protocol, Region


class ConfigError(Exception):
    """The configuration is invalid: each line of LINES describes one problem."""

    def __init__(self, lines: list[str]) -> None:
        super().__init__("\n".join(lines))
        self.lines = lines


class Settings(Environment):
    @model_validator(mode="after")
    def check_endpoint(self) -> Self:
        if self.region == Region.OTHER and not self.endpoint:
            raise ValueError("ENDPOINT is required when REGION is OTHER")
        return self

    @property
    def target(self) -> str:
        """Host the events are sent to."""
        return self.endpoint if self.region == Region.OTHER and self.endpoint else REGIONS[self.region]

    @property
    def relp_target(self) -> str:
        """Host the RELP output sends to.

        Every region serves RELP on its intake host, port 11514, but the certificate of FRA1 is for
        relp.intake.sekoia.io.
        """
        return "relp.intake.sekoia.io" if self.target == "intake.sekoia.io" else self.target


class Intake(IntakeFields):
    @model_validator(mode="after")
    def check_fields_of_its_kind(self) -> Self:
        if self.stats:
            if extra := sorted(self.model_fields_set - STATS_FIELDS):
                raise ValueError(f"{', '.join(extra)} cannot be set on an entry with stats: true")
        elif missing := [field for field in ("protocol", "port") if getattr(self, field) is None]:
            raise ValueError(f"{' and '.join(missing)} required")
        return self

    @property
    def listener(self) -> str | None:
        """Transport and port the intake listens on: tcp and tls intakes share the TCP ports."""
        if self.port is None:
            return None
        return f"{'udp' if self.protocol == Protocol.UDP else 'tcp'}/{self.port}"

    @property
    def file_name(self) -> str:
        """Name of the rsyslog queue and files of the intake."""
        return self.name.replace(" ", "_").lower()


class IntakesFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intakes: list[Intake] = []

    @model_validator(mode="after")
    def check_unique(self) -> Self:
        names = Counter(intake.file_name for intake in self.intakes)
        ports = Counter(intake.listener for intake in self.intakes if intake.listener)
        problems = [f"two intakes are named {name!r} once lowercased" for name, count in names.items() if count > 1]
        problems += [f"two intakes listen on {listener}" for listener, count in ports.items() if count > 1]
        if problems:
            raise ValueError("; ".join(problems))
        return self


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        raise ConfigError([f"environment variable {_setting_message(detail)}" for detail in error.errors()]) from None


def load_intakes(path: Path) -> list[Intake]:
    try:
        data = yaml.safe_load(path.read_text())
    except FileNotFoundError:
        raise ConfigError([f"{path} is missing: mount your intakes.yaml there"]) from None
    except yaml.YAMLError as error:
        raise ConfigError([f"{path.name} is not valid YAML: {error}"]) from None
    try:
        return IntakesFile.model_validate({} if data is None else data).intakes
    except ValidationError as error:
        raise ConfigError([f"{path.name}: {_intake_message(detail, data)}" for detail in error.errors()]) from None


def _setting_message(detail: ErrorDetails) -> str:
    if not detail["loc"]:
        return _reason(detail)
    return f"{str(detail['loc'][0]).upper()}: {_reason(detail)}"


def _intake_message(detail: ErrorDetails, data: Any) -> str:  # noqa: ANN401 (the parsed YAML)
    loc = detail["loc"]
    if len(loc) < 2 or loc[0] != "intakes" or not isinstance(loc[1], int):  # noqa: PLR2004 (intakes, index)
        if not loc and detail["type"] == "model_type":
            return "expected a mapping with an intakes list"
        return f"{'.'.join(map(str, loc))}: {_reason(detail)}" if loc else _reason(detail)
    entry = data["intakes"][loc[1]]
    name = entry.get("name") if isinstance(entry, dict) else None
    intake = f"intake {name!r}" if name else f"intake #{loc[1] + 1}"
    field = loc[2] if len(loc) > 2 else None  # noqa: PLR2004 (intakes, index, field)
    if field == "intake_key" and detail["type"] == "string_pattern_mismatch":
        return (
            f"The Intake Key provided for Intake Name {name} is incorrect."
            if name
            else f"{intake}: invalid intake key"
        )
    return f"{intake}: {field}: {_reason(detail)}" if field else f"{intake}: {_reason(detail)}"


def _reason(detail: ErrorDetails) -> str:
    if detail["type"] == "extra_forbidden":
        return "unknown option"
    return detail["msg"].removeprefix("Value error, ")
