"""Echo - Public Discourse Enrichment."""

import logging
from typing import Any, Dict, List, Optional, Union

from polari.layers.base import BaseLayer

logger = logging.getLogger(__name__)


class Echo(BaseLayer):
    """
    Echo: Public Discourse Enrichment

    Attaches public reaction signal (Reddit, Bluesky, Twitter) to Polari
    story clusters — sentiment, controversy, counter-narrative detection,
    and novel entities not present in editorial coverage. Pro+ tier required.

    Endpoints:
        GET /v1/echo/story/{story_id}   — enrichment for a single story
        GET /v1/echo/stories            — batch enrichment (max 50 ids)
        GET /v1/echo/trending           — high-controversy / counter-narrative stories
        GET /v1/echo/search             — modular search by entity/topic/platform/controversy

    Usage:
        async with PolariClient(api_key="pk_...", echo_url="http://localhost:8007") as client:
            trending = await client.echo.get_trending(min_controversy=0.6)
            hits = await client.echo.search(entity="Iran", entity_scope="novel")
    """

    def __init__(self, client, base_url: str = None):
        url = base_url or getattr(client.config, "echo_url", "http://localhost:8007")
        super().__init__(
            http_client=client._http_client,
            config=client.config,
            metrics=client._metrics,
            cost_tracker=client._cost_tracker,
        )
        self.base_url = url
        self.layer_name = "echo"

    def get_endpoint(self) -> str:
        return "/v1/echo"

    async def health_check(self) -> bool:
        """Check Echo service health."""
        try:
            response = await self._make_request(method="GET", endpoint="/health")
            return response.get("status") == "healthy"
        except Exception:
            return False

    @staticmethod
    def _normalize_platform(platform: Optional[Union[str, List[str]]]) -> Optional[str]:
        """Normalize a platform arg (str or list) to the CSV format the API expects."""
        if platform is None:
            return None
        if isinstance(platform, str):
            return platform
        return ",".join(platform)

    @staticmethod
    def _clean_params(params: dict) -> dict:
        """Drop None values so optional query params aren't sent at all."""
        return {k: v for k, v in params.items() if v is not None}

    # ── Reads ─────────────────────────────────────────────────────────────

    async def get_story_enrichment(
        self,
        story_id: str,
        platform: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Get Echo enrichment(s) for a single story.

        Args:
            story_id: Story/cluster ID (e.g. clus_xxx)
            platform: Optional single-platform filter (reddit/bluesky/twitter)

        Returns:
            Dict with keys: story_id, enrichments (list, one per platform), count
        """
        response = await self._make_request(
            method="GET",
            endpoint=f"/v1/echo/story/{story_id}",
            params=self._clean_params({"platform": platform}),
        )
        self.cost_tracker.record_call(layer=self.layer_name, count=1)
        return response

    async def get_stories_enrichment(
        self,
        story_ids: List[str],
        platform: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Batch fetch Echo enrichment for multiple stories (max 50).

        Args:
            story_ids: List of story/cluster IDs
            platform: Optional single-platform filter

        Returns:
            Dict with keys: enrichments (by story_id), found, requested, missing
        """
        response = await self._make_request(
            method="GET",
            endpoint="/v1/echo/stories",
            params=self._clean_params({
                "ids": ",".join(story_ids),
                "platform": platform,
            }),
        )
        self.cost_tracker.record_call(layer=self.layer_name, count=len(story_ids))
        return response

    async def get_trending(
        self,
        min_controversy: float = 0.6,
        counter_narrative_only: bool = False,
        platform: Optional[Union[str, List[str]]] = None,
        limit: int = 20,
    ) -> Dict[str, Any]:
        """
        Get stories with high public discourse signal — controversy or
        counter-narrative detection. Useful for Eventide and analyst surfaces.

        Args:
            min_controversy: Minimum controversy score (default 0.6)
            counter_narrative_only: Only return counter-narrative-flagged stories
            platform: Single platform, list of platforms, or None for all
            limit: Maximum results (default 20)

        Returns:
            Dict with keys: trending, count, filters
        """
        response = await self._make_request(
            method="GET",
            endpoint="/v1/echo/trending",
            params=self._clean_params({
                "min_controversy": min_controversy,
                "counter_narrative_only": counter_narrative_only,
                "platform": self._normalize_platform(platform),
                "limit": limit,
            }),
        )
        self.cost_tracker.record_call(layer=self.layer_name, count=1)
        return response

    async def search(
        self,
        entity: Optional[str] = None,
        entity_scope: str = "any",
        topic: Optional[str] = None,
        counter_narrative: Optional[bool] = None,
        min_controversy: Optional[float] = None,
        platform: Optional[Union[str, List[str]]] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """
        Modular search across Echo enrichments.

        Combine any of entity, topic, counter-narrative flag, controversy
        threshold, and platform. Matching is loose substring (ILIKE) against
        entity/theme arrays, not exact match — known NER noise in
        novel_entities means exact match would miss real hits.

        Args:
            entity: Entity name or partial name to search for
            entity_scope: "editorial" | "public" | "novel" | "any" (default "any").
                          "novel" is the counter-narrative signal — what public
                          discourse says that editorial coverage doesn't.
            topic: Topic/theme substring to search dominant_themes for
            counter_narrative: Filter to True/False counter-narrative detection
            min_controversy: Minimum controversy score
            platform: Single platform, list of platforms, or None for all.
                      An inactive/unrecognized platform returns an empty
                      result, not an error.
            limit: Maximum results (default 20)
            offset: Pagination offset (default 0)

        Returns:
            Dict with keys: results, count, filters. Results are never merged
            across platforms — one row per (story_id, platform).
        """
        if entity_scope not in ("editorial", "public", "novel", "any"):
            raise ValueError("entity_scope must be one of: editorial, public, novel, any")

        response = await self._make_request(
            method="GET",
            endpoint="/v1/echo/search",
            params=self._clean_params({
                "entity": entity,
                "entity_scope": entity_scope,
                "topic": topic,
                "counter_narrative": counter_narrative,
                "min_controversy": min_controversy,
                "platform": self._normalize_platform(platform),
                "limit": limit,
                "offset": offset,
            }),
        )
        self.cost_tracker.record_call(layer=self.layer_name, count=1)
        return response
