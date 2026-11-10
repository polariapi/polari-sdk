"""Unit tests for the corpus and pipeline layers and the 0.4.x fixes.

No network: every request goes through httpx.MockTransport. The response
payloads for the read routes are copied from a live probe of the API.

Run from the repo root:  python -m pytest tests/unit -q
"""

import asyncio
import json
import re
from datetime import datetime, timedelta, timezone

import httpx
import pytest

import polari
from polari import (
    AuthenticationError,
    NetworkError,
    NotFoundError,
    PermissionDeniedError,
    PolariAPIError,
    PolariClient,
    RateLimitError,
    RetryExhaustedError,
    ServerError,
    ValidationError,
)
from polari.layers.corpus import to_timestamp
from polari.utils.retry import ExponentialBackoff

DOC_ID = "polari-infra:system-state"

DOC_INFO = {
    "external_id": DOC_ID,
    "title": "Polari Infrastructure System State",
    "source_system": "polari-infra",
    "source_url": None,
    "version": 5,
    "modified_at": "2026-11-08T17:32:53Z",
    "removed_at": None,
    "state": "current",
}

DOCUMENT = {
    "document": dict(DOC_INFO, section_count=12),
    "sections": [
        {
            "external_id": DOC_ID + "#overview",
            "section_id": "overview",
            "path": "Overview",
            "level": 2,
            "order": 1,
            "version": 1,
            "modified_at": "2026-11-06T12:00:00Z",
            "chars": 1106,
        }
    ],
}

SECTION = {
    "external_id": DOC_ID + "#known-issues",
    "section_id": "known-issues",
    "document": DOC_INFO,
    "path": "Known issues and open items",
    "level": 2,
    "order": 11,
    "version": 4,
    "modified_at": "2026-11-08T17:32:53Z",
    "state": "current",
    "removed_at": None,
    "text": "- L2 list queries do not filter",
    "truncated": True,
    "article_id": "art_381745851441d433",
    "previous": {
        "external_id": DOC_ID + "#operating-rules",
        "section_id": "operating-rules",
        "path": "Deploy and operating rules",
        "version": 1,
    },
    "next": {
        "external_id": DOC_ID + "#recent-changes",
        "section_id": "recent-changes",
        "path": "Recent changes",
        "version": 4,
    },
}

SEARCH = {
    "query": "graph build limits",
    "scope": "current",
    "retrieval": "section_vector",
    "results": [
        {
            "external_id": DOC_ID + "#recent-changes",
            "document": DOC_ID,
            "document_title": "Polari Infrastructure System State",
            "section_id": "recent-changes",
            "path": "Recent changes",
            "level": 2,
            "order": 12,
            "version": 4,
            "modified_at": "2026-11-08T17:32:53Z",
            "state": "current",
            "source_url": None,
            "score": 0.749,
            "hits": 3,
            "matched_words": [],
            "chunk": 1,
            "chunks": 3,
            "text": "- Nov 8, read routes",
            "truncated": True,
            "article_id": "art_0f2efb708356c621",
        }
    ],
    "results_count": 1,
    "groups_scanned": 23,
    "chunks_scanned": 32,
    "tokens_scanned": 0,
    "warnings": [],
}

LONG_MD = "# Notes\n\n## Intro\n\n" + ("A sentence of real content. " * 8)


class Server:
    """Records requests and answers from a route function."""

    def __init__(self, route):
        self.route = route
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        return self.route(request)

    def body(self, n=-1):
        return json.loads(self.requests[n].content)


def ok(payload, status=200):
    return httpx.Response(status, json=payload)


def run_with(server, fn, **config):
    config.setdefault("retry_backoff_factor", 0.0)

    async def go():
        client = PolariClient(api_key="pk_test", log_level="WARNING", **config)
        client._http_client = httpx.AsyncClient(
            transport=httpx.MockTransport(server),
            headers={"Authorization": "Bearer pk_test"},
        )
        try:
            return await fn(client)
        finally:
            await client.close()

    return asyncio.run(go())


