"""Corpus: versioned documents in your private namespace.

Routes (all on api.polariapi.com, authenticated with your API key):
    POST /v1/corpus/documents/ingest   send, update, remove, dry run
    GET  /v1/corpus/document           one document and its sections
    GET  /v1/corpus/section            one section with its neighbours
    GET  /v1/corpus/sections/search    passages by meaning

A document is identified by an external_id of the form
"{source_system}:{id}". Sending the same id again with a later
modified_at replaces only the sections whose text changed; the old
versions are kept as history and no longer appear in reads or search.

Usage:
    async with PolariClient(api_key="pk_...") as client:
        result = await client.corpus.ingest_document(
            markdown=open("notes.md").read(),
            external_id="notes:onboarding",
            source_system="notes",
            modified_at="2026-11-10T09:00:00Z",
            dry_run=True,
        )
        print(result.summary)
"""

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Union

from polari.corpus_types import (
    Document,
    DocumentIngestResult,
    SectionDetail,
    SectionInput,
    SectionSearchResult,
)
from polari.layers.base import BaseLayer

logger = logging.getLogger(__name__)

INGEST_PATH = "/v1/corpus/documents/ingest"
INGEST_MODES = ("default", "priority", "bulk")
GRAPH_BUILD_MODES = ("auto", "skip")
# A resend is idempotent, so one retry is safe; more would repeat a
# request that can already take up to two minutes.
INGEST_RETRIES = 1
_TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def to_timestamp(value: Union[str, datetime]) -> str:
    """Format modified_at the way the API expects (UTC, seconds, "Z").

    A datetime must carry a timezone. The string "now" means the current
    UTC time; it is an explicit choice, never a default. Any other string
    is passed through for the server to validate.
    """
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError(
                "modified_at must be timezone-aware (for example "
                "datetime.now(timezone.utc)); a naive datetime is ambiguous"
            )
        return value.astimezone(timezone.utc).strftime(_TS_FORMAT)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("modified_at must not be empty")
        if text.lower() == "now":
            return datetime.now(timezone.utc).strftime(_TS_FORMAT)
        return text
    raise ValueError("modified_at must be a datetime or an ISO 8601 string")


