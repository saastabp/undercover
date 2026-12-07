from typing import get_args

import pytest

from backend import documents
from backend.schemas import DocumentName


def test_the_sections_of_the_manual_and_the_wording(client):
    manual = client.get("/api/documents/claims_manual/sections").json()
    assert len(manual) == 14
    assert manual[8] == {"section": 9, "heading": "9. Repeat claims"}
    wording = client.get("/api/documents/policy_wording/sections").json()
    assert len(wording) == 12
    assert wording[2] == {"section": 3, "heading": "3. Trip Delay"}


def test_read_one_section(client):
    section = client.get("/api/documents/claims_manual/sections/9").json()
    assert section["document"] == "claims_manual"
    assert section["title"] == "Claims manual"
    assert section["section"] == 9
    assert section["heading"] == "9. Repeat claims"
    assert section["text"].startswith("Before deciding any claim")
    assert "## " not in section["text"]


@pytest.mark.parametrize(
    ("path", "detail"),
    [
        ("/api/documents/claims_manual/sections/15", "Section 15 of claims_manual"),
        ("/api/documents/evals/sections", "Document evals"),
        ("/api/documents/evals/sections/1", "Document evals"),
    ],
)
def test_unknown_sections_and_documents_are_404(client, path, detail):
    response = client.get(path)
    assert response.status_code == 404
    assert response.json() == {"detail": f"{detail} not found"}


def test_search_finds_the_rule_on_wild_animals(client):
    found = client.get("/api/documents/search", params={"query": "monkey"}).json()
    assert [(f["document"], f["heading"]) for f in found] == [
        ("claims_manual", "7. Interpretation notes")
    ]
    [line] = found[0]["lines"]
    assert "Monkeys" in line
    assert line.startswith("... ")
    assert line.endswith(" ...")
    assert len(line) <= documents.LINE_LIMIT + 8
    core = line.removeprefix("... ").removesuffix(" ...")
    whole = documents.sections("claims_manual")[6].text
    paragraph = next(p for p in whole.splitlines() if core in p)
    start = paragraph.index(core)
    end = start + len(core)
    assert paragraph[start - 1] == " "
    assert paragraph[end] == " "


def test_search_ignores_case_and_matches_headings(client):
    found = client.get("/api/documents/search", params={"query": "REPEAT CLAIMS"})
    headings = [f["heading"] for f in found.json()]
    assert "9. Repeat claims" in headings


def test_search_keeps_at_most_three_lines_a_section(client):
    found = client.get("/api/documents/search", params={"query": "the"}).json()
    assert {f["document"] for f in found} == {"policy_wording", "claims_manual"}
    assert all(len(f["lines"]) <= documents.SEARCH_LINES for f in found)


def test_search_needs_a_query(client):
    assert client.get("/api/documents/search").status_code == 422
    assert client.get("/api/documents/search", params={"query": "a"}).status_code == (
        422
    )


def test_only_the_wording_and_the_manual_are_documents():
    assert {path.name for _, path in documents.DOCUMENTS.values()} == {
        "policy_wording.md",
        "claims_manual.md",
    }


def test_every_document_name_has_a_document():
    assert list(documents.DOCUMENTS) == list(get_args(DocumentName))


def test_a_short_line_is_returned_whole():
    assert documents._excerpt("Meals without receipts", "meals") == (
        "Meals without receipts"
    )
