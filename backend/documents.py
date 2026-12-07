"""The policy wording and the claims manual, split into sections to look up."""

from dataclasses import dataclass

from backend.db import DATA_DIR

DOCUMENTS = {
    "policy_wording": ("Policy wording", DATA_DIR / "policy_wording.md"),
    "claims_manual": ("Claims manual", DATA_DIR / "claims_manual.md"),
}
SEARCH_LINES = 3
LINE_LIMIT = 300


@dataclass(frozen=True)
class Section:
    """One numbered section of a document.

    Parameters
    ----------
    document : str
        The document's name, ``policy_wording`` or ``claims_manual``.
    title : str
        The document's title, such as ``Claims manual``.
    section : int
        The section's number.
    heading : str
        The section's heading, such as ``9. Repeat claims``.
    text : str
        The section's text, without its heading.
    """

    document: str
    title: str
    section: int
    heading: str
    text: str


def sections(document: str) -> list[Section]:
    """Split a document into its numbered sections, at its ``## `` headings.

    Parameters
    ----------
    document : str
        The document's name, ``policy_wording`` or ``claims_manual``.

    Returns
    -------
    list[Section]
        The sections in order. The opening lines before the first section are left
        out.

    Raises
    ------
    KeyError
        If there is no such document.
    """
    title, path = DOCUMENTS[document]
    found = []
    for part in path.read_text().split("\n## ")[1:]:
        heading, _, text = part.partition("\n")
        number = int(heading.split(".", 1)[0])
        found.append(Section(document, title, number, heading.strip(), text.strip()))
    return found


def search(query: str) -> list[dict[str, object]]:
    """Find the sections of both documents that mention a word or phrase.

    The match ignores case. Each section found comes with up to three of its
    lines that mention the query. A line over 300 characters is cut to 300
    around the first match.

    Parameters
    ----------
    query : str
        A word or phrase, such as ``monkey``.

    Returns
    -------
    list[dict[str, object]]
        Each section found: its document, title, number, heading and lines.

    Examples
    --------
    >>> [found["heading"] for found in search("monkey")]
    ['7. Interpretation notes']
    """
    needle = query.lower()
    found = []
    for document in DOCUMENTS:
        for section in sections(document):
            lines = [
                _excerpt(line.strip(), needle)
                for line in section.text.splitlines()
                if needle in line.lower()
            ]
            if lines or needle in section.heading.lower():
                found.append(
                    {
                        "document": section.document,
                        "title": section.title,
                        "section": section.section,
                        "heading": section.heading,
                        "lines": lines[:SEARCH_LINES],
                    }
                )
    return found


def _excerpt(line: str, needle: str) -> str:
    """Cut a long line around the first match, at word boundaries, marking the cuts."""
    if len(line) <= LINE_LIMIT:
        return line
    start = max(0, line.lower().index(needle) - LINE_LIMIT // 3)
    if start > 0:
        start = line.rfind(" ", 0, start) + 1
    end = start + LINE_LIMIT
    space = line.rfind(" ", start, end)
    if end < len(line) and space > start:
        end = space
    before = "... " if start > 0 else ""
    after = " ..." if end < len(line) else ""
    return before + line[start:end] + after