def _parse_timestamp(value: Optional[str]) -> Optional[datetime]:
    """Parse a stored timestamp such as 2026-11-08T17:32:53Z, or None."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _require_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} is required")
    return value.strip()


def _int_in_range(value: Any, low: int, high: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


class Corpus(BaseLayer):
    """Versioned document ingest and read routes (private namespace)."""

    def __init__(self, client, base_url: Optional[str] = None):
        url = base_url or getattr(
            client.config, "corpus_url", "https://api.polariapi.com"
        )
        super().__init__(
            http_client=client._http_client,
            config=client.config,
            metrics=client._metrics,
            cost_tracker=client._cost_tracker,
        )
        self.base_url = url.rstrip("/")
        self.layer_name = "corpus"

    def get_endpoint(self) -> str:
        return "/v1/corpus"

    def _record(self, count: int = 1) -> None:
        """Best-effort cost tracking; never fails a request."""
        try:
            self.cost_tracker.record_call(layer=self.layer_name, count=count)
        except Exception as exc:  # tracking must not break API calls
            logger.debug("cost tracking skipped for corpus: %s", exc)

    # -- Ingest -------------------------------------------------------------

    async def ingest_document(
        self,
        *,
        markdown: Optional[str] = None,
        sections: Optional[Sequence[Union[SectionInput, Dict[str, Any]]]] = None,
        external_id: Optional[str] = None,
        source_system: Optional[str] = None,
        title: Optional[str] = None,
        modified_at: Optional[Union[str, datetime]] = None,
        filename: Optional[str] = None,
        source_url: Optional[str] = None,
        source_revision: Optional[str] = None,
        doc_type: Optional[str] = None,
        corpus_type: Optional[str] = None,
        tags: Optional[List[str]] = None,
        severity: Optional[str] = None,
        split: Optional[int] = None,
        ingest_mode: Optional[str] = None,
        graph_build: Optional[str] = None,
        complete: Optional[bool] = None,
        dry_run: bool = False,
        timeout: Optional[float] = None,
    ) -> DocumentIngestResult:
        """Send a document, or a new version of one.

        Pass exactly one of `markdown` (the file text, split into sections
        by headings) or `sections` (you split it). With markdown, the
        document id, source, title and modified date may come from the
        file's front matter; anything you pass here overrides it.

        Args:
            markdown: Markdown text (max 2,000,000 characters).
            sections: Sections as SectionInput or dicts with section_id and
                text. Requires external_id, source_system, title and
                modified_at.
            external_id: "{source_system}:{id}".
            source_system: Where the document comes from, e.g. "notion".
            title: Document title.
            modified_at: When the source changed, as an aware datetime or
                ISO 8601 string. Never defaulted. "now" is an explicit
                opt-in meaning the current UTC time. More than a day in
                the future is rejected.
            filename: Used to derive the id and title when none is given.
            source_url / source_revision: Provenance, stored as given.
            doc_type: Defaults to "reference" on the server.
            corpus_type: Defaults to "relational" on the server.
            tags: List of tags.
            severity: Optional severity label.
            split: Markdown heading depth to split on, 1 to 3.
            ingest_mode: "default", "priority" or "bulk" (bulk skips the
                graph build).
            graph_build: "auto" or "skip" ("skip" is the same as bulk).
            complete: False means the send is a partial update, so sections
                you leave out are not treated as removed.
            dry_run: Predict the outcome without writing anything. The
                result has predicted=True and a prediction per section.
            timeout: Seconds to wait; defaults to config.ingest_timeout.

        Returns:
            DocumentIngestResult with `summary`, a per-section outcome
            (created, unchanged, superseded or stale), `removed`, the
            document state, `graph_build` and `warnings`.

        Raises:
            ValueError: The arguments are inconsistent (nothing was sent).
            ValidationError: The server rejected the document; nothing was
                written and `problems` lists each rejected section.
        """
        payload = self._build_envelope(
            markdown=markdown,
            sections=sections,
            external_id=external_id,
            source_system=source_system,
            title=title,
            modified_at=modified_at,
            filename=filename,
            source_url=source_url,
            source_revision=source_revision,
            doc_type=doc_type,
            corpus_type=corpus_type,
            tags=tags,
            severity=severity,
            split=split,
            ingest_mode=ingest_mode,
            graph_build=graph_build,
            complete=complete,
            dry_run=dry_run,
        )
        return await self._post_envelope(payload, timeout)

    async def delete_document(
        self,
        external_id: str,
        *,
        modified_at: Optional[Union[str, datetime]] = None,
        dry_run: bool = False,
        timeout: Optional[float] = None,
    ) -> DocumentIngestResult:
        """Remove a document (soft delete).

        Every current section is removed and the document reports
        "deleted". Version history is kept, and sending the document again
        with a later modified_at brings sections back with their version
        numbers continued. This is not an erasure of the content.

        The API needs a modified_at later than the document's current one.
        Unless you pass one, the SDK reads the document first and uses the
        later of now and one second after the stored time.

        Raises:
            NotFoundError: The document does not exist in your namespace.
        """
        doc_id = _require_text(external_id, "external_id")
        current = await self.get_document(doc_id)
        info = current.document
        if modified_at is not None:
            stamp = to_timestamp(modified_at)
        else:
            stamp = self._timestamp_after(info.modified_at)
        payload: Dict[str, Any] = {
            "external_id": doc_id,
            "source_system": info.source_system or doc_id.split(":", 1)[0],
            "title": info.title or doc_id,
            "modified_at": stamp,
            "deleted": True,
        }
        if dry_run:
            payload["dry_run"] = True
        return await self._post_envelope(payload, timeout)

    # -- Reads --------------------------------------------------------------

    async def get_document(
        self,
        external_id: str,
        *,
        include_text: bool = False,
        max_chars: Optional[int] = None,
    ) -> Document:
        """Get one document and the ordered list of its current sections.

        Args:
            external_id: The document id.
            include_text: Include each section's text (cut at max_chars).
            max_chars: 0 to 200000, limits text per section.

        Raises:
            NotFoundError: No such document in your namespace.
        """
        params: Dict[str, Any] = {
            "external_id": _require_text(external_id, "external_id")
        }
        if include_text:
            params["include_text"] = "true"
        if max_chars is not None:
            params["max_chars"] = _int_in_range(
                max_chars, 0, 200000, "max_chars"
            )
        response = await self._make_request(
            method="GET", endpoint="/v1/corpus/document", params=params
        )
        self._record()
        return Document.model_validate(response)

    async def get_section(
        self,
        external_id: str,
        section_id: Optional[str] = None,
        *,
        max_chars: Optional[int] = None,
    ) -> SectionDetail:
        """Get one section with the sections before and after it.

        Pass the section's own id ("doc-id#section-id"), or the document id
        together with section_id.

        Raises:
            NotFoundError: No such section in your namespace.
        """
        params: Dict[str, Any] = {
            "external_id": _require_text(external_id, "external_id")
        }
        if section_id is not None:
            params["section_id"] = _require_text(section_id, "section_id")
        if max_chars is not None:
            params["max_chars"] = _int_in_range(
                max_chars, 0, 200000, "max_chars"
            )
        response = await self._make_request(
            method="GET", endpoint="/v1/corpus/section", params=params
        )
        self._record()
        return SectionDetail.model_validate(response)

    async def search_sections(
        self,
        q: str,
        *,
        limit: Optional[int] = None,
        doc: Optional[str] = None,
        max_chars: Optional[int] = None,
    ) -> SectionSearchResult:
        """Search current sections by meaning.

        Only current text is searched: replaced and removed sections never
        appear. Each hit carries the document, path and version it came
        from. If the namespace has no section index yet, or the index
        search fails, the API falls back to word matching and says so in
        `retrieval` and `warnings`.

        Args:
            q: The question or phrase.
            limit: 1 to 50 results.
            doc: Restrict to one document id.
            max_chars: 0 to 200000, limits text per hit.
        """
        params: Dict[str, Any] = {"q": _require_text(q, "q")}
        if limit is not None:
            params["limit"] = _int_in_range(limit, 1, 50, "limit")
        if doc is not None:
            params["doc"] = _require_text(doc, "doc")
        if max_chars is not None:
            params["max_chars"] = _int_in_range(
                max_chars, 0, 200000, "max_chars"
            )
        response = await self._make_request(
            method="GET", endpoint="/v1/corpus/sections/search", params=params
        )
        self._record()
        return SectionSearchResult.model_validate(response)

    # -- Internals ----------------------------------------------------------

    async def _post_envelope(
        self, payload: Dict[str, Any], timeout: Optional[float]
    ) -> DocumentIngestResult:
        response = await self._make_request(
            method="POST",
            endpoint=INGEST_PATH,
            data=payload,
            timeout=timeout if timeout is not None
            else self.config.ingest_timeout,
            max_retries=min(self.config.max_retries, INGEST_RETRIES),
        )
        self._record()
        return DocumentIngestResult.model_validate(response)

    @staticmethod
    def _timestamp_after(stored: Optional[str]) -> str:
        """The later of now and one second after the stored time."""
        now = datetime.now(timezone.utc)
        parsed = _parse_timestamp(stored)
        if parsed is not None:
            now = max(now, parsed + timedelta(seconds=1))
        return now.strftime(_TS_FORMAT)

    @staticmethod
    def _build_envelope(
        *,
        markdown: Optional[str],
        sections: Optional[Sequence[Union[SectionInput, Dict[str, Any]]]],
        external_id: Optional[str],
        source_system: Optional[str],
        title: Optional[str],
        modified_at: Optional[Union[str, datetime]],
        filename: Optional[str],
        source_url: Optional[str],
        source_revision: Optional[str],
        doc_type: Optional[str],
        corpus_type: Optional[str],
        tags: Optional[List[str]],
        severity: Optional[str],
        split: Optional[int],
        ingest_mode: Optional[str],
        graph_build: Optional[str],
        complete: Optional[bool],
        dry_run: bool,
    ) -> Dict[str, Any]:
        if (markdown is None) == (sections is None):
            raise ValueError("pass exactly one of markdown or sections")
        if ingest_mode is not None and ingest_mode not in INGEST_MODES:
            raise ValueError(f"ingest_mode must be one of {INGEST_MODES}")
        if graph_build is not None and graph_build not in GRAPH_BUILD_MODES:
            raise ValueError(f"graph_build must be one of {GRAPH_BUILD_MODES}")
        if (
            external_id
            and source_system
            and not external_id.startswith(f"{source_system}:")
        ):
            raise ValueError(
                f"external_id must start with '{source_system}:' "
                f"(got {external_id!r})"
            )

        payload: Dict[str, Any] = {}
        if markdown is not None:
            if not isinstance(markdown, str) or not markdown.strip():
                raise ValueError("markdown must be a non-empty string")
            if split is not None:
                split = _int_in_range(split, 1, 3, "split")
            payload["markdown"] = markdown
            if split is not None:
                payload["split"] = split
        else:
            if split is not None:
                raise ValueError("split only applies to markdown")
            if not sections:
                raise ValueError(
                    "sections is empty; use delete_document to remove a "
                    "document"
                )
            missing = [
                name
                for name, value in (
                    ("external_id", external_id),
                    ("source_system", source_system),
                    ("title", title),
                    ("modified_at", modified_at),
                )
                if value is None or value == ""
            ]
            if missing:
                raise ValueError(
                    "sections need " + ", ".join(missing) + " as well"
                )
            payload["sections"] = Corpus._sections_payload(sections)

        optional = {
            "filename": filename,
            "external_id": external_id,
            "source_system": source_system,
            "title": title,
            "source_url": source_url,
            "source_revision": source_revision,
            "doc_type": doc_type,
            "corpus_type": corpus_type,
            "tags": list(tags) if tags is not None else None,
            "severity": severity,
            "ingest_mode": ingest_mode,
            "graph_build": graph_build,
            "complete": complete,
        }
        payload.update({k: v for k, v in optional.items() if v is not None})
        if modified_at is not None:
            payload["modified_at"] = to_timestamp(modified_at)
        if dry_run:
            payload["dry_run"] = True
        return payload

    @staticmethod
    def _sections_payload(
        sections: Sequence[Union[SectionInput, Dict[str, Any]]],
    ) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        seen = set()
        for item in sections:
            model = (
                item
                if isinstance(item, SectionInput)
                else SectionInput.model_validate(item)
            )
            if model.section_id in seen:
                raise ValueError(f"duplicate section_id {model.section_id!r}")
            seen.add(model.section_id)
            out.append(model.model_dump(exclude_none=True))
        return out
