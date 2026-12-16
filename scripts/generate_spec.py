"""Generates image/sekoia_concentrator/spec.py and docs/configuration.md from forwarder.yaml.

Run it after changing forwarder.yaml: uv run python scripts/generate_spec.py
"""

import subprocess
import sys
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

ROOT = Path(__file__).resolve().parents[1]
SPEC_FILE = "forwarder.yaml"
SPEC_PY = "image/sekoia_concentrator/spec.py"
CONFIGURATION_MD = "docs/configuration.md"
GENERATED = f"generated from {SPEC_FILE} by scripts/generate_spec.py: do not edit"


class Option(BaseModel):
    """An environment variable or an intake field, as forwarder.yaml describes it."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["str", "int", "bool", "region", "protocol"]
    description: str
    default: str | int | bool | None = None
    required: bool = False
    minimum: int | None = None
    maximum: int | None = None
    pattern: str | None = None
    stats: bool = False

    @model_validator(mode="after")
    def check_consistency(self) -> Option:
        if self.required and self.default is not None:
            raise ValueError("a required option has no default")
        if (self.minimum is not None or self.maximum is not None) and self.type != "int":
            raise ValueError("minimum and maximum apply to int options only")
        if self.pattern is not None and self.type != "str":
            raise ValueError("pattern applies to str options only")
        return self


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    regions: dict[str, str]
    environment: dict[str, Option]
    intake: dict[str, Option]


def load_spec(root: Path = ROOT) -> Spec:
    return Spec.model_validate(yaml.safe_load((root / SPEC_FILE).read_text()))


def python_type(option: Option, *, strict_bool: bool) -> str:
    match option.type:
        case "region":
            annotation = "Annotated[Region, BeforeValidator(_upper)]"
        case "protocol":
            annotation = "Annotated[Protocol, BeforeValidator(_lower)]"
        case "bool":
            annotation = "StrictBool" if strict_bool else "bool"
        case "int" if strict_bool:
            # YAML gives booleans as such: true must not become 1
            annotation = "Annotated[int, BeforeValidator(_not_bool)]"
        case _:
            annotation = option.type
    if not option.required and option.default is None:
        annotation += " | None"
    return annotation


def python_default(option: Option) -> str:
    if option.type == "region":
        return f"Region.{option.default}"
    return repr(option.default)


def python_field(name: str, option: Option, *, strict_bool: bool) -> str:
    arguments = [] if option.required else [f"default={python_default(option)}"]
    if option.minimum is not None:
        arguments.append(f"ge={option.minimum}")
    if option.maximum is not None:
        arguments.append(f"le={option.maximum}")
    if option.pattern is not None:
        arguments.append(f"pattern={option.pattern!r}")
    arguments.append(f"description={option.description!r}")
    return f"    {name}: {python_type(option, strict_bool=strict_bool)} = Field({', '.join(arguments)})"


def render_spec_py(spec: Spec) -> str:
    regions = "\n".join(f"    {region!r}: {endpoint!r}," for region, endpoint in spec.regions.items())
    region_members = "\n".join(f"    {region} = {region!r}" for region in [*spec.regions, "OTHER"])
    environment = "\n".join(
        python_field(name.lower(), option, strict_bool=False) for name, option in spec.environment.items()
    )
    intake = "\n".join(python_field(name, option, strict_bool=True) for name, option in spec.intake.items())
    stats_fields = ", ".join(repr(name) for name, option in spec.intake.items() if option.stats)
    source = f'''"""Configuration options of the Forwarder, {GENERATED}."""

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
REGIONS = {{
{regions}
}}


class Region(StrEnum):
{region_members}


class Protocol(StrEnum):
    TCP = "tcp"
    UDP = "udp"
    TLS = "tls"


class Environment(BaseSettings):
    """Environment variables of the container."""

    model_config = SettingsConfigDict(env_ignore_empty=True)

{environment}


class IntakeFields(BaseModel):
    """Fields of an entry of intakes in intakes.yaml."""

    model_config = ConfigDict(extra="forbid")

{intake}


# The only fields an entry with stats: true can have
STATS_FIELDS = frozenset({{{stats_fields}}})
'''
    return format_python(source)


def format_python(source: str) -> str:
    result = subprocess.run(  # noqa: S603 (runs ruff from this environment)
        [sys.executable, "-m", "ruff", "format", "--stdin-filename", SPEC_PY, "-"],
        input=source,
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
    )
    return result.stdout


def markdown_cell(text: str) -> str:
    return text.replace("|", "\\|")


def markdown_type(option: Option) -> str:
    if option.type == "int":
        if option.minimum is not None and option.maximum is not None:
            return f"integer, {option.minimum} to {option.maximum}"
        return f"integer, at least {option.minimum}" if option.minimum is not None else "integer"
    if option.type == "str":
        return f"string matching `{option.pattern}`" if option.pattern is not None else "string"
    return {"region": "region", "protocol": "`tcp`, `udp` or `tls`", "bool": "boolean"}[option.type]


def markdown_default(option: Option) -> str:
    if option.required:
        return "required"
    if option.default is None:
        return ""
    if isinstance(option.default, bool):
        return f"`{str(option.default).lower()}`"
    return f"`{option.default}`"


def render_configuration_md(spec: Spec) -> str:
    lines = [
        "# Configuration reference",
        "",
        f"<!-- {GENERATED} -->",
        "",
        "The Forwarder checks its configuration at startup. An unknown option or an invalid value stops the container",
        "with an `ERROR:` line that names it.",
        "",
        "## Environment variables",
        "",
        "| Variable | Type | Default | Description |",
        "| --- | --- | --- | --- |",
    ]
    lines.extend(
        f"| `{name}` | {markdown_type(option)} | {markdown_default(option)} | {markdown_cell(option.description)} |"
        for name, option in spec.environment.items()
    )
    lines += ["", "## Regions", "", "| `REGION` | Endpoint |", "| --- | --- |"]
    lines.extend(f"| `{region}` | `{endpoint}` |" for region, endpoint in spec.regions.items())
    lines += [
        "| `OTHER` | `ENDPOINT` |",
        "",
        "## Intakes",
        "",
        "`intakes.yaml` lists the intakes under `intakes`. An entry with `stats: true` sends the Forwarder's health",
        "metrics: it takes only the fields marked in the *Stats* column.",
        "",
        "| Field | Type | Default | Stats | Description |",
        "| --- | --- | --- | --- | --- |",
    ]
    lines.extend(
        f"| `{name}` | {markdown_type(option)} | {markdown_default(option)} | {'yes' if option.stats else ''} "
        f"| {markdown_cell(option.description)} |"
        for name, option in spec.intake.items()
    )
    return "\n".join(lines) + "\n"


def render(root: Path = ROOT) -> dict[str, str]:
    """Returns the content of each generated file, by path relative to the repository root."""
    spec = load_spec(root)
    return {SPEC_PY: render_spec_py(spec), CONFIGURATION_MD: render_configuration_md(spec)}


def main(root: Path = ROOT) -> None:
    for path, content in render(root).items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(content)


if __name__ == "__main__":
    main()
