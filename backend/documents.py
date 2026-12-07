"""The documents the backend serves.

The policy wording and the claims manual are split into sections to look up.
The agents' instructions are served whole.
"""

from pathlib import Path
from typing import TypeGuard

from backend.db import DATA_DIR
from backend.schemas import DocumentName, Instructions, SearchMatch, Section

DOCUMENTS: dict[DocumentName, tuple[str, Path]] = {
    "policy_wording": ("Policy wording", DATA_DIR / "policy_wording.md"),
    "claims_manual": ("Claims manual", DATA_DIR / "claims_manual.md"),
}
SEARCH_LINES = 3
LINE_LIMIT = 300
INSTRUCTIONS = Path(__file__).parent / "instructions"
INSTRUCTION_FILES = {
    "queue": INSTRUCTIONS / "queue.md",
    "claim": INSTRUCTIONS / "claim.md",
}


def is_document(name: str) -> TypeGuard[DocumentName]:
    """Say whether a name is one of the documents' names.

    Parameters
    ----------
    name : str
        A name, such as one given in a request's path.

    Returns
    -------
    bool
        True for ``policy_wording`` or ``claims_manual``.
    """
    return name in DOCUMENTS


def sections(document: DocumentName) -> list[Section]:
    """Split a document into its numbered sections, at its ``## `` headings.

    Parameters
    ----------
    document : DocumentName
        The document's name, ``policy_wording`` or ``claims_manual``.

    Returns
    -------
    list[Section]
        The sections in order. The opening lines before the first section are left
        out.
    """
    title, path = DOCUMENTS[document]
    found = []
    for part in path.read_text().split("\n## ")[1:]:
        heading, _, text = part.partition("\n")
        number = int(heading.split(".", 1)[0])
        found.append(
            Section(
                document=document,
                title=title,
                section=number,
                heading=heading.strip(),
                text=text.strip(),
            )
        )
    return found


def search(query: str) -> list[SearchMatch]:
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
    list[SearchMatch]
        Each section found: its document, title, number, heading and lines.

    Examples
    --------
    >>> [found.heading for found in search("monkey")]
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
                    SearchMatch(
                        document=section.document,
                        title=section.title,
                        section=section.section,
                        heading=section.heading,
                        lines=lines[:SEARCH_LINES],
                    )
                )
    return found


def instructions() -> Instructions:
    """Read the agents' instructions from their files.

    Returns
    -------
    Instructions
        The queue agent's instructions and the claim agent's.
    """
    return Instructions(
        queue=INSTRUCTION_FILES["queue"].read_text(),
        claim=INSTRUCTION_FILES["claim"].read_text(),
    )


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
