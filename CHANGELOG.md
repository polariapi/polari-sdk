# Changelog

All notable changes to the Polari Python SDK are documented here.

---


## [0.4.1] - 2026-11-10

### Changed
- Document send and delete results are now typed from the live API:
  `result.document` is a `DocumentOutcome` (`external_id`, `version`,
  `modified_at`, `removed_at`, `outcome`), and each item of `result.removed`
  is a `RemovedSection` (`external_id`, `article_id`, `version`). The result
  also exposes `namespace_id`, `scrubbed` and `redaction_count`.
  `result.document` was a plain dict in 0.4.0; attribute access replaces
  `result.document["outcome"]`. Responses of an unexpected shape still parse.
- Timestamps in send and delete results have no trailing `Z` (they are UTC);
  the read routes keep the `Z`.
- Everything else from 0.4.0 is unchanged.


## [0.4.0] - 2026-11-10

### Added
- `client.corpus` — versioned documents in your private namespace
  - `ingest_document(markdown=... | sections=[...], external_id, source_system, title, modified_at, ...)` — send or update a document. Markdown is split into sections for you, or send your own sections as a JSON envelope. `dry_run=True` predicts what would happen and writes nothing.
  - `delete_document(external_id, modified_at=None, dry_run=False)` — soft delete. Reads the document first and sends the later of now and one second after the stored time; version history is kept.
  - `get_document`, `get_section`, `search_sections` — read documents and sections back, and search them by meaning.
- `client.pipeline.ingest(text, metadata=None, priority="high", ingest_mode=None)` — sync article ingest through layers 0 to 2 (about 3 to 4 seconds). The namespace comes from your API key.
- Typed results: `Document`, `SectionDetail`, `SectionSearchResult`, `DocumentIngestResult`, `PipelineResult` and friends. Unknown fields the API adds later are kept, not rejected.
- `NotFoundError` (404) and `PermissionDeniedError` (403).
- `ValidationError.problems` — one readable line per rejected item when the API sends them.
- Config: `corpus_url`, `pipeline_url`, `ingest_timeout` (default 130 s; the gateway allows 120 s). Ingest calls retry once, since resending a document is safe.

### Changed
- **Behaviour change:** 403 and 404 responses are no longer retried. They now raise `PermissionDeniedError` and `NotFoundError` at once instead of retrying and ending in `RetryExhaustedError`. Only 429, 5xx, timeouts and network errors retry. Both new errors subclass `PolariAPIError`, so `except PolariAPIError` still catches them.
- `ValidationError.message` is now readable text when the API's `detail` is an object or a list (it used to be the raw dict).

### Fixed
- `PolariClient.from_env(...)` no longer drops overrides such as `corpus_url` or `layer1_url`.
- The User-Agent header reports the real version (it was hard-coded to `0.3.0`), and `polari.__version__` now matches the package version (it said `0.2.0`).
- Cost tracking can no longer break an API call.

### Notes
- Atlas and `ask()` are not in this release. They need a customer-facing Atlas route first and are planned for 0.5.0.


## [0.3.0] - 2026-08-07

### Added
- `client.echo` — new layer module for Echo public discourse enrichment (Reddit, Bluesky, Twitter)
  - `get_story_enrichment(story_id, platform=None)`
  - `get_stories_enrichment(story_ids, platform=None)`
  - `get_trending(min_controversy=0.6, counter_narrative_only=False, platform=None, limit=20)`
  - `search(entity=None, entity_scope="any", topic=None, counter_narrative=None, min_controversy=None, platform=None, limit=20, offset=0)` — new, backed by server-side `GET /v1/echo/search`
  - `health_check()`, folded into `client.health_check()`'s aggregate status
- `echo_url` config option (default `https://echo.api.polariapi.com`)
- `platform` params across Echo methods accept a single string or a list; normalized to a comma-separated value on the wire
- `tests/integration/test_echo_api.py`

### Security
- Echo endpoints now correctly enforce Professional+ tier gating. Previously aliased to Layer 2's gate (`verify_layer2 as verify_echo`), meaning Starter-tier keys had unintended access to all Echo endpoints. Fixed server-side (`verify_layer3`); no SDK code change required, but Starter-tier callers will now receive `403 tier_restricted` where they previously didn't.

### Notes
- `search()` returns raw `dict`, matching the existing L2/L3 pattern — typed models deferred until `novel_entities`/`public_entities` shapes stabilize (known NER noise cleanup is a separate, already-tracked open item).
- Results from `search()` are never merged across platforms — one row per `(story_id, platform)`, since each platform's sentiment/controversy reading is an independent signal.






## [0.2.0] — 2026-06-16

### Added

- **`layer0.search(query, limit)`** — Token-level semantic search via `GET /v1/search`. Deduplicate results on `metadata.source_id` when scanning broad queries.
- **`layer1.get_entities(query, entity_type, min_mentions, time_range, limit, offset)`** — Query extracted entities across the shared corpus via `GET /v1/entities`.
- **`layer1.get_entity_timeline(entity_name, entity_type, time_range)`** — Temporal distribution of entity mentions via `GET /v1/entities/{name}/timeline`.
- **`layer1.get_entity_sentiment(entity_name, entity_type, time_range)`** — Sentiment trend for an entity over time via `GET /v1/entities/{name}/sentiment`.
- **`layer2.analyze_batch(limit)`** — Trigger a batch clustering run via `POST /v1/stories/analyze-batch`. Intended as a scheduled maintenance operation.
- **`Layer1Result.sentiment_score`** and **`Layer1Result.sentiment_label`** — Article-level sentiment fields, now included in all Layer 1 responses.
- **`Layer0Result.embedding_id`** — Embedding reference field, now included in Layer 0 responses.
- **`client.health_check()`** now checks all four layers concurrently via `asyncio.gather` and returns a single `HealthStatus` with per-layer results.

### Fixed

- **Layer 2 `cluster()` and `cluster_batch()`** — Corrected malformed URL construction that caused `ConnectError` on all clustering calls.
- **Layer 2 `cluster_batch()`** — Removed unsupported parameters that caused 422 validation errors.
- **`Layer0Result.processing_time`** — Made optional with default `0.0`; previously raised `ValidationError` when field was absent from response.
- **Layer 1 docstring** — Corrected embedding dimension from 256 to 384 to match live service output.

### Changed

- **`Layer2Result`, `Layer3Result`, `GraphNode`, `GraphEdge`, `Entity`** — Deprecated. These types never matched actual API response shapes. Replaced by `ClusterResult` and `ClusterBatchResult` for Layer 2; Layer 3 methods return plain dicts. Deprecated types remain importable as empty stubs and will be removed in v1.0.
- **`README.md`** — Corrected `article_embedding` description (article-level, not sentence-level); updated tier table to note Layer 3 and Trends require Professional or higher.

### Known Limitations

- **Layer 1 sentences on cached articles** — When `layer1.process()` is called on an already-processed article, `Layer1Result.sentences` returns an empty list. Sentence embeddings exist in ChromaDB from first processing but are not fetched on the cache-hit path. This is a server-side limitation; no SDK workaround is possible. Will be resolved in a future server update.

---

## [0.1.0] — 2025-11-05

Initial internal release. Core submit/poll/fetch pattern for Layer 0, basic Layer 1–3 passthrough methods, Pydantic response models.
