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
    assert len(rows) == len(operations) == 35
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
    for page in [*ROOT.glob("*.md"), SCHEMAS / "README.md", *DOCS.rglob("*.md")]:
        for target in re.findall(r"\]\(([^)]+)\)", page.read_text()):
            if not target.startswith(("https://", "http://", "#")):
                assert (page.parent / target.split("#")[0]).exists(), (page, target)


@pytest.mark.parametrize(
    ("page", "index", "method", "path", "status"),
    [
        ("quickstart", 0, "get", "/account", "200"),
        ("account", 0, "get", "/account", "200"),
        ("schedules", 0, "get", "/schedules/day", "200"),
        ("data", 0, "get", "/schedules/day", "200"),
        ("data", 1, "get", "/deadlines", "200"),
        ("data", 2, "patch", "/deadlines/{source}/{id}", "200"),
        ("deadlines", 0, "get", "/deadlines", "200"),
        ("notifications", 0, "get", "/notifications/settings", "200"),
        ("calendar", 0, "get", "/calendar", "200"),
        ("system", 0, "get", "/system/status", "200"),
        ("admin", 0, "post", "/admin/broadcasts", "202"),
        ("donations", 0, "post", "/donations", "200"),
        ("feedback", 0, "post", "/feedback", "202"),
    ],
)
def test_documented_response(page: str, index: int, method: str, path: str, status: str) -> None:
    markdown = (DOCS / "api" / f"{page}.md").read_text()
    blocks = re.findall(r"```json\n(.*?)```", markdown, re.S)
    example = json.loads(blocks[index])
    response = API["paths"]["/v1" + path][method]["responses"][status]
    schema = response["content"]["application/json"]["schema"]
    if page not in {"quickstart", "feedback"}:
        schema = schema["properties"]["data"]
    # Keep local OpenAPI references resolvable when validating a nested example.
    Draft202012Validator({"components": API["components"], **schema}).validate(example)
