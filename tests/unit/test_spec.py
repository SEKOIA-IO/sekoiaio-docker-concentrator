"""The files generated from forwarder.yaml are up to date, and the generator checks the spec."""

import runpy
import shutil
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
GENERATOR = runpy.run_path(str(ROOT / "scripts" / "generate_spec.py"))


def test_generated_files_are_up_to_date():
    for path, content in GENERATOR["render"]().items():
        assert (ROOT / path).read_text() == content, f"{path} is stale: run uv run python scripts/generate_spec.py"


def test_main_writes_the_generated_files(tmp_path):
    shutil.copy(ROOT / "forwarder.yaml", tmp_path / "forwarder.yaml")

    GENERATOR["main"](tmp_path)

    for path in ("image/sekoia_concentrator/spec.py", "docs/configuration.md"):
        assert (tmp_path / path).read_text() == (ROOT / path).read_text()


@pytest.mark.parametrize(
    ("option", "message"),
    [
        ({"type": "str", "required": True, "default": "x"}, "a required option has no default"),
        ({"type": "str", "minimum": 1}, "minimum and maximum apply to int options only"),
        ({"type": "int", "pattern": "^a"}, "pattern applies to str options only"),
        ({"type": "float"}, "Input should be 'str', 'int', 'bool', 'region' or 'protocol'"),
    ],
)
def test_inconsistent_options_are_refused(tmp_path, option, message):
    spec = yaml.safe_load((ROOT / "forwarder.yaml").read_text())
    spec["intake"]["broken"] = {"description": "An option", **option}
    (tmp_path / "forwarder.yaml").write_text(yaml.safe_dump(spec))

    with pytest.raises(ValidationError, match=message):
        GENERATOR["render"](tmp_path)


@pytest.mark.parametrize(
    ("option", "expected"),
    [
        ({"type": "int"}, "| `broken` | integer |"),
        ({"type": "int", "minimum": 0}, "| `broken` | integer, at least 0 |"),
        ({"type": "str"}, "| `broken` | string |"),
        ({"type": "str", "default": "a|b"}, "| `a|b` |"),
        ({"type": "bool", "description": "Pipes | escaped"}, "Pipes \\| escaped"),
    ],
)
def test_documentation_of_each_kind_of_option(tmp_path, option, expected):
    spec = yaml.safe_load((ROOT / "forwarder.yaml").read_text())
    spec["intake"]["broken"] = {"description": "An option", **option}
    (tmp_path / "forwarder.yaml").write_text(yaml.safe_dump(spec))

    assert expected in GENERATOR["render"](tmp_path)["docs/configuration.md"]
