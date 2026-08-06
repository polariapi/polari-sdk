"""
Integration test for Echo Layer public discourse enrichment.

Run from /opt/polari/polari-sdk/:
    POLARI_API_KEY=pk_live_... python3 tests/integration/test_echo_api.py

Note: Echo requires a Professional or Enterprise tier key (same gate as
      Layer 3, fixed Aug 6 2026 — see verify_layer3 import in Echo's main.py).
      Starter keys will receive a 403 tier_restricted response.
"""

import asyncio
import logging

from polari import PolariClient
from conftest import get_api_key

logging.basicConfig(level=logging.WARNING)

LAYER0_URL = "https://layer0.api.polariapi.com"
ECHO_URL   = "https://echo.api.polariapi.com"
API_KEY    = get_api_key()

KNOWN_STORY_ID = "clus_6736858d7ddd"


async def test_echo_health_check():
    async with PolariClient(
        api_key=API_KEY, base_url=LAYER0_URL, echo_url=ECHO_URL, timeout=30,
    ) as client:
        healthy = await client.echo.health_check()
        assert healthy is True, "Echo health check failed"
        print("✅ test_echo_health_check passed")


async def test_echo_story_enrichment():
    async with PolariClient(
        api_key=API_KEY, base_url=LAYER0_URL, echo_url=ECHO_URL, timeout=30,
    ) as client:
        result = await client.echo.get_story_enrichment(KNOWN_STORY_ID)
        assert result["story_id"] == KNOWN_STORY_ID
        assert result["count"] >= 1
        platforms = [e["platform"] for e in result["enrichments"]]
        print(f"✅ get_story_enrichment({KNOWN_STORY_ID}): platforms={platforms}")
        print("✅ test_echo_story_enrichment passed")


async def test_echo_stories_batch():
    async with PolariClient(
        api_key=API_KEY, base_url=LAYER0_URL, echo_url=ECHO_URL, timeout=30,
    ) as client:
        result = await client.echo.get_stories_enrichment([KNOWN_STORY_ID])
        assert KNOWN_STORY_ID in result["enrichments"]
        print(f"✅ get_stories_enrichment(): found={result['found']} missing={result['missing']}")
        print("✅ test_echo_stories_batch passed")


async def test_echo_trending():
    async with PolariClient(
        api_key=API_KEY, base_url=LAYER0_URL, echo_url=ECHO_URL, timeout=30,
    ) as client:
        result = await client.echo.get_trending(min_controversy=0.5, limit=10)
        assert "trending" in result
        print(f"✅ get_trending(): count={result['count']}")
        print("✅ test_echo_trending passed")


async def test_echo_search_entity_scopes():
    async with PolariClient(
        api_key=API_KEY, base_url=LAYER0_URL, echo_url=ECHO_URL, timeout=30,
    ) as client:
        for scope in ("editorial", "public", "novel", "any"):
            result = await client.echo.search(entity="Iran", entity_scope=scope, limit=5)
            assert "results" in result
            print(f"✅ search(entity='Iran', entity_scope='{scope}'): count={result['count']}")
        print("✅ test_echo_search_entity_scopes passed")


async def test_echo_search_multiplatform():
    async with PolariClient(
        api_key=API_KEY, base_url=LAYER0_URL, echo_url=ECHO_URL, timeout=30,
    ) as client:
        result = await client.echo.search(platform=["reddit", "bluesky"], limit=5)
        assert result["filters"]["platform"] == "reddit,bluesky"
        print(f"✅ search(platform=['reddit','bluesky']): count={result['count']}")
        print("✅ test_echo_search_multiplatform passed")


async def test_echo_search_counter_narrative_filter():
    async with PolariClient(
        api_key=API_KEY, base_url=LAYER0_URL, echo_url=ECHO_URL, timeout=30,
    ) as client:
        result = await client.echo.search(counter_narrative=True, limit=10)
        for row in result["results"]:
            assert row["counter_narrative_detected"] is True
        print(f"✅ search(counter_narrative=True): count={result['count']}")
        print("✅ test_echo_search_counter_narrative_filter passed")


async def test_echo_search_inactive_platform_returns_empty():
    async with PolariClient(
        api_key=API_KEY, base_url=LAYER0_URL, echo_url=ECHO_URL, timeout=30,
    ) as client:
        result = await client.echo.search(platform="mastodon", limit=5)
        assert result["results"] == []
        print("✅ search(platform='mastodon'): correctly returned empty")
        print("✅ test_echo_search_inactive_platform_returns_empty passed")


async def test_echo_search_invalid_entity_scope():
    async with PolariClient(
        api_key=API_KEY, base_url=LAYER0_URL, echo_url=ECHO_URL, timeout=30,
    ) as client:
        try:
            await client.echo.search(entity="Iran", entity_scope="bogus")
            raised = False
        except ValueError:
            raised = True
        assert raised, "Expected ValueError for invalid entity_scope"
        print("✅ search(entity_scope='bogus'): correctly raised ValueError")
        print("✅ test_echo_search_invalid_entity_scope passed")


if __name__ == "__main__":
    asyncio.run(test_echo_health_check())
    asyncio.run(test_echo_story_enrichment())
    asyncio.run(test_echo_stories_batch())
    asyncio.run(test_echo_trending())
    asyncio.run(test_echo_search_entity_scopes())
    asyncio.run(test_echo_search_multiplatform())
    asyncio.run(test_echo_search_counter_narrative_filter())
    asyncio.run(test_echo_search_inactive_platform_returns_empty())
    asyncio.run(test_echo_search_invalid_entity_scope())
    print("\n✅ All Echo integration tests passed")
