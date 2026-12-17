"""Checks of the environment and of intakes.yaml, and the messages of their errors."""

import re
from pathlib import Path

import pytest
import yaml
from sekoia_concentrator.config import ConfigError, load_intakes, load_settings
from sekoia_concentrator.spec import Protocol, Region

KEY = "A" * 32


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in ("REGION", "ENDPOINT", "RELP_OUTPUT", "MEMORY_MESSAGES", "DISK_SPACE"):
        monkeypatch.delenv(variable, raising=False)


def errors_of_settings() -> list[str]:
    with pytest.raises(ConfigError) as error:
        load_settings()
    return error.value.lines


def write(tmp_path: Path, content: object) -> Path:
    path = tmp_path / "intakes.yaml"
    path.write_text(content if isinstance(content, str) else yaml.safe_dump(content))
    return path


def errors_of_intakes(tmp_path: Path, content: object) -> list[str]:
    with pytest.raises(ConfigError) as error:
        load_intakes(write(tmp_path, content))
    return error.value.lines


def intake(name: str = "Techno 1", port: object = 20516, **fields: object) -> dict:
    return {"name": name, "protocol": "tcp", "port": port, "intake_key": KEY, **fields}


def test_defaults():
    settings = load_settings()

    assert settings.region == Region.FRA1
    assert settings.target == "intake.sekoia.io"
    assert settings.memory_messages == 100_000
    assert settings.disk_space == "32g"
    assert settings.relp_output is False


@pytest.mark.parametrize(
    ("region", "target"),
    [("fra2", "intake.fra2.sekoia.io"), ("SGP1", "intake.sgp1.sekoia.io"), ("Usa1", "intake.usa1.sekoia.io")],
)
def test_region_selects_the_endpoint_case_insensitively(monkeypatch, region, target):
    monkeypatch.setenv("REGION", region)

    assert load_settings().target == target


def test_other_region_sends_to_endpoint(monkeypatch):
    monkeypatch.setenv("REGION", "other")
    monkeypatch.setenv("ENDPOINT", "syslog.example.org")

    assert load_settings().target == "syslog.example.org"


def test_endpoint_is_ignored_outside_other(monkeypatch):
    monkeypatch.setenv("ENDPOINT", "syslog.example.org")

    assert load_settings().target == "intake.sekoia.io"


@pytest.mark.parametrize(
    ("region", "endpoint", "relp_target"),
    [
        (None, None, "relp.intake.sekoia.io"),
        ("FRA1", None, "relp.intake.sekoia.io"),
        ("FRA2", None, "intake.fra2.sekoia.io"),
        ("MCO1", None, "intake.mco1.sekoia.io"),
        ("UAE1", None, "intake.uae1.sekoia.io"),
        ("USA1", None, "intake.usa1.sekoia.io"),
        ("SGP1", None, "intake.sgp1.sekoia.io"),
        ("OTHER", "intake.example.org", "intake.example.org"),
        ("OTHER", "syslog.example.org", "syslog.example.org"),
        ("OTHER", "intake.sekoia.io", "relp.intake.sekoia.io"),
    ],
)
def test_relp_output_targets_the_relp_host_of_the_region(monkeypatch, region, endpoint, relp_target):
    if region:
        monkeypatch.setenv("REGION", region)
    if endpoint:
        monkeypatch.setenv("ENDPOINT", endpoint)

    assert load_settings().relp_target == relp_target


def test_other_region_needs_an_endpoint(monkeypatch):
    monkeypatch.setenv("REGION", "OTHER")

    assert errors_of_settings() == ["environment variable ENDPOINT is required when REGION is OTHER"]


def test_empty_variables_take_the_default(monkeypatch):
    monkeypatch.setenv("REGION", "")
    monkeypatch.setenv("RELP_OUTPUT", "")

    assert load_settings().region == Region.FRA1


@pytest.mark.parametrize(("value", "expected"), [("True", True), ("1", True), ("False", False), ("no", False)])
def test_relp_output_is_parsed_as_a_boolean(monkeypatch, value, expected):
    monkeypatch.setenv("RELP_OUTPUT", value)

    assert load_settings().relp_output is expected


def test_invalid_variables_are_all_reported(monkeypatch):
    monkeypatch.setenv("REGION", "MARS")
    monkeypatch.setenv("MEMORY_MESSAGES", "0")
    monkeypatch.setenv("DISK_SPACE", "180 GB")
    monkeypatch.setenv("RELP_OUTPUT", "maybe")

    errors = errors_of_settings()

    assert [error.split(":")[0] for error in errors] == [
        "environment variable REGION",
        "environment variable MEMORY_MESSAGES",
        "environment variable DISK_SPACE",
        "environment variable RELP_OUTPUT",
    ]
    assert errors[1] == "environment variable MEMORY_MESSAGES: Input should be greater than or equal to 1"