def const(response_factory):
    return Server(lambda request: response_factory())


# -- reads ------------------------------------------------------------------


def test_get_document_parses_probe_payload():
    server = const(lambda: ok(DOCUMENT))
    doc = run_with(server, lambda c: c.corpus.get_document(DOC_ID))
    req = server.requests[0]
    assert req.method == "GET"
    assert str(req.url).startswith(
        "https://api.polariapi.com/v1/corpus/document?"
    )
    assert dict(req.url.params) == {"external_id": DOC_ID}
    assert doc.document.version == 5
    assert doc.document.section_count == 12
    assert doc.sections[0].section_id == "overview"
    assert doc.sections[0].order == 1


def test_get_document_text_flags():
    server = const(lambda: ok(DOCUMENT))
    run_with(
        server,
        lambda c: c.corpus.get_document(
            DOC_ID, include_text=True, max_chars=200
        ),
    )
    params = dict(server.requests[0].url.params)
    assert params == {
        "external_id": DOC_ID,
        "include_text": "true",
        "max_chars": "200",
    }


def test_get_section_both_id_forms():
    server = const(lambda: ok(SECTION))
    detail = run_with(
        server, lambda c: c.corpus.get_section(DOC_ID + "#known-issues")
    )
    assert dict(server.requests[0].url.params) == {
        "external_id": DOC_ID + "#known-issues"
    }
    assert detail.version == 4
    assert detail.previous.section_id == "operating-rules"
    assert detail.next.version == 4
    assert detail.document.version == 5

    run_with(server, lambda c: c.corpus.get_section(DOC_ID, "overview"))
    assert dict(server.requests[1].url.params) == {
        "external_id": DOC_ID,
        "section_id": "overview",
    }


def test_get_section_without_neighbour():
    payload = dict(SECTION, previous=None)
    server = const(lambda: ok(payload))
    detail = run_with(server, lambda c: c.corpus.get_section(DOC_ID, "x"))
    assert detail.previous is None


def test_search_sections_params_and_parse():
    server = const(lambda: ok(SEARCH))
    result = run_with(
        server,
        lambda c: c.corpus.search_sections(
            "graph build limits", limit=3, doc=DOC_ID, max_chars=200
        ),
    )
    assert server.requests[0].url.path == "/v1/corpus/sections/search"
    assert dict(server.requests[0].url.params) == {
        "q": "graph build limits",
        "limit": "3",
        "doc": DOC_ID,
        "max_chars": "200",
    }
    assert result.retrieval == "section_vector"
    assert result.results[0].score == 0.749
    assert result.results[0].chunks == 3
    assert result.results[0].version == 4
    assert result.warnings == []


def test_search_keeps_fields_added_later():
    payload = dict(SEARCH, brand_new_field=7)
    server = const(lambda: ok(payload))
    result = run_with(server, lambda c: c.corpus.search_sections("q"))
    assert result.brand_new_field == 7


@pytest.mark.parametrize(
    "call",
    [
        lambda c: c.corpus.search_sections(""),
        lambda c: c.corpus.search_sections("   "),
        lambda c: c.corpus.search_sections("q", limit=0),
        lambda c: c.corpus.search_sections("q", limit=51),
        lambda c: c.corpus.search_sections("q", max_chars=-1),
        lambda c: c.corpus.get_document(""),
        lambda c: c.corpus.get_document(DOC_ID, max_chars=200001),
        lambda c: c.corpus.get_section(DOC_ID, "  "),
    ],
)
def test_bad_read_arguments_send_nothing(call):
    server = const(lambda: ok({}))
    with pytest.raises(ValueError):
        run_with(server, call)
    assert server.requests == []


# -- errors and retries ------------------------------------------------------


