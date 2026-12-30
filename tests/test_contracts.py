import json
import re
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator, ValidationError
from openapi_spec_validator import validate

from uth_core.bootstrap.app import create_app

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SCHEMAS = ROOT / "schemas"
API = yaml.safe_load((SCHEMAS / "openapi.yaml").read_text())


def test_api_inventory() -> None:
    validate(API)
    rows = re.findall(
        r"\| (\w+) \| `(/v1/[^`]+)` \| .*? \| (\d+)", (DOCS / "api/index.md").read_text()
    )
    operations = {
        (method.upper(), path): op
        for path, methods in API["paths"].items()
        for method, op in methods.items()
    }
    assert len(rows) == len(operations) == 34
    for method, path, status in rows:
        assert status in operations[method, path]["responses"]


def test_runtime_operations(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg:///test")

    def operations(spec: dict) -> dict:
        return {
            (method, path): (
                op["operationId"],
                sorted(k for k in op["responses"] if k.startswith("2")),
            )
            for path, methods in spec["paths"].items()
            if path.startswith("/v1/")
            for method, op in methods.items()
            if method in {"post", "get", "put", "patch", "delete"}
        }

    assert operations(create_app().openapi()) == operations(API)


def test_delivery() -> None:
    schema = json.loads((SCHEMAS / "delivery.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    frame = (DOCS / "api/sse.md").read_text()
    name = frame.split("event: ")[1].splitlines()[0]
    data = json.loads(frame.split("data: ")[1].splitlines()[0])
    Draft202012Validator(schema).validate(data)
    Draft202012Validator(schema["$defs"][name]).validate(data["payload"])
    expected = re.findall(
        r"^\| ([\w.]+) \| .*? \| Có \|", (DOCS / "api/events.md").read_text(), re.M
    )
    assert set(expected) == set(schema["$defs"])


def test_ack() -> None:
    validator = Draft202012Validator(API["components"]["schemas"]["Ack"])
    examples = re.findall(r"```json\n(.*?)```", (DOCS / "api/ack.md").read_text(), re.S)
    assert len(examples) == 3
    for example in examples:
        validator.validate(json.loads(example))
    with pytest.raises(ValidationError):
        validator.validate({"status": "DELIVERED"})


def test_links() -> None:
    for page in [ROOT / "README.md", *DOCS.rglob("*.md")]:
        for target in re.findall(r"\]\(([^)]+)\)", page.read_text()):
            if not target.startswith(("https://", "http://", "#")):
                assert (page.parent / target.split("#")[0]).exists(), (page, target)
