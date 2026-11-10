"""Pipeline: sync article ingest (layers 0 to 2 in one call).

    POST /v1/ingest/sync

Submits one article and waits until it has been scored, analysed and
clustered (about 3 to 4 seconds typical). The namespace is decided by your
API key: a private key writes to your private corpus, any other key to the
shared corpus. For versioned documents (a file you will update), use
client.corpus instead.

Usage:
    async with PolariClient(api_key="pk_...") as client:
        result = await client.pipeline.ingest(
            text=article_text,
            metadata={"title": "...", "url": "...", "source": "..."},
        )
        print(result.layer2.cluster_id)
"""

import logging
from typing import Any, Dict, Optional

from polari.corpus_types import PipelineResult
from polari.layers.base import BaseLayer
from polari.layers.corpus import INGEST_MODES, INGEST_RETRIES

logger = logging.getLogger(__name__)

PRIORITIES = ("high", "standard")
MIN_TEXT_CHARS = 100


class Pipeline(BaseLayer):
    """Sync ingest through layers 0, 1 and 2."""

    def __init__(self, client, base_url: Optional[str] = None):
        url = base_url or getattr(
            client.config, "pipeline_url", "https://api.polariapi.com"
        )
        super().__init__(
            http_client=client._http_client,
            config=client.config,
            metrics=client._metrics,
            cost_tracker=client._cost_tracker,
        )
        self.base_url = url.rstrip("/")
        self.layer_name = "pipeline"

    def get_endpoint(self) -> str:
        return "/v1/ingest"

    async def ingest(
        self,
        text: str,
        *,
        metadata: Optional[Dict[str, Any]] = None,
        priority: str = "high",
        ingest_mode: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> PipelineResult:
        """Submit one article and wait for layers 0 to 2.

        Args:
            text: Article text, at least 100 characters.
            metadata: Optional title, url, source, published_date (ISO 8601).
            priority: "high" or "standard" (queue priority at layer 0).
            ingest_mode: "default" (graph update within about 5 minutes),
                "priority" (graph update now) or "bulk" (skip the graph).
            timeout: Seconds to wait; defaults to config.ingest_timeout.

        Returns:
            PipelineResult with one block per layer. Check
            layer1.status ("processed", "below_quality_gate" or
            "skipped_duplicate") and layer2.status ("clustered",
            "singleton" or "skipped") to see how far the article got.
        """
        if not isinstance(text, str) or len(text) < MIN_TEXT_CHARS:
            raise ValueError(
                f"text must be at least {MIN_TEXT_CHARS} characters"
            )
        if priority not in PRIORITIES:
            raise ValueError(f"priority must be one of {PRIORITIES}")
        if ingest_mode is not None and ingest_mode not in INGEST_MODES:
            raise ValueError(f"ingest_mode must be one of {INGEST_MODES}")

        payload: Dict[str, Any] = {"text": text, "priority": priority}
        if metadata:
            payload["metadata"] = dict(metadata)
        if ingest_mode is not None:
            payload["ingest_mode"] = ingest_mode

        response = await self._make_request(
            method="POST",
            endpoint="/v1/ingest/sync",
            data=payload,
            timeout=timeout if timeout is not None
            else self.config.ingest_timeout,
            max_retries=min(self.config.max_retries, INGEST_RETRIES),
        )
        try:
            self.cost_tracker.record_call(layer=self.layer_name, count=1)
        except Exception as exc:  # tracking must not break API calls
            logger.debug("cost tracking skipped for pipeline: %s", exc)
        return PipelineResult.model_validate(response)