def test_404_is_not_found_and_not_retried():
    server = const(lambda: ok({"detail": "Not Found"}, 404))
    with pytest.raises(NotFoundError) as info:
        run_with(server, lambda c: c.corpus.get_document("x:y"))
    assert len(server.requests) == 1
    assert info.value.status_code == 404
    assert isinstance(info.value, PolariAPIError)
    assert info.value.message == "Not Found"


def test_403_is_permission_denied_and_not_retried():
    server = const(lambda: ok({"detail": "forbidden"}, 403))
    with pytest.raises(PermissionDeniedError):
        run_with(server, lambda c: c.corpus.get_document("x:y"))
    assert len(server.requests) == 1


def test_401_is_authentication_error_not_retried():
    server = const(lambda: ok({"detail": "bad key"}, 401))
    with pytest.raises(AuthenticationError):
        run_with(server, lambda c: c.corpus.get_document("x:y"))
    assert len(server.requests) == 1


def test_422_dict_detail_becomes_a_readable_message():
    server = const(
        lambda: ok({"detail": {"message": "external_id is required"}}, 422)
    )
    with pytest.raises(ValidationError) as info:
        run_with(server, lambda c: c.corpus.get_document("x:y"))
    assert info.value.message == "external_id is required"
    assert info.value.status_code == 422
    assert info.value.problems == []
    assert len(server.requests) == 1


def test_422_problem_list_is_kept():
    detail = {
        "message": "envelope rejected; nothing was written",
        "errors": ["intro: text under 100 characters", "usage: duplicate"],
    }
    server = const(lambda: ok({"detail": detail}, 422))
    with pytest.raises(ValidationError) as info:
        run_with(
            server,
            lambda c: c.corpus.ingest_document(
                markdown=LONG_MD, modified_at="2026-11-10T09:00:00Z"
            ),
        )
    assert info.value.message == "envelope rejected; nothing was written"
    assert info.value.problems == [
        "intro: text under 100 characters",
        "usage: duplicate",
    ]
    assert info.value.response["detail"] == detail
    assert len(server.requests) == 1


def test_422_fastapi_style_list():
    detail = [{"loc": ["body", "text"], "msg": "too short", "type": "x"}]
    server = const(lambda: ok({"detail": detail}, 422))
    with pytest.raises(ValidationError) as info:
        run_with(server, lambda c: c.corpus.get_document("x:y"))
    assert info.value.problems == ["body.text: too short"]
    assert "too short" in info.value.message


def test_non_json_error_body_still_raises_clean_error():
    server = const(lambda: httpx.Response(400, text="plain text failure"))
    with pytest.raises(ValidationError) as info:
        run_with(server, lambda c: c.corpus.get_document("x:y"))
    assert info.value.message == "plain text failure"


def test_5xx_retries_then_exhausts():
    server = const(lambda: ok({"detail": "boom"}, 500))
    with pytest.raises(RetryExhaustedError) as info:
        run_with(server, lambda c: c.corpus.get_document("x:y"))
    assert len(server.requests) == 4  # 1 try + max_retries (3)
    assert isinstance(info.value.last_error, ServerError)


def test_429_then_success():
    answers = [ok({"detail": "slow down"}, 429), ok(DOCUMENT)]
    server = Server(lambda request: answers.pop(0))
    doc = run_with(server, lambda c: c.corpus.get_document(DOC_ID))
    assert doc.document.version == 5
    assert len(server.requests) == 2


def test_rate_limit_error_class():
    server = const(lambda: ok({"detail": "slow"}, 429))
    with pytest.raises(RetryExhaustedError) as info:
        run_with(server, lambda c: c.corpus.get_document("x:y"))
    assert isinstance(info.value.last_error, RateLimitError)


