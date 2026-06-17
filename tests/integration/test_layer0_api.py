"""
Integration test for Layer 0 Token Intelligence.

Run from /opt/polari/polari-sdk/:
    POLARI_API_KEY=pk_live_... python3 tests/integration/test_layer0_api.py
"""

import asyncio
import logging
import os

from polari import PolariClient, ArticleInput

logging.basicConfig(level=logging.WARNING)

LAYER0_URL = "http://localhost:8003"
API_KEY    = os.environ.get("POLARI_API_KEY", "pk_live_9a1957975ba4a2005fc889b88f932355c228c3bcef26072cec055120e2126b81")


async def test_layer0_single_article():
    """Test single article processing."""

    async with PolariClient(
        api_key=API_KEY,
        base_url=LAYER0_URL,
        timeout=60,
    ) as client:

        article = ArticleInput(
            title="OpenAI Announces GPT-5 with Revolutionary Capabilities",
            content=(
                "OpenAI has unveiled GPT-5, its most powerful language model to date. "
                "The model demonstrates unprecedented reasoning capabilities and has scored "
                "in the 99th percentile on multiple academic benchmarks. CEO Sam Altman "
                "announced the model at a press event in San Francisco."
            ),
            url="https://techcrunch.com/gpt5-announcement",
            source="TechCrunch",
        )

        result = await client.layer0.analyze(article)

        assert result.article_id is not None
        assert 0.0 <= result.quality_score <= 1.0
        assert result.token_count > 0

        print(f"✓ Article processed successfully")
        print(f"  ID:       {result.article_id}")
        print(f"  Quality:  {result.quality_score:.3f}")
        print(f"  Tokens:   {result.token_count}")

        metrics = client.get_metrics()
        cost = client.get_cost_summary()
        print(f"  Metrics:  {metrics.total_requests} request, {metrics.successful_requests} successful, {metrics.failed_requests} failed")
        print(f"  Cost:     ${cost.total_cost:.3f}")


async def test_layer0_batch():
    """Test batch processing using /v1/process/batch (concurrent polling)."""

    async with PolariClient(
        api_key=API_KEY,
        base_url=LAYER0_URL,
        timeout=120,
    ) as client:

        articles = [
            ArticleInput(
                title=f"Batch Article {i}",
                content="The Federal Reserve held interest rates steady, citing cooling inflation. "
                        "Chair Powell noted the labor market remains resilient despite tightening. " * 2,
                url=f"https://example.com/batch-{i}",
                source="Reuters",
            )
            for i in range(5)
        ]

        results = await client.layer0.analyze_batch(articles, batch_size=5)

        assert len(results) == 5
        for i, r in enumerate(results):
            assert r.article_id is not None
            assert r.quality_score > 0
            print(f"  {i+1}. Quality: {r.quality_score:.3f}, Tokens: {r.token_count}")

        metrics = client.get_metrics()
        print(f"✓ Batch completed:")
        print(f"  Total requests: {metrics.total_requests}")
        print(f"  Avg latency: {metrics.average_latency:.3f}s")


async def test_layer0_health():
    """Test health check."""

    async with PolariClient(
        api_key=API_KEY,
        base_url=LAYER0_URL,
        timeout=10,
    ) as client:

        health = await client.health_check()

        assert health.status in ("healthy", "degraded")
        assert health.layers.get("layer0") is True

        print(f"✓ Health check:")
        print(f"  Status:   {health.status}")
        print(f"  Layer0:   {'✓' if health.layers.get('layer0') else '✗'}")
        print(f"  Latency:  {health.latency_ms:.1f}ms")


if __name__ == "__main__":
    print("=" * 60)
    print("Layer 0 Integration Tests")
    print("=" * 60)

    print("\n── Single article ──")
    asyncio.run(test_layer0_single_article())

    print("\n── Batch (5 articles, concurrent) ──")
    asyncio.run(test_layer0_batch())

    print("\n── Health check ──")
    asyncio.run(test_layer0_health())

    print("\n" + "=" * 60)
    print("All tests completed!")
    print("=" * 60)