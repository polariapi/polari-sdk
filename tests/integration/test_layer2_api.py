"""
Integration test for Layer 2 Story Clustering.

Run from /opt/polari/polari-sdk/:
    POLARI_API_KEY=pk_live_... python3 tests/integration/test_layer2_api.py
"""

import asyncio
import logging

from polari import PolariClient, ArticleInput
from conftest import fresh_url, get_api_key

logging.basicConfig(level=logging.WARNING)

LAYER0_URL = "https://layer0.api.polariapi.com"
LAYER1_URL = "https://layer1.api.polariapi.com"
LAYER2_URL = "https://layer2.api.polariapi.com"
API_KEY    = get_api_key()


async def _pipeline(client, article: ArticleInput) -> str:
    """Run an article through L0 → L1, return article_id ready for L2."""
    l0 = await client.layer0.analyze(article)
    print(f"  L0: {l0.article_id}  quality={l0.quality_score:.3f}")

    await client.layer1.process(
        article_id=l0.article_id,
        title=article.title,
        content=article.content,
        url=str(article.url) if article.url else None,
    )
    print(f"  L1: processed")

    return l0.article_id


async def test_layer2_single():
    """Cluster a single article and inspect the result."""

    async with PolariClient(
        api_key=API_KEY,
        base_url=LAYER0_URL,
        layer1_url=LAYER1_URL,
        layer2_url=LAYER2_URL,
        timeout=60,
    ) as client:

        article = ArticleInput(
            title="Federal Reserve Holds Rates Steady Amid Cooling Inflation Data",
            content=(
                "The Federal Reserve held its benchmark interest rate steady on Wednesday, "
                "citing recent data showing inflation cooling toward the central bank's two "
                "percent target. Fed Chair Jerome Powell said policymakers remain cautious "
                "and want to see several more months of positive data before considering cuts. "
                "The decision was unanimous among voting members of the Federal Open Market "
                "Committee, which sets borrowing costs for the world's largest economy. "
                "\n\n"
                "Consumer price index data released earlier this month showed headline "
                "inflation running at 2.4 percent annually, down from a peak of 9.1 percent "
                "in June 2022. Core inflation, which strips out volatile food and energy "
                "prices, came in at 2.8 percent year over year, still above target but "
                "continuing its downward trajectory. Powell acknowledged the progress but "
                "warned the committee was in no hurry to declare victory."
            ),
            url=fresh_url("https://example.com/fed-rates-hold-l2"),
            source="Example Financial News",
        )

        print("Running pipeline (L0 → L1)...")
        article_id = await _pipeline(client, article)

        print(f"Clustering article_id={article_id}...")
        result = await client.layer2.cluster(article_id)

        assert result.cluster_id, f"cluster() returned no cluster_id: {result}"
        print(f"✅ cluster(): cluster_id={result.cluster_id}  "
              f"is_new={result.is_new}  confidence={result.confidence:.3f}")

        print("\n✅ test_layer2_single passed")


async def test_layer2_list_stories():
    """Verify list_stories returns expected structure."""

    async with PolariClient(
        api_key=API_KEY,
        base_url=LAYER0_URL,
        layer2_url=LAYER2_URL,
        timeout=30,
    ) as client:

        stories = await client.layer2.list_stories(limit=5)

        assert "stories" in stories, f"Expected 'stories' key in response, got: {list(stories.keys())}"
        print(f"✅ list_stories(): {len(stories['stories'])} stories returned")

        print("\n✅ test_layer2_list_stories passed")


async def test_layer2_batch():
    """Cluster a batch of two articles."""

    async with PolariClient(
        api_key=API_KEY,
        base_url=LAYER0_URL,
        layer1_url=LAYER1_URL,
        layer2_url=LAYER2_URL,
        timeout=90,
    ) as client:

        articles = [
            ArticleInput(
                title="Fed Holds Rates — Source A",
                content=(
                    "The Federal Reserve kept interest rates unchanged at its June meeting, "
                    "with Chair Jerome Powell indicating the committee needs more confidence "
                    "that inflation is sustainably moving toward its two percent target before "
                    "beginning to reduce the federal funds rate. Policymakers voted unanimously "
                    "to maintain the current target range, citing mixed signals in recent "
                    "economic data including a resilient labor market and still-elevated "
                    "core inflation readings that have proven slower to decline than expected."
                ),
                url=fresh_url("https://example.com/fed-hold-source-a"),
                source="Source A",
            ),
            ArticleInput(
                title="Fed Holds Rates — Source B",
                content=(
                    "Interest rates remained on hold after the Federal Reserve's latest policy "
                    "meeting, as officials said they wanted to see sustained progress on "
                    "inflation before cutting borrowing costs. Jerome Powell, speaking at a "
                    "press conference after the decision, said the Fed was not in a rush and "
                    "would be data-dependent going forward. Markets largely expected the hold "
                    "and focused on Powell's guidance about the potential timing and pace of "
                    "eventual rate reductions later in the year."
                ),
                url=fresh_url("https://example.com/fed-hold-source-b"),
                source="Source B",
            ),
        ]

        print("Running pipeline for batch articles (L0 → L1)...")
        article_ids = []
        for a in articles:
            aid = await _pipeline(client, a)
            article_ids.append(aid)

        print(f"Clustering batch: {article_ids}")
        batch_result = await client.layer2.cluster_batch(article_ids)

        assert len(batch_result.clusters) > 0, f"cluster_batch() returned no clusters"
        assert len(batch_result.clusters) == len(article_ids), (
            f"Expected {len(article_ids)} cluster results, got {len(batch_result.clusters)}"
        )

        for summary in batch_result.clusters:
            print(f"  cluster_id={summary.cluster_id}  is_new={summary.is_new}")

        print(f"\n✅ test_layer2_batch passed  "
              f"(clustered={batch_result.stats.articles_clustered}  singletons={batch_result.stats.singleton_articles})")


if __name__ == "__main__":
    asyncio.run(test_layer2_single())
    asyncio.run(test_layer2_list_stories())
    asyncio.run(test_layer2_batch())