def test_network_error_is_retried():
    calls = []

    def route(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("down", request=request)
        return ok(DOCUMENT)

    server = Server(route)
    doc = run_with(server, lambda c: c.corpus.get_document(DOC_ID))
    assert doc.document.version == 5
    assert len(calls) == 2


def test_is_retryable_matrix():
    f = ExponentialBackoff.is_retryable
    for status in (400, 401, 403, 404, 409, 422):
        assert not f(PolariAPIError(status, "x")), status
    for status in (429, 500, 502, 503, 504):
        assert f(PolariAPIError(status, "x")), status
    assert not f(NotFoundError())
    assert not f(PermissionDeniedError())
    assert not f(ValidationError("x", 422))
    assert not f(AuthenticationError())
    assert f(NetworkError("x"))
    assert f(polari.TimeoutError("x"))
    assert f(ServerError("x", 503))


def test_exception_defaults():
    assert NotFoundError().status_code == 404
    assert PermissionDeniedError().status_code == 403
    assert ValidationError().problems == []


# -- ingest -----------------------------------------------------------------

INGEST_OK = {
    "summary": "Created 'Notes' (version 1). Sections: 1 created.",
    "document": {
        "external_id": "notes:a",
        "version": 1,
        "modified_at": "2026-11-10T09:00:00",
        "removed_at": None,
        "outcome": "created",
    },
    "sections": [
        {
            "section_id": "intro",
            "outcome": "created",
            "version": 1,
        }
    ],
    "removed": [],
    "graph_build": "skipped_bulk",
    "warnings": [],
}

DRY_RUN_OK = {
    "dry_run": True,
    "predicted": True,
    "summary": "Dry run, nothing was written. Would create 'Notes'.",
    "document": {
        "external_id": "notes:a",
        "version": 1,
        "modified_at": "2026-11-10T14:21:12",
        "removed_at": None,
        "outcome": "created",
    },
    "namespace_id": "11111111-2222-3333-4444-555555555555",
    "sections": [
        {
            "section_id": "intro",
            "external_id": "notes:a#intro",
            "outcome": "created",
            "article_id": "art_1",
            "version": 1,
            "would_write": True,
            "structure": None,
            "redaction_count": 0,
        }
    ],
    "removed": [],
    "counts": {
        "created": 1,
        "unchanged": 0,
        "superseded": 0,
        "stale": 0,
        "removed": 0,
    },
    "scrubbed": False,
    "redaction_count": 0,
    "graph_build": "skipped_dry_run",
    "warnings": [],
}


def test_ingest_markdown_request_shape():
    server = const(lambda: ok(INGEST_OK))
    result = run_with(
        server,
        lambda c: c.corpus.ingest_document(
            markdown=LONG_MD,
            external_id="notes:a",
            source_system="notes",
            title="Notes",
            modified_at="2026-11-10T09:00:00Z",
            filename="a.md",
            tags=["x", "y"],
            ingest_mode="bulk",
            split=2,
        ),
    )
    req = server.requests[0]
    assert req.method == "POST"
    assert str(req.url) == "https://api.polariapi.com/v1/corpus/documents/ingest"
    assert req.headers["Authorization"] == "Bearer pk_test"
    assert server.body() == {
        "markdown": LONG_MD,
        "split": 2,
        "filename": "a.md",
        "external_id": "notes:a",
        "source_system": "notes",
        "title": "Notes",
        "tags": ["x", "y"],
        "ingest_mode": "bulk",
        "modified_at": "2026-11-10T09:00:00Z",
    }
    assert req.extensions["timeout"]["read"] == 130.0
    assert result.summary.startswith("Created")
    assert result.sections[0].outcome == "created"
    assert result.dry_run is False and result.predicted is False
    assert result.graph_build == "skipped_bulk"


def test_dry_run_flag_only_sent_when_true_and_parsed():
    server = const(lambda: ok(DRY_RUN_OK))
    result = run_with(
        server,
        lambda c: c.corpus.ingest_document(
            markdown=LONG_MD, modified_at="2026-11-10T09:00:00Z", dry_run=True
        ),
    )
    assert server.body()["dry_run"] is True
    assert result.dry_run and result.predicted
    assert result.sections[0].would_write is True
    assert result.sections[0].article_id == "art_1"
    assert result.graph_build == "skipped_dry_run"
    assert result.counts["created"] == 1 and result.counts["removed"] == 0
    assert result.document.outcome == "created"
    assert result.document.version == 1
    assert result.document.removed_at is None
    assert result.namespace_id == "11111111-2222-3333-4444-555555555555"
    assert result.scrubbed is False

    run_with(
        server,
        lambda c: c.corpus.ingest_document(
            markdown=LONG_MD, modified_at="2026-11-10T09:00:00Z"
        ),
    )
    assert "dry_run" not in server.body()


def test_optional_fields_omitted_unless_given():
    server = const(lambda: ok(INGEST_OK))
    run_with(server, lambda c: c.corpus.ingest_document(markdown=LONG_MD))
    assert server.body() == {"markdown": LONG_MD}
    run_with(
        server,
        lambda c: c.corpus.ingest_document(markdown=LONG_MD, complete=False),
    )
    assert server.body()["complete"] is False


def test_sections_envelope_accepts_models_and_dicts():
    server = const(lambda: ok(INGEST_OK))
    run_with(
        server,
        lambda c: c.corpus.ingest_document(
            sections=[
                polari.SectionInput(section_id="a", text="x" * 120, order=1),
                {"section_id": "b", "text": "y" * 120, "path": "B"},
            ],
            external_id="notes:a",
            source_system="notes",
            title="Notes",
            modified_at=datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc),
        ),
    )
    body = server.body()
    assert body["modified_at"] == "2026-11-10T09:00:00Z"
    assert body["sections"] == [
        {"section_id": "a", "text": "x" * 120, "order": 1},
        {"section_id": "b", "text": "y" * 120, "path": "B"},
    ]
    assert "markdown" not in body


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"markdown": LONG_MD, "sections": [{"section_id": "a", "text": "t"}]},
        {"markdown": "   "},
        {"markdown": LONG_MD, "ingest_mode": "fast"},
        {"markdown": LONG_MD, "graph_build": "never"},
        {"markdown": LONG_MD, "split": 4},
        {"markdown": LONG_MD, "split": True},
        {
            "markdown": LONG_MD,
            "external_id": "other:a",
            "source_system": "notes",
        },
        {"sections": []},
        {
            "sections": [{"section_id": "a", "text": "t"}],
            "external_id": "notes:a",
            "source_system": "notes",
        },
        {
            "sections": [{"section_id": "a", "text": "t"}],
            "external_id": "notes:a",
            "source_system": "notes",
            "title": "T",
            "modified_at": "2026-11-10T09:00:00Z",
            "split": 2,
        },
        {
            "sections": [
                {"section_id": "a", "text": "t"},
                {"section_id": "a", "text": "u"},
            ],
            "external_id": "notes:a",
            "source_system": "notes",
            "title": "T",
            "modified_at": "2026-11-10T09:00:00Z",
        },
        {
            "sections": [{"section_id": "has space", "text": "t"}],
            "external_id": "notes:a",
            "source_system": "notes",
            "title": "T",
            "modified_at": "2026-11-10T09:00:00Z",
        },
        {
            "sections": [{"section_id": "a#b", "text": "t"}],
            "external_id": "notes:a",
            "source_system": "notes",
            "title": "T",
            "modified_at": "2026-11-10T09:00:00Z",
        },
        {"markdown": LONG_MD, "modified_at": datetime(2026, 11, 10, 9, 0)},
        {"markdown": LONG_MD, "modified_at": ""},
    ],
)
def test_inconsistent_ingest_arguments_send_nothing(kwargs):
    server = const(lambda: ok(INGEST_OK))
    with pytest.raises(ValueError):
        run_with(server, lambda c: c.corpus.ingest_document(**kwargs))
    assert server.requests == []


