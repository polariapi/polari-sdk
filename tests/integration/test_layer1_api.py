"""
Integration test for Layer 1 Semantic Analysis.

Run from /opt/polari/polari-sdk/:
    POLARI_API_KEY=pk_live_... python3 tests/integration/test_layer1_api.py
"""

import asyncio
import logging

from polari import PolariClient, ArticleInput
from conftest import fresh_url, get_api_key

logging.basicConfig(level=logging.WARNING)  # Suppress SDK noise during tests

LAYER0_URL = "https://layer0.api.polariapi.com"
LAYER1_URL = "https://layer1.api.polariapi.com"
API_KEY    = get_api_key()


async def test_layer1_single():
    """Test single article through Layer 0 → Layer 1."""

    async with PolariClient(
        api_key=API_KEY,
        base_url=LAYER0_URL,
        layer1_url=LAYER1_URL,
        timeout=60,
    ) as client:

        # ── Layer 0 ──────────────────────────────────────────────────────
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
                "warned the committee was in no hurry to declare victory. "
                "\n\n"
                "Markets had largely priced in the hold, with futures traders assigning an "
                "85 percent probability to unchanged rates ahead of the announcement. The "
                "S&P 500 rose modestly following the decision, while Treasury yields edged "
                "lower as investors parsed Powell's press conference remarks for hints about "
                "the timing of the first rate cut. "
                "\n\n"
                "Several regional Fed presidents have recently made public statements "
                "suggesting the bar for cuts remains high. Dallas Fed President Lorie Logan "
                "said last week that she wants to see convincing evidence that inflation is "
                "sustainably moving toward target before supporting any reduction in the "
                "federal funds rate. Chicago Fed President Austan Goolsbee offered a more "
                "dovish take, arguing that holding rates too long risks unnecessary damage "
                "to the labor market. "
                "\n\n"
                "The labor market remains resilient, with unemployment at 3.9 percent and "
                "nonfarm payrolls adding 175,000 jobs in the most recent report, below "
                "expectations but still indicative of solid underlying demand for workers. "
                "Powell said the committee views the current rate level as sufficiently "
                "restrictive to bring inflation down without engineering a recession, though "
                "he acknowledged the path remained uncertain. The next policy meeting is "
                "scheduled for late July, with another inflation report due before then."
            ),
            url=fresh_url("https://example.com/fed-rates-hold"),
            source="Example Financial News",
        )

        layer0_result = await client.layer0.analyze(article)
        print(f"✅ Layer 0: article_id={layer0_result.article_id}  quality={layer0_result.quality_score:.3f}")

        assert layer0_result.quality_score >= 0.53, (
            f"Article scored {layer0_result.quality_score:.3f} — below 0.53 quality gate. "
            "Layer 1 will not process this article. Use more substantive content."
        )

        # ── Layer 1 ──────────────────────────────────────────────────────
        layer1_result = await client.layer1.process(
            article_id=layer0_result.article_id,
            title=article.title,
            content=article.content,
            url=str(article.url) if article.url else None,
        )

        assert layer1_result.success is True, "Layer 1 success flag is False"
        assert layer1_result.article_id == layer0_result.article_id, "article_id mismatch"
        assert layer1_result.stats.entity_count > 0, "Expected at least one entity"
        assert layer1_result.stats.sentence_count > 0, "Expected at least one sentence"

        print(f"✅ Layer 1: entities={layer1_result.stats.entity_count}  "
              f"sentences={layer1_result.stats.sentence_count}  "
              f"sentiment={layer1_result.sentiment_score:.3f} ({layer1_result.sentiment_label})")

        if layer1_result.sentences:
            print(f"   Sentences returned: {len(layer1_result.sentences)}")
        else:
            print("   ⚠️  sentences list empty — known limitation on cached articles (see open item #5)")

        print("\n✅ test_layer1_single passed")


if __name__ == "__main__":
    asyncio.run(test_layer1_single())