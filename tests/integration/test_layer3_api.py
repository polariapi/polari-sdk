"""
Integration test for Layer 3 Intelligence Graph.

Run from /opt/polari/polari-sdk/:
    POLARI_API_KEY=pk_live_... python3 tests/integration/test_layer3_api.py

Note: Layer 3 requires a Professional or Enterprise tier key.
      Starter keys will receive a 403 tier_restricted response.
"""

import asyncio
import logging

from polari import PolariClient
from conftest import get_api_key

logging.basicConfig(level=logging.WARNING)

LAYER0_URL = "https://layer0.api.polariapi.com"
LAYER3_URL = "https://layer3.api.polariapi.com"
API_KEY    = get_api_key()

# Known cluster from Layer 2 tests — update if cluster has expired
KNOWN_CLUSTER_ID = "clus_b1e2b4daeda0"


async def test_layer3_stats():
    """Test graph statistics endpoint."""

    async with PolariClient(
        api_key=API_KEY,
        base_url=LAYER0_URL,
        layer3_url=LAYER3_URL,
        timeout=30,
    ) as client:

        stats = await client.layer3.get_stats()

        assert "entity_relationships" in stats, f"Missing 'entity_relationships' in stats: {list(stats.keys())}"
        assert "cluster_relationships" in stats, f"Missing 'cluster_relationships' in stats: {list(stats.keys())}"
        assert "narrative_threads" in stats, f"Missing 'narrative_threads' in stats: {list(stats.keys())}"
        assert "trending_entities" in stats, f"Missing 'trending_entities' in stats: {list(stats.keys())}"

        print(f"✅ get_stats(): entity_relationships={stats['entity_relationships']}  "
              f"cluster_relationships={stats['cluster_relationships']}  "
              f"narrative_threads={stats['narrative_threads']}  "
              f"trending_entities={stats['trending_entities']}")

        print("\n✅ test_layer3_stats passed")


async def test_layer3_cluster_relationships():
    """Test cluster relationship lookup for a known cluster."""

    async with PolariClient(
        api_key=API_KEY,
        base_url=LAYER0_URL,
        layer3_url=LAYER3_URL,
        timeout=30,
    ) as client:

        result = await client.layer3.get_cluster_relationships(KNOWN_CLUSTER_ID)

        assert isinstance(result, dict), f"Expected dict response, got {type(result)}"
        print(f"✅ get_cluster_relationships({KNOWN_CLUSTER_ID}): {result}")

        print("\n✅ test_layer3_cluster_relationships passed")


async def test_layer3_trending_entities():
    """Test trending entities endpoint."""

    async with PolariClient(
        api_key=API_KEY,
        base_url=LAYER0_URL,
        layer3_url=LAYER3_URL,
        timeout=30,
    ) as client:

        result = await client.layer3.get_trending_entities(min_velocity=0.1, limit=10)

        assert isinstance(result, dict), f"Expected dict response, got {type(result)}"
        print(f"✅ get_trending_entities(): {result}")

        print("\n✅ test_layer3_trending_entities passed")


if __name__ == "__main__":
    asyncio.run(test_layer3_stats())
    asyncio.run(test_layer3_cluster_relationships())
    asyncio.run(test_layer3_trending_entities())