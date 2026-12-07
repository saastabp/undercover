"""Write the API's OpenAPI schema to ``backend/openapi.json``.

The dashboard's API types are generated from that file, so run this after
changing an operation or a model::

    uv run -m backend.openapi

A test fails while the file is out of date.
"""

import json
from pathlib import Path

from backend.main import app

SCHEMA_FILE = Path(__file__).parent / "openapi.json"


def render() -> str:
    """Render the app's OpenAPI schema as the committed file holds it.

    Returns
    -------
    str
        The schema as JSON, indented by two spaces, ending with a newline.
    """
    return json.dumps(app.openapi(), indent=2) + "\n"


def main() -> None:
    """Write the schema to ``backend/openapi.json``, and say where."""
    SCHEMA_FILE.write_text(render())
    print(f"Wrote the OpenAPI schema to {SCHEMA_FILE}")


if __name__ == "__main__":
    main()