def test_to_timestamp():
    assert (
        to_timestamp(datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc))
        == "2026-11-10T09:00:00Z"
    )
    plus_two = timezone(timedelta(hours=2))
    assert (
        to_timestamp(datetime(2026, 11, 10, 9, 0, tzinfo=plus_two))
        == "2026-11-10T07:00:00Z"
    )
    assert to_timestamp(" 2026-11-10T09:00:00Z ") == "2026-11-10T09:00:00Z"
    now = to_timestamp("now")
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", now)
    assert to_timestamp("NOW") != ""
    with pytest.raises(ValueError):
        to_timestamp(datetime(2026, 11, 10, 9, 0))
    with pytest.raises(ValueError):
        to_timestamp(12345)


def test_modified_at_is_never_defaulted():
    server = const(lambda: ok(INGEST_OK))
    run_with(server, lambda c: c.corpus.ingest_document(markdown=LONG_MD))
    assert "modified_at" not in server.body()


def test_ingest_retries_once_only():
    server = const(lambda: ok({"detail": "bad gateway"}, 502))
    with pytest.raises(RetryExhaustedError):
        run_with(
            server,
            lambda c: c.corpus.ingest_document(
                markdown=LONG_MD, modified_at="2026-11-10T09:00:00Z"
            ),
        )
    assert len(server.requests) == 2


