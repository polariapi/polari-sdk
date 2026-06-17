"""Layer 3 - Intelligence Graph."""

import logging
from typing import Any, Dict, List, Optional

from polari.layers.base import BaseLayer

logger = logging.getLogger(__name__)


class Layer3(BaseLayer):
    """
    Layer 3: Intelligence Graph

    Maps relationships between clusters and tracks trending entities
    across the full story landscape. Pro+ tier required.

    Endpoints:
        GET  /v1/graph/stats                            — graph statistics
        GET  /v1/graph/cluster/{cluster_id}/relationships — cluster relationships
        GET  /v1/trends/entities                        — trending entities
        POST /v1/graph/build                            — trigger graph rebuild

    Usage:
        async with PolariClient(api_key="pk_...", layer3_url="http://localhost:8006") as client:
            stats = await client.layer3.get_stats()
            trends = await client.layer3.get_trending_entities(limit=20)
            rels = await client.layer3.get_cluster_relationships("clus_xxx")
    """

    def __init__(self, client, base_url: str = None):
        url = base_url or getattr(client.config, "layer3_url", "http://localhost:8006")
        super().__init__(
            http_client=client._http_client,
            config=client.config,
            metrics=client._metrics,
            cost_tracker=client._cost_tracker,
        )
        self.base_url = url
        self.layer_name = "layer3"

    def get_endpoint(self) -> str:
        return "/v1/graph"

    async def health_check(self) -> bool:
        """Check Layer 3 service health."""
        try:
            response = await self._make_request(method="GET", endpoint="/health")
            return response.get("status") == "healthy"
        except Exception:
            return False

    async def get_stats(self) -> Dict[str, Any]:
        """
        Get intelligence graph statistics.

        Returns:
            Dict with keys:
                entity_relationships  — total entity relationship edges
                cluster_relationships — total cluster relationship edges
                narrative_threads     — active narrative threads
                trending_entities     — count of currently trending entities
        """
        response = await self._make_request(method="GET", endpoint="/v1/graph/stats")
        self.cost_tracker.record_call(layer=self.layer_name, count=1)
        return response

    async def get_cluster_relationships(
        self, cluster_id: str
    ) -> Dict[str, Any]:
        """
        Get relationships for a cluster — which other clusters share entities with it.

        Args:
            cluster_id: Story/cluster ID (e.g. clus_xxx)

        Returns:
            Dict with keys:
                cluster_id    — the queried cluster
                relationships — list of relationship objects, each with:
                                  source, target, type, confidence
        """
        response = await self._make_request(
            method="GET",
            endpoint=f"/v1/graph/cluster/{cluster_id}/relationships",
        )
        self.cost_tracker.record_call(layer=self.layer_name, count=1)
        logger.info(
            f"✅ Cluster {cluster_id}: "
            f"{len(response.get('relationships', []))} relationships"
        )
        return response

    async def get_trending_entities(
        self,
        min_velocity: float = 2.0,
        limit: int = 20,
    ) -> Dict[str, Any]:
        """
        Get trending entities ranked by velocity (mention growth rate).

        Args:
            min_velocity: Minimum velocity score to include (default 2.0)
            limit: Maximum entities to return (default 20)

        Returns:
            Dict with keys:
                trends — list of trend objects, each with:
                           entity, velocity, mentions
                count  — number of trends returned
        """
        response = await self._make_request(
            method="GET",
            endpoint="/v1/trends/entities",
            params={"min_velocity": min_velocity, "limit": limit},
        )
        self.cost_tracker.record_call(layer=self.layer_name, count=1)
        logger.info(f"✅ Trending entities: {response.get('count', 0)} results")
        return response

    async def build_graph(self) -> Dict[str, Any]:
        """
        Trigger a full graph rebuild from current story data.

        This is an admin/maintenance operation — typically run on a schedule
        rather than per-request. Rebuilds entity relationships, cluster
        relationships, and narrative threads.

        Returns:
            Build result dict
        """
        response = await self._make_request(
            method="POST",
            endpoint="/v1/graph/build",
            data={},
        )
        self.cost_tracker.record_call(layer=self.layer_name, count=1)
        logger.info("✅ Graph build triggered")
        return response
