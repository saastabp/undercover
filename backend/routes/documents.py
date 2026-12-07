"""The routes for the documents: the wording and the manual, and the instructions."""

from typing import Annotated

from fastapi import APIRouter, Query

from backend import documents
from backend.routes import not_found
from backend.schemas import Instructions, SearchMatch, Section, SectionHeading

router = APIRouter()


@router.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> Instructions:
    """Get the agent's instructions for running the queue and working a claim."""
    return documents.instructions()


@router.get("/api/documents/search", operation_id="search_documents")
def search_documents(
    query: Annotated[str, Query(min_length=2, description="A word or phrase.")],
) -> list[SearchMatch]:
    """Find the sections of the wording and the manual that mention a phrase."""
    return documents.search(query)


@router.get("/api/documents/{document}/sections", operation_id="list_sections")
def list_sections(document: str) -> list[SectionHeading]:
    """List the sections of the policy wording or the claims manual."""
    return [
        SectionHeading(section=found.section, heading=found.heading)
        for found in _sections(document)
    ]


@router.get("/api/documents/{document}/sections/{section}", operation_id="read_section")
def read_section(document: str, section: int) -> Section:
    """Read one section of the policy wording or the claims manual."""
    for found in _sections(document):
        if found.section == section:
            return found
    raise not_found("Section", f"{section} of {document}")


def _sections(document: str) -> list[Section]:
    """Split a document into its sections, or raise a 404."""
    if not documents.is_document(document):
        raise not_found("Document", document)
    return documents.sections(document)