def test_ingest_timeout_override_and_config():
    server = const(lambda: ok(INGEST_OK))
    run_with(
        server,
        lambda c: c.corpus.ingest_document(markdown=LONG_MD, timeout=45),
    )
    assert server.requests[0].extensions["timeout"]["read"] == 45.0
    run_with(
        server,
        lambda c: c.corpus.ingest_document(markdown=LONG_MD),
        ingest_timeout=200.0,
    )
    assert server.requests[1].extensions["timeout"]["read"] == 200.0


def test_reads_keep_the_normal_timeout():
    server = const(lambda: ok(DOCUMENT))
    run_with(server, lambda c: c.corpus.get_document(DOC_ID))
    assert server.requests[0].extensions["timeout"]["read"] == 30.0


def test_cost_tracking_failure_never_breaks_a_call():
    server = const(lambda: ok(DOCUMENT))

    async def go(client):
        def boom(**kwargs):
            raise RuntimeError("tracker down")

        client._cost_tracker.record_call = boom
        return await client.corpus.get_document(DOC_ID)

    assert run_with(server, go).document.version == 5


# -- delete -----------------------------------------------------------------


def _delete_server(info):
    def route(request):
        if request.method == "GET":
            return ok({"document": info, "sections": []})
        return ok(
            {
                "summary": "Removed 'x'.",
                "document": {
                    "external_id": DOC_ID,
                    "version": 6,
                    "modified_at": "2026-11-10T14:20:09",
                    "removed_at": "2026-11-10T14:20:09",
                    "outcome": "deleted",
                },
                "sections": [],
                "removed": [
                    {
                        "external_id": DOC_ID + "#storage",
                        "article_id": "art_60c39ee95385cf36",
                        "version": 1,
                    },
                    {
                        "external_id": DOC_ID + "#overview",
                        "article_id": "art_31f20b524a409ba0",
                        "version": 1,
                    },
                ],
                "graph_build": "scheduled",
                "warnings": [],
            }
        )

    return Server(route)


def test_delete_reads_then_sends_later_timestamp():
    server = _delete_server(DOC_INFO)
    result = run_with(server, lambda c: c.corpus.delete_document(DOC_ID))
    assert [r.method for r in server.requests] == ["GET", "POST"]
    body = server.body()
    assert body["deleted"] is True
    assert body["external_id"] == DOC_ID
    assert body["source_system"] == "polari-infra"
    assert body["title"] == "Polari Infrastructure System State"
    assert "sections" not in body and "markdown" not in body
    stamp = datetime.strptime(body["modified_at"], "%Y-%m-%dT%H:%M:%SZ")
    stored = datetime(2026, 11, 8, 17, 32, 53)
    assert stamp >= stored + timedelta(seconds=1)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    assert abs((now - stamp).total_seconds()) < 10
    assert [r.external_id for r in result.removed] == [
        DOC_ID + "#storage",
        DOC_ID + "#overview",
    ]
    assert result.removed[0].article_id == "art_60c39ee95385cf36"
    assert result.removed[1].version == 1
    assert result.document.outcome == "deleted"
    assert result.document.removed_at == "2026-11-10T14:20:09"


