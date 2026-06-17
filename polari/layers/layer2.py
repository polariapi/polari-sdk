"""Layer 2 - Story Clustering."""

import logging
from typing import Any, Dict, List, Optional

from polari.layers.base import BaseLayer
from polari.exceptions import PolariAPIError

logger = logging.getLogger(__name__)


class Layer2(BaseLayer):
    """
    Layer 2: Story Clustering

    Groups related articles into stories across sources using semantic
    similarity and entity overlap. Synchronous — no job polling required.

    Endpoints:
        POST /v1/cluster?article_id=xxx        — cluster a single article
        POST /v1/cluster/batch                  — cluster multiple articles
        GET  /v1/stories                        — list all stories
        GET  /v1/story/{story_id}               — story details
        GET  /v1/story/{story_id}/articles      — articles in a story
        GET  /v1/story/{story_id}/timeline      — story evolution over time
        GET  /v1/stories/relationships          — relationships between stories

    Usage:
        async with PolariClient(api_key="pk_...", layer2_url="http://localhost:8005") as client:
            result = await client.layer2.cluster("art_xxx")
            stories = await client.layer2.list_stories(limit=20)
    """

    def __init__(self, client, base_url: str = None):
        url = base_url or getattr(client.config, "layer2_url", "http://localhost:8005")
        super().__init__(
            http_client=client._http_client,
            config=client.config,
            metrics=client._metrics,
            cost_tracker=client._cost_tracker,
        )
        self.base_url = url
        self.layer_name = "layer2"

    def get_endpoint(self) -> str:
        return "/v1/cluster"

    async def health_check(self) -> bool:
        """Check Layer 2 service health."""
        try:
            response = await self._make_request(method="GET", endpoint="/health")
            return response.get("status") == "healthy"
        except Exception:
            return False

    # ── Clustering ────────────────────────────────────────────────────────

    async def cluster(self, article_id: str) -> "ClusterResult":
        """
        Cluster a single article by ID.

        Args:
            article_id: ID of a Layer 1-processed article.

        Returns:
            ClusterResult with cluster_id, confidence, is_new, already_clustered
        """
        from polari.types import ClusterResult
        response = await self._make_request(
            method="POST",
            endpoint="/v1/cluster",
            params={"article_id": article_id},
            data={},
        )
        self.cost_tracker.record_call(layer=self.layer_name, count=1)
        return ClusterResult(**response)

    async def cluster_batch(
        self,
        article_ids: List[str],
    ) -> "ClusterBatchResult":
        """
        Cluster multiple articles in a single request.

        Args:
            article_ids: List of Layer 1-processed article IDs.

        Returns:
            ClusterBatchResult with clusters, singleton_ids, and stats
        """
        from polari.types import ClusterBatchResult
        response = await self._make_request(
            method="POST",
            endpoint="/v1/cluster/batch",
            data={"article_ids": article_ids},
        )
        self.cost_tracker.record_call(layer=self.layer_name, count=len(article_ids))
        return ClusterBatchResult(**response)
    # ── Stories ───────────────────────────────────────────────────────────

    async def list_stories(
        self,
        limit: int = 20,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """
        List stories (clusters), most recently updated first.

        Args:
            limit: Max stories to return (default 20)
            offset: Pagination offset

        Returns:
            Dict with keys:
                stories — list of story summaries, each with:
                            id, title, article_count, source_count,
                            confidence_score, first_seen, last_updated,
                            avg_sentiment, sentiment_distribution
                count   — total number of stories returned
        """
        response = await self._make_request(
            method="GET",
            endpoint="/v1/stories",
            params={"limit": limit, "offset": offset},
        )
        return response

    async def get_story(self, story_id: str) -> Dict[str, Any]:
        """
        Get full details for a story.

        Args:
            story_id: Story/cluster ID (e.g. clus_xxx)

        Returns:
            Story detail object
        """
        response = await self._make_request(
            method="GET",
            endpoint=f"/v1/story/{story_id}",
        )
        return response

    async def get_story_articles(self, story_id: str) -> Dict[str, Any]:
        """
        Get all articles belonging to a story.

        Args:
            story_id: Story/cluster ID

        Returns:
            Dict with article list
        """
        response = await self._make_request(
            method="GET",
            endpoint=f"/v1/story/{story_id}/articles",
        )
        return response

    async def get_story_timeline(self, story_id: str) -> Dict[str, Any]:
        """
        Get chronological timeline of a story's development.

        Returns article additions over time, source additions,
        velocity changes, and key milestones.

        Args:
            story_id: Story/cluster ID

        Returns:
            Timeline object
        """
        response = await self._make_request(
            method="GET",
            endpoint=f"/v1/story/{story_id}/timeline",
        )
        return response

    async def get_story_sources(self, story_id: str) -> Dict[str, Any]:
        """
        Analyze source diversity and coverage patterns for a story.

        Args:
            story_id: Story/cluster ID

        Returns:
            Dict with source breakdown, diversity score, coverage gaps
        """
        response = await self._make_request(
            method="GET",
            endpoint=f"/v1/story/{story_id}/sources",
        )
        return response

    async def get_stories_relationships(
        self,
        story_ids: List[str],
        min_shared: int = 2,
    ) -> Dict[str, Any]:
        """
        Get relationships between multiple stories based on shared entities.

        Args:
            story_ids: List of story IDs to compare
            min_shared: Minimum shared entities to consider related (default 2)

        Returns:
            Relationship graph between stories
        """
        response = await self._make_request(
            method="GET",
            endpoint="/v1/stories/relationships",
            params={"ids": ",".join(story_ids), "min_shared": min_shared},
        )
        return response

    async def analyze_story(self, story_id: str) -> Dict[str, Any]:
        """
        Trigger analysis and metadata update for a story.

        Updates diversity score, lifecycle state, and velocity.
        Called automatically after clustering; can also be called on demand.

        Args:
            story_id: Story/cluster ID

        Returns:
            Updated story metadata
        """
        response = await self._make_request(
            method="POST",
            endpoint=f"/v1/story/{story_id}/analyze",
        )
        return response
    async def analyze_batch(
        self,
        limit: int = 100,
    ) -> dict:
        """
        Run analysis across all active stories in a single batch.

        Updates diversity scores, lifecycle states, and velocity metrics.
        Intended as a periodic background job — hourly is typical. Not called
        automatically by the clustering pipeline.

        Args:
            limit: Maximum stories to analyze per run. Default 100. Stories
                   are ordered by most recently updated.

        Returns:
            Dict with keys:
                analyzed — number of stories analyzed
                updated  — number of stories with updated metadata
                errors   — number of stories that failed analysis
                error_details — list of error detail strings
        """
        response = await self._make_request(
            method="POST",
            endpoint="/v1/stories/analyze-batch",
            params={"limit": limit},
            data={},
        )
        return response
