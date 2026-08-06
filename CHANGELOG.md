# Changelog

All notable changes to the Polari Python SDK are documented here.

---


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
