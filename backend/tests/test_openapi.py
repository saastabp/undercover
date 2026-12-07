import json

from backend import openapi
from backend.main import app

# FastAPI's own schemas for a 422, which aren't ours to change.
FASTAPI_SCHEMAS = {"HTTPValidationError", "ValidationError"}


def ok_bodies():
    """Each operation's ID and the schema of its 200 response's body."""
    for item in app.openapi()["paths"].values():
        for operation in item.values():
            content = operation["responses"]["200"]["content"]
            yield operation["operationId"], content["application/json"]["schema"]


def test_the_committed_schema_is_current():
    assert openapi.SCHEMA_FILE.read_text() == openapi.render(), (
        "backend/openapi.json is out of date: run `uv run -m backend.openapi`"
    )


def test_the_schema_is_written_to_its_file(tmp_path, monkeypatch, capsys):
    path = tmp_path / "openapi.json"
    monkeypatch.setattr(openapi, "SCHEMA_FILE", path)
    openapi.main()
    assert json.loads(path.read_text()) == app.openapi()
    assert capsys.readouterr().out == f"Wrote the OpenAPI schema to {path}\n"


def test_every_operation_answers_with_a_named_schema():
    for operation_id, body in ok_bodies():
        if operation_id == "get_current_run":
            assert body["anyOf"] == [
                {"$ref": "#/components/schemas/Run"},
                {"type": "null"},
            ]
        elif body.get("type") == "array":
            assert set(body["items"]) == {"$ref"}, operation_id
        else:
            assert set(body) == {"$ref"}, operation_id


def test_every_field_of_every_schema_is_required():
    schemas = app.openapi()["components"]["schemas"]
    for name, schema in schemas.items():
        if name not in FASTAPI_SCHEMAS:
            assert set(schema["required"]) == set(schema["properties"]), name
