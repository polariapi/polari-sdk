"""Models for the corpus (versioned document) and pipeline routes.

Responses are parsed leniently: fields the API adds later are kept on the
model instead of being rejected, so a server-side addition never breaks an
installed SDK. Field names match the API exactly.
"""

import re
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _Lenient(BaseModel):
    """Base for API responses: unknown fields are kept, not rejected."""

    model_config = ConfigDict(extra="allow")


# -- Request model ----------------------------------------------------------

_SECTION_ID_RE = re.compile(r"^[^\s#]{1,128}$")


class SectionInput(BaseModel):
    """One section of a JSON document envelope.

    Markdown ingest builds sections for you; use this only when you split
    the document yourself.
    """

    section_id: str
    text: str = Field(..., min_length=1)
    path: Optional[str] = Field(None, max_length=500)
    level: Optional[int] = None
    order: Optional[int] = None
    annotates: Optional[str] = None

    @field_validator("section_id")
    @classmethod
    def _check_section_id(cls, v: str) -> str:
        if not _SECTION_ID_RE.match(v):
            raise ValueError(
                "section_id must be 1-128 characters with no spaces or '#'"
            )
        return v


# -- Read responses ---------------------------------------------------------


class DocumentInfo(_Lenient):
    """The document row: identity, current version and state."""

    external_id: str
    title: Optional[str] = None
    source_system: Optional[str] = None
    source_url: Optional[str] = None
    version: Optional[int] = None
    modified_at: Optional[str] = None
    removed_at: Optional[str] = None
    state: Optional[str] = None
    section_count: Optional[int] = None


class SectionSummary(_Lenient):
    """A current section in a document listing."""

    external_id: str
    section_id: Optional[str] = None
    path: Optional[str] = None
    level: Optional[int] = None
    order: Optional[int] = None
    version: Optional[int] = None
    modified_at: Optional[str] = None
    chars: Optional[int] = None
    text: Optional[str] = None
    truncated: Optional[bool] = None


class Document(_Lenient):
    """Result of get_document: the document row and its ordered sections."""

    document: DocumentInfo
    sections: List[SectionSummary] = Field(default_factory=list)


class SectionLink(_Lenient):
    """Pointer to the section before or after a section."""

    external_id: str
    section_id: Optional[str] = None
    path: Optional[str] = None
    version: Optional[int] = None


class SectionDetail(_Lenient):
    """Result of get_section: one section with its neighbours."""

    external_id: str
    section_id: Optional[str] = None
    document: Optional[DocumentInfo] = None
    path: Optional[str] = None
    level: Optional[int] = None
    order: Optional[int] = None
    version: Optional[int] = None
    modified_at: Optional[str] = None
    state: Optional[str] = None
    removed_at: Optional[str] = None
    text: Optional[str] = None
    truncated: Optional[bool] = None
    article_id: Optional[str] = None
    previous: Optional[SectionLink] = None
    next: Optional[SectionLink] = None


class SectionHit(_Lenient):
    """One search result: a passage with the version it came from."""

    external_id: str
    document: Optional[str] = None
    document_title: Optional[str] = None
    section_id: Optional[str] = None
    path: Optional[str] = None
    level: Optional[int] = None
    order: Optional[int] = None
    version: Optional[int] = None
    modified_at: Optional[str] = None
    state: Optional[str] = None
    source_url: Optional[str] = None
    score: Optional[float] = None
    hits: Optional[int] = None
    matched_words: List[Any] = Field(default_factory=list)
    chunk: Optional[int] = None
    chunks: Optional[int] = None
    text: Optional[str] = None
    truncated: Optional[bool] = None
    article_id: Optional[str] = None


