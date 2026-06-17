"""Layer 1 - Semantic Analysis."""

import logging
from typing import Dict, List, Optional

from polari.layers.base import BaseLayer
from polari.types import Layer1Input, Layer1Result
from polari.exceptions import PolariAPIError

logger = logging.getLogger(__name__)


class Layer1(BaseLayer):
    """
    Layer 1: Semantic Analysis

    Provides:
    - Sentence segmentation and embeddings (384-dim via all-MiniLM-L6-v2)
    - Named entity extraction (PERSON, ORG, GPE, LOC, EVENT)
    - Temporal and geographic tagging
    - Article-level semantic embedding
    - Semantic hash for deduplication

    Usage:
        async with PolariClient(api_key="pk_...", layer1_url="http://localhost:8004") as client:
            result = await client.layer1.process(
                article_id="art_xxx",
                title="Article Title",
                content="Article content..."
            )
    """

    def __init__(self, client, base_url: str = None):
        url = base_url or getattr(client.config, "layer1_url", "http://localhost:8004")
        super().__init__(
            http_client=client._http_client,
            config=client.config,
            metrics=client._metrics,
            cost_tracker=client._cost_tracker,
        )
        self.base_url = url
        self.layer_name = "layer1"

    def get_endpoint(self) -> str:
        return "/v1/process"

    async def health_check(self) -> bool:
        """Check Layer 1 service health."""
        try:
            response = await self._make_request(method="GET", endpoint="/health")
            return response.get("status") == "healthy"
        except Exception:
            return False

    async def process(
        self,
        article_id: str,
        title: str,
        content: str,
        url: Optional[str] = None,
        published_date: Optional[str] = None,
    ) -> Layer1Result:
        """
        Process an article through Layer 1 semantic analysis.

        Args:
            article_id: Article ID from Layer 0 (required)
            title: Article title
            content: Article content (min 100 chars)
            url: Optional canonical URL
            published_date: Optional publication date (ISO format)

        Returns:
            Layer1Result with entities, embeddings, and sentence analysis
        """
        payload = Layer1Input(
            article_id=article_id,
            title=title,
            content=content,
            url=url,
            published_date=published_date,
        ).model_dump()

        logger.info(f"Processing article {article_id} through Layer 1")

        response = await self._make_request(
            method="POST",
            endpoint="/v1/process",
            data=payload,
        )

        result = Layer1Result(**response)

        logger.info(
            f"✅ Layer 1 processed {article_id}: "
            f"{result.stats.entity_count} entities, "
            f"{result.stats.sentence_count} sentences"
        )

        return result

    async def process_batch(
        self,
        articles: List[Dict[str, str]],
    ) -> List[Layer1Result]:
        """
        Process multiple articles through Layer 1.

        Tries the /v1/process/batch endpoint first; falls back to sequential
        processing if the service returns 501 Not Implemented.

        Args:
            articles: List of dicts with keys: article_id, title, content,
                      and optionally url, published_date

        Returns:
            List of Layer1Result objects (same order as input)
        """
        logger.info(f"Processing batch of {len(articles)} articles through Layer 1")

        try:
            payload = {
                "articles": [Layer1Input(**art).model_dump() for art in articles]
            }
            response = await self._make_request(
                method="POST",
                endpoint="/v1/process/batch",
                data=payload,
            )
            results = [Layer1Result(**r) for r in response.get("results", [])]
            logger.info(f"✅ Batch processed {len(results)} articles through Layer 1")
            return results

        except PolariAPIError as e:
            if "501" in str(e):
                logger.warning("Batch endpoint not available, falling back to sequential")
                results = []
                for art in articles:
                    try:
                        result = await self.process(
                            article_id=art["article_id"],
                            title=art["title"],
                            content=art["content"],
                            url=art.get("url"),
                            published_date=art.get("published_date"),
                        )
                        results.append(result)
                    except Exception as exc:
                        logger.error(f"Failed to process {art.get('article_id')}: {exc}")
                return results
            raise
    async def get_entities(
        self,
        query: Optional[str] = None,
        entity_type: Optional[str] = None,
        min_mentions: int = 1,
        time_range: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict:
        """
        Search and aggregate named entities across all Layer 1 processed articles.

        Args:
            query:        Partial name match, case-insensitive. e.g. "powell" matches
                          "Jerome Powell".
            entity_type:  Filter by type: PERSON, ORG, GPE, LOC, EVENT, DATE, MONEY.
            min_mentions: Only return entities seen at least N times. Default 1.
            time_range:   Limit to articles within window: 1h, 6h, 24h, 7d, 30d.
            limit:        Max results. Default 20, max 100.
            offset:       Pagination offset. Default 0.

        Returns:
            Dict with keys:
                entities    — list of entity objects, each with:
                                name, type, mention_count, first_seen,
                                last_seen, article_ids
                total       — total matching entities
                query       — echoed query string
                type_filter — echoed type filter
                time_range  — echoed time range
        """
        params: Dict[str, Any] = {"min_mentions": min_mentions, "limit": limit, "offset": offset}
        if query:
            params["query"] = query
        if entity_type:
            params["type"] = entity_type
        if time_range:
            params["time_range"] = time_range

        response = await self._make_request(
            method="GET",
            endpoint="/v1/entities",
            params=params,
        )
        return response

    async def get_entity_timeline(
        self,
        entity_name: str,
        entity_type: Optional[str] = None,
        time_range: str = "7d",
    ) -> dict:
        """
        Daily mention counts for a named entity over a specified window.

        Useful for detecting spikes and tracking narrative evolution.

        Args:
            entity_name:  Exact entity name, case-insensitive. e.g. "Federal Reserve".
            entity_type:  Optionally scope to a specific entity type to disambiguate
                          names that appear as multiple types.
            time_range:   1h, 6h, 24h, 7d, 30d. Default 7d.

        Returns:
            Dict with keys:
                entity         — entity name
                type_filter    — echoed type filter
                time_range     — echoed time range
                total_mentions — total mentions over the window
                timeline       — list of {date, mention_count} objects
        """
        params: Dict[str, Any] = {"time_range": time_range}
        if entity_type:
            params["type"] = entity_type

        response = await self._make_request(
            method="GET",
            endpoint=f"/v1/entities/{entity_name}/timeline",
            params=params,
        )
        return response

    async def get_entity_sentiment(
        self,
        entity_name: str,
        entity_type: Optional[str] = None,
        time_range: str = "7d",
    ) -> dict:
        """
        Daily average sentiment for all articles mentioning a named entity.

        Useful for tracking how coverage tone shifts around a person, organization,
        or location over time.

        Args:
            entity_name:  Exact entity name, case-insensitive.
            entity_type:  Optionally scope to a specific entity type.
            time_range:   1h, 6h, 24h, 7d, 30d. Default 7d.

        Returns:
            Dict with keys:
                entity         — entity name
                type_filter    — echoed type filter
                time_range     — echoed time range
                avg_sentiment  — mean sentiment score (-1.0 to +1.0) over the window
                total_articles — total articles mentioning the entity
                timeline       — list of {date, avg_sentiment, article_count,
                                   distribution} objects
        """
        params: Dict[str, Any] = {"time_range": time_range}
        if entity_type:
            params["type"] = entity_type

        response = await self._make_request(
            method="GET",
            endpoint=f"/v1/entities/{entity_name}/sentiment",
            params=params,
        )
        return response