def test_delete_stored_time_in_the_future_uses_stored_plus_one_second():
    future = datetime.now(timezone.utc) + timedelta(hours=1)
    stored = future.strftime("%Y-%m-%dT%H:%M:%SZ")
    server = _delete_server(dict(DOC_INFO, modified_at=stored))
    run_with(server, lambda c: c.corpus.delete_document(DOC_ID))
    expected = (future.replace(microsecond=0) + timedelta(seconds=1)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    assert server.body()["modified_at"] == expected


def test_delete_explicit_time_dry_run_and_fallbacks():
    info = {"external_id": DOC_ID, "modified_at": None}
    server = _delete_server(info)
    run_with(
        server,
        lambda c: c.corpus.delete_document(
            DOC_ID, modified_at="2026-12-01T00:00:00Z", dry_run=True
        ),
    )
    body = server.body()
    assert body["modified_at"] == "2026-12-01T00:00:00Z"
    assert body["dry_run"] is True
    assert body["source_system"] == "polari-infra"  # from the id prefix
    assert body["title"] == DOC_ID


def test_delete_unknown_document_sends_no_delete():
    server = const(lambda: ok({"detail": "Not Found"}, 404))
    with pytest.raises(NotFoundError):
        run_with(server, lambda c: c.corpus.delete_document("x:y"))
    assert [r.method for r in server.requests] == ["GET"]


def test_delete_requires_an_id():
    server = const(lambda: ok({}))
    with pytest.raises(ValueError):
        run_with(server, lambda c: c.corpus.delete_document(" "))
    assert server.requests == []


# -- pipeline ---------------------------------------------------------------

TEXT = "A news article with enough words to pass the length check. " * 3

PIPELINE_OK = {
    "article_id": "art_9",
    "namespace": "private",
    "processing_ms": 3400,
    "layer0": {
        "article_id": "art_9",
        "quality_score": 0.81,
        "semantic_hash": "abc",
        "is_duplicate": False,
        "outcome": None,
    },
    "layer1": {
        "entities": {"ORG": ["Acme"]},
        "locations": [],
        "sentiment": {"label": "neutral", "score": 0.6},
        "entity_count": 1,
        "status": "processed",
    },
    "layer2": {
        "cluster_id": "clus_1",
        "cluster_title": "Acme news",
        "is_new": True,
        "confidence": 0.9,
        "status": "clustered",
    },
    "layer3": {"status": "queued"},
}


def test_pipeline_ingest_request_and_parse():
    server = const(lambda: ok(PIPELINE_OK))
    result = run_with(
        server,
        lambda c: c.pipeline.ingest(TEXT, metadata={"title": "T"}),
    )
    req = server.requests[0]
    assert str(req.url) == "https://api.polariapi.com/v1/ingest/sync"
    assert server.body() == {
        "text": TEXT,
        "priority": "high",
        "metadata": {"title": "T"},
    }
    assert "namespace" not in server.body()
    assert "domain_profile" not in server.body()
    assert req.extensions["timeout"]["read"] == 130.0
    assert result.layer0.quality_score == 0.81
    assert result.layer1.entities == {"ORG": ["Acme"]}
    assert result.layer2.cluster_id == "clus_1"
    assert result.layer3.status == "queued"


def test_pipeline_bulk_mode_and_validation():
    server = const(lambda: ok(PIPELINE_OK))
    run_with(
        server,
        lambda c: c.pipeline.ingest(TEXT, ingest_mode="bulk", priority="standard"),
    )
    assert server.body() == {
        "text": TEXT,
        "priority": "standard",
        "ingest_mode": "bulk",
    }
    for bad in (
        lambda c: c.pipeline.ingest("short"),
        lambda c: c.pipeline.ingest(TEXT, priority="urgent"),
        lambda c: c.pipeline.ingest(TEXT, ingest_mode="fast"),
    ):
        with pytest.raises(ValueError):
            run_with(server, bad)
    assert len(server.requests) == 1


def test_pipeline_below_quality_gate_still_parses():
    payload = dict(
        PIPELINE_OK,
        layer1={"entities": None, "entity_count": 0, "status": "below_quality_gate"},
        layer2={"status": "skipped"},
    )
    server = const(lambda: ok(payload))
    result = run_with(server, lambda c: c.pipeline.ingest(TEXT))
    assert result.layer1.status == "below_quality_gate"
    assert result.layer2.cluster_id is None


# -- client and config ------------------------------------------------------


def test_version_and_user_agent_agree():
    assert polari.__version__ == "0.4.1"
    client = PolariClient(api_key="pk_test", log_level="WARNING")
    agent = client._http_client.headers["User-Agent"]
    assert agent == "polari-sdk-python/" + polari.__version__
    asyncio.run(client.close())


def test_config_defaults():
    cfg = polari.PolariConfig(api_key="pk_test")
    assert cfg.corpus_url == "https://api.polariapi.com"
    assert cfg.pipeline_url == "https://api.polariapi.com"
    assert cfg.ingest_timeout == 130.0
    assert cfg.timeout == 30


def test_overrides_reach_the_layers():
    async def go():
        client = PolariClient(
            api_key="pk_test",
            log_level="WARNING",
            corpus_url="https://corpus.test/",
            pipeline_url="https://pipe.test",
        )
        try:
            return client.corpus.base_url, client.pipeline.base_url
        finally:
            await client.close()

    assert asyncio.run(go()) == ("https://corpus.test", "https://pipe.test")


def test_from_env_keeps_extra_overrides(monkeypatch):
    monkeypatch.setenv("POLARI_API_KEY", "pk_env")

    async def go():
        client = PolariClient.from_env(
            corpus_url="https://corpus.test",
            layer1_url="https://l1.test",
            retry_backoff_factor=0.0,
            max_retries=1,
            log_level="WARNING",
        )
        try:
            return (
                client.config.api_key,
                client.config.corpus_url,
                client.config.layer1_url,
                client.config.retry_backoff_factor,
                client.config.max_retries,
            )
        finally:
            await client.close()

    assert asyncio.run(go()) == (
        "pk_env",
        "https://corpus.test",
        "https://l1.test",
        0.0,
        1,
    )


def test_public_exports():
    for name in (
        "NotFoundError",
        "PermissionDeniedError",
        "Document",
        "DocumentIngestResult",
        "DocumentOutcome",
        "RemovedSection",
        "SectionSearchResult",
        "SectionInput",
        "PipelineResult",
    ):
        assert name in polari.__all__, name
        assert hasattr(polari, name), name


def test_removed_items_of_an_unexpected_shape_never_raise():
    payload = dict(INGEST_OK, removed=["plain-id", {"x": 1}, 7])
    server = const(lambda: ok(payload))
    result = run_with(
        server, lambda c: c.corpus.ingest_document(markdown=LONG_MD)
    )
    assert result.removed == ["plain-id", {"x": 1}, 7]


def test_result_with_unknown_document_shape_still_parses():
    payload = dict(INGEST_OK, document={"state": "weird", "extra": 1})
    server = const(lambda: ok(payload))
    result = run_with(
        server, lambda c: c.corpus.ingest_document(markdown=LONG_MD)
    )
    assert result.document.outcome is None
    assert result.document.extra == 1
