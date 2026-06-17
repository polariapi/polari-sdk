"""Polari SDK — basic usage example.

Demonstrates a full L0 → L1 → L2 pipeline with a L3 trends read.
Run from the SDK root:

    export POLARI_API_KEY="pk_live_..."
    python3 examples/basic_usage.py
"""

import asyncio
import os

from polari import (
    ArticleInput,
    ClusterBatchResult,
    ClusterResult,
    PolariClient,
)


API_KEY = os.environ.get("POLARI_API_KEY", "pk_live_...")

LAYER0_URL = os.environ.get("POLARI_LAYER0_URL", "https://layer0.api.polariapi.com")
LAYER1_URL = os.environ.get("POLARI_LAYER1_URL", "https://layer1.api.polariapi.com")
LAYER2_URL = os.environ.get("POLARI_LAYER2_URL", "https://layer2.api.polariapi.com")
LAYER3_URL = os.environ.get("POLARI_LAYER3_URL", "https://layer3.api.polariapi.com")


# ── Sample articles ───────────────────────────────────────────────────────────

ARTICLES = [
    ArticleInput(
        title="Federal Reserve holds interest rates steady amid inflation concerns",
        content=(
            "The Federal Reserve held interest rates steady on Wednesday, pausing its "
            "rate-cutting cycle as policymakers weigh persistent inflation against signs "
            "of a cooling labor market. Fed Chair Jerome Powell said the central bank "
            "remains data-dependent and is in no rush to adjust policy. The decision was "
            "unanimous. Markets had largely priced in the hold after stronger-than-expected "
            "CPI data earlier this month. Treasury yields edged higher following the "
            "announcement as investors recalibrated rate-cut expectations for later in the year."
        ),
        url="https://reuters.com/fed-rates-hold-2026",
        source="Reuters",
    ),
    ArticleInput(
        title="Fed keeps rates unchanged, signals patience on cuts",
        content=(
            "The Federal Open Market Committee voted to keep the federal funds rate in its "
            "current target range, citing continued uncertainty around the inflation outlook. "
            "Jerome Powell, speaking at a press conference after the decision, emphasized that "
            "the committee wants to see more progress on inflation before easing further. "
            "Several analysts had anticipated at least one cut by mid-year, but the latest "
            "statement suggests the timeline may slip. Stock markets fell modestly on the news "
            "while the dollar strengthened against major currencies."
        ),
        url="https://bloomberg.com/fed-fomc-hold-rates-2026",
        source="Bloomberg",
    ),
]


# ── Pipeline ──────────────────────────────────────────────────────────────────

async def run_pipeline(client: PolariClient, article: ArticleInput) -> ClusterResult:
    """Run a single article through L0 → L1 → L2."""

    # Layer 0: quality scoring + token embeddings
    l0 = await client.layer0.analyze(article)
    print(f"  L0  id={l0.article_id}  quality={l0.quality_score:.3f}  tokens={l0.token_count}")

    if l0.quality_score < 0.53:
        print(f"  ↳  quality below threshold, skipping L1/L2")
        return None

    # Layer 1: entity extraction + sentence semantics
    l1 = await client.layer1.process(
        article_id=l0.article_id,
        title=article.title,
        content=article.content,
        url=article.url,
    )
    entities = l1.entities or {}
    orgs    = entities.get("ORG", [])
    persons = entities.get("PERSON", [])
    print(
        f"  L1  sentences={l1.stats.sentence_count}  "
        f"entities={l1.stats.entity_count}  "
        f"orgs={orgs}  persons={persons}"
    )

    # Layer 2: story clustering
    l2 = await client.layer2.cluster(l0.article_id)
    status = "new cluster" if l2.is_new else ("already clustered" if l2.already_clustered else "joined existing")
    print(f"  L2  cluster={l2.cluster_id}  confidence={l2.confidence:.3f}  ({status})")

    return l2


async def run_batch_pipeline(client: PolariClient, articles: list[ArticleInput]) -> ClusterBatchResult:
    """Run a batch of articles through L0 → L1 → L2 batch endpoints."""

    print(f"\n── Batch pipeline ({len(articles)} articles) ──")

    # Layer 0 batch
    l0_results = await client.layer0.analyze_batch(articles)
    article_ids = [r.article_id for r in l0_results]
    print(f"  L0  processed {len(article_ids)} articles")

    # Layer 1 batch
    l1_inputs = [
        {
            "article_id": l0.article_id,
            "title": articles[i].title,
            "content": articles[i].content,
            "url": articles[i].url,
        }
        for i, l0 in enumerate(l0_results)
    ]
    l1_results = await client.layer1.process_batch(l1_inputs)
    print(f"  L1  processed {len(l1_results)} articles")

    # Layer 2 batch
    l2 = await client.layer2.cluster_batch(article_ids)
    print(
        f"  L2  clusters_formed={l2.stats.clusters_formed}  "
        f"clustering_rate={l2.stats.clustering_rate:.0%}  "
        f"singletons={l2.stats.singleton_articles}"
    )
    for summary in l2.clusters:
        print(f"      cluster={summary.cluster_id}  articles={summary.article_count}  sources={summary.source_count}")

    return l2


async def show_trends(client: PolariClient) -> None:
    """Read trending entities from Layer 3 (Professional tier required)."""

    print("\n── Layer 3: trending entities ──")
    try:
        result = await client.layer3.get_trending_entities(min_velocity=1.0, limit=5)
        trends = result.get("trends", [])
        if not trends:
            print("  no trends above threshold")
            return
        for t in trends:
            print(f"  {t['entity']:<20} velocity={t['velocity']:.1f}  mentions={t['mentions']}")
    except Exception as e:
        print(f"  Layer 3 unavailable (tier restriction or service down): {e}")


# ── Entry point ───────────────────────────────────────────────────────────────

async def main() -> None:
    async with PolariClient(
        api_key=API_KEY,
        base_url=LAYER0_URL,
        layer1_url=LAYER1_URL,
        layer2_url=LAYER2_URL,
        layer3_url=LAYER3_URL,
        timeout=60,
    ) as client:

        # Single-article pipeline
        for i, article in enumerate(ARTICLES):
            print(f"\n── Article {i + 1}: {article.title[:60]}… ──")
            await run_pipeline(client, article)

        # Batch pipeline (same articles — will cluster together)
        await run_batch_pipeline(client, ARTICLES)

        # Layer 3 trends
        await show_trends(client)

        # Cost summary
        cost = client.get_cost_summary()
        print(f"\n── Cost summary ──")
        print(f"  total calls={cost.total_calls}  total=${cost.total_cost:.4f}")
        for layer, c in cost.cost_by_layer.items():
            if c > 0:
                print(f"  {layer}: ${c:.4f}")


if __name__ == "__main__":
    asyncio.run(main())