class SectionSearchResult(_Lenient):
    """Result of search_sections.

    `retrieval` is "section_vector" (by meaning) or "token" (word matching
    fallback); `warnings` explains a fallback or incomplete coverage.
    """

    query: Optional[str] = None
    scope: Optional[str] = None
    retrieval: Optional[str] = None
    results: List[SectionHit] = Field(default_factory=list)
    results_count: Optional[int] = None
    groups_scanned: Optional[int] = None
    chunks_scanned: Optional[int] = None
    tokens_scanned: Optional[int] = None
    warnings: List[Any] = Field(default_factory=list)


# -- Document ingest responses ---------------------------------------------


class SectionOutcome(_Lenient):
    """What happened to one section.

    outcome is created, unchanged, superseded or stale. On a dry run the
    outcome is a prediction and would_write / structure are filled in.
    """

    section_id: Optional[str] = None
    external_id: Optional[str] = None
    outcome: Optional[str] = None
    version: Optional[int] = None
    article_id: Optional[str] = None
    would_write: Optional[bool] = None
    structure: Optional[str] = None
    redaction_count: Optional[int] = None


class DocumentOutcome(_Lenient):
    """The document after (or, on a dry run, as it would be after) a send.

    outcome is created, unchanged, superseded or deleted. Timestamps here
    have no trailing "Z"; they are UTC.
    """

    external_id: Optional[str] = None
    version: Optional[int] = None
    modified_at: Optional[str] = None
    removed_at: Optional[str] = None
    outcome: Optional[str] = None


class RemovedSection(_Lenient):
    """A section taken out of the current document by a send or delete."""

    external_id: str
    article_id: Optional[str] = None
    version: Optional[int] = None


class DocumentIngestResult(_Lenient):
    """Result of ingest_document and delete_document.

    On a dry run `dry_run` and `predicted` are True, nothing was written,
    and `graph_build` is "skipped_dry_run". `counts` has created, unchanged,
    superseded, stale and removed totals.
    """

    dry_run: bool = False
    predicted: bool = False
    summary: Optional[str] = None
    document: Optional[DocumentOutcome] = None
    sections: List[SectionOutcome] = Field(default_factory=list)
    removed: List[Any] = Field(default_factory=list)
    counts: Optional[Dict[str, Any]] = None
    scrubbed: Optional[bool] = None
    redaction_count: Optional[int] = None
    namespace_id: Optional[str] = None
    graph_build: Optional[Any] = None
    warnings: List[Any] = Field(default_factory=list)

    @field_validator("removed", mode="before")
    @classmethod
    def _removed_as_models(cls, value):
        """Items that look like sections become RemovedSection; anything
        else is kept as the API sent it, so an odd response never raises."""
        if not isinstance(value, list):
            return value
        out = []
        for item in value:
            if isinstance(item, dict) and isinstance(
                item.get("external_id"), str
            ):
                out.append(RemovedSection.model_validate(item))
            else:
                out.append(item)
        return out


# -- Sync article ingest ----------------------------------------------------


class PipelineLayer0(_Lenient):
    article_id: Optional[str] = None
    quality_score: Optional[float] = None
    semantic_hash: Optional[str] = None
    is_duplicate: bool = False
    outcome: Optional[str] = None


class PipelineLayer1(_Lenient):
    entities: Optional[Dict[str, Any]] = None
    locations: Optional[List[Any]] = None
    sentiment: Optional[Dict[str, Any]] = None
    entity_count: int = 0
    status: Optional[str] = None


class PipelineLayer2(_Lenient):
    cluster_id: Optional[str] = None
    cluster_title: Optional[str] = None
    is_new: bool = False
    confidence: Optional[float] = None
    status: Optional[str] = None


class PipelineLayer3(_Lenient):
    status: Optional[str] = None


class PipelineResult(_Lenient):
    """Result of pipeline.ingest: one article through layers 0 to 2."""

    article_id: str
    namespace: Optional[str] = None
    processing_ms: Optional[int] = None
    layer0: Optional[PipelineLayer0] = None
    layer1: Optional[PipelineLayer1] = None
    layer2: Optional[PipelineLayer2] = None
    layer3: Optional[PipelineLayer3] = None