def test_intakes_are_parsed(tmp_path):
    intakes = load_intakes(
        write(
            tmp_path,
            {
                "intakes": [
                    intake(protocol="TLS"),
                    intake("Techno 2", protocol="udp"),
                    {"name": "Forwarder", "stats": True, "intake_key": KEY, "queue_size": 10},
                ]
            },
        )
    )

    assert [intake.protocol for intake in intakes] == [Protocol.TLS, Protocol.UDP, None]
    assert intakes[0].file_name == "techno_1"
    assert intakes[0].relp_output is None
    assert intakes[0].relp_window_size == 1024
    assert intakes[2].listener is None


@pytest.mark.parametrize("content", ["", "{}\n", "intakes: []\n"])
def test_no_intakes(tmp_path, content):
    assert load_intakes(write(tmp_path, content)) == []


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError) as error:
        load_intakes(tmp_path / "intakes.yaml")

    assert error.value.lines == [f"{tmp_path / 'intakes.yaml'} is missing: mount your intakes.yaml there"]


def test_invalid_yaml(tmp_path):
    [error] = errors_of_intakes(tmp_path, "intakes: [\n")

    assert error.startswith("intakes.yaml is not valid YAML: ")


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ({"intake": []}, "intake: unknown option"),
        ([intake()], "expected a mapping with an intakes list"),
        (
            {"intakes": ["Techno 1"]},
            "intake #1: Input should be a valid dictionary or instance of Intake",
        ),
        ({"intakes": [intake(prot="tcp")]}, "intake 'Techno 1': prot: unknown option"),
        (
            {"intakes": [intake(port=70000)]},
            "intake 'Techno 1': port: Input should be less than or equal to 65535",
        ),
        (
            {"intakes": [intake(protocol="tcpp")]},
            "intake 'Techno 1': protocol: Input should be 'tcp', 'udp' or 'tls'",
        ),
        (
            {"intakes": [intake(debug="True")]},
            "intake 'Techno 1': debug: Input should be a valid boolean",
        ),
        ({"intakes": [{"name": "a", "intake_key": KEY}]}, "intake 'a': protocol and port required"),
        (
            {"intakes": [{"protocol": "tcp", "port": 1, "intake_key": KEY}]},
            "intake #1: name: Field required",
        ),
        (
            {"intakes": [{"name": "Forwarder", "stats": True, "intake_key": KEY, "port": 1, "debug": True}]},
            "intake 'Forwarder': debug, port cannot be set on an entry with stats: true",
        ),
        ([], "expected a mapping with an intakes list"),
        ({"intakes": [intake(port=True)]}, "intake 'Techno 1': port: expected a number, not a boolean"),
        ({"intakes": [intake(queue_size=False)]}, "intake 'Techno 1': queue_size: expected a number, not a boolean"),
        (
            {"intakes": [intake(tls_key_name="../key")]},
            "intake 'Techno 1': tls_key_name: String should match pattern '^[A-Za-z0-9._-]+$'",
        ),
        (
            {"intakes": [intake(intake_key="not-a-valid-key")]},
            "The Intake Key provided for Intake Name Techno 1 is incorrect.",
        ),
    ],
)
def test_invalid_intakes(tmp_path, content, expected):
    assert errors_of_intakes(tmp_path, content) == [f"intakes.yaml: {expected}"]


def test_names_and_listeners_must_be_unique(tmp_path):
    content = {
        "intakes": [
            intake("Techno 1", 20516),
            intake("techno_1", 20517),
            intake("Techno 3", 20516, protocol="tls"),
            intake("Techno 4", 20516, protocol="udp"),
        ]
    }

    assert errors_of_intakes(tmp_path, content) == [
        "intakes.yaml: two intakes are named 'techno_1' once lowercased; two intakes listen on tcp/20516"
    ]


def test_docker_compose_example_is_valid(tmp_path):
    root = Path(__file__).resolve().parents[2]
    example = (root / "docker-compose" / "intakes.yaml").read_text()
    # The example holds placeholders instead of intake keys
    path = write(tmp_path, re.sub(r"INTAKE_KEY_FOR_\w+", KEY, example))

    assert [intake.name for intake in load_intakes(path)] == ["Techno1", "Techno2", "Techno3", "Forwarder"]


def test_invalid_key_of_an_intake_without_name(tmp_path):
    errors = errors_of_intakes(tmp_path, {"intakes": [{"protocol": "tcp", "port": 1, "intake_key": "x"}]})

    assert errors == ["intakes.yaml: intake #1: name: Field required", "intakes.yaml: intake #1: invalid intake key"]


def test_quoted_numbers_are_accepted(tmp_path):
    intakes = load_intakes(write(tmp_path, {"intakes": [intake(port="20516", queue_size="1000")]}))

    assert (intakes[0].port, intakes[0].queue_size) == (20516, 1000)
