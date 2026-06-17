"""Layer 0: Token Intelligence implementation."""

import asyncio
import logging
import time
from typing import List, Union

from ..exceptions import ProcessingError, TimeoutError
from ..types import ArticleInput, Layer0Result
from .base import BaseLayer

logger = logging.getLogger(__name__)


class Layer0(BaseLayer):
    """Layer 0: Token Intelligence API.

    Provides:
    - Quality scoring
    - Token embeddings
    - Deduplication detection
    - Content hashing

    Note: This API uses async job processing with polling.
    """

    def __init__(self, client, base_url: str = None):
        url = base_url or getattr(client.config, "layer0_url", "http://localhost:8003")
        super().__init__(
            http_client=client._http_client,
            config=client.config,
            metrics=client._metrics,
            cost_tracker=client._cost_tracker,
        )
        self.base_url = url
        self.layer_name = "layer0"

    def get_endpoint(self) -> str:
        return "/v1/process"

    async def _poll_job_status(
        self, job_id: str, max_wait: int = 30, poll_interval: float = 0.5
    ) -> dict:
        """Poll job status until completion.

        Raises:
            TimeoutError: If job doesn't complete within max_wait seconds
            ProcessingError: If job fails
        """
        start_time = time.time()

        while time.time() - start_time < max_wait:
            status_response = await self._make_request(
                method="GET",
                endpoint=f"/v1/status/{job_id}",
            )

            status = status_response.get("status")

            if status == "completed":
                return status_response
            elif status == "failed":
                error = status_response.get("error_message", "Unknown error")
                raise ProcessingError(f"Job {job_id} failed: {error}")

            await asyncio.sleep(poll_interval)

        raise TimeoutError(f"Job {job_id} did not complete within {max_wait}s")

    async def _fetch_article(self, article_id: str, include_embedding: bool = False) -> dict:
        """Fetch processed article data."""
        params = {"include_embedding": "true"} if include_embedding else {}
        response = await self._make_request(
            method="GET",
            endpoint=f"/v1/article/{article_id}",
            params=params,
        )
        if not response.get("article_id"):
            raise ProcessingError(f"Failed to fetch article {article_id}")
        return response

    def _build_metadata(self, article: ArticleInput) -> dict:
        """Build metadata dict from ArticleInput."""
        metadata = {"title": article.title}
        if article.url:
            metadata["url"] = str(article.url)
        if article.source:
            metadata["source"] = article.source
        if article.author:
            metadata["author"] = article.author
        if article.published_at:
            metadata["published_date"] = article.published_at.isoformat()
        if article.metadata:
            metadata.update({k: v for k, v in article.metadata.items() if v is not None})
        return metadata

    def _map_article_to_result(self, article_data: dict, is_duplicate: bool = False) -> Layer0Result:
        """Map raw article dict to Layer0Result."""
        return Layer0Result(
            article_id=article_data.get("article_id"),
            quality_score=article_data.get("quality_score", 0.0),
            token_count=article_data.get("token_count", 0),
            embedding=article_data.get("embedding", [0.0] * 384),
            semantic_hash=article_data.get("semantic_hash"),
            processing_time=0.0,
            is_duplicate=is_duplicate, 
        )

    async def analyze(self, article: ArticleInput, include_embedding: bool = False) -> Layer0Result:
        """Analyze a single article.

        Args:
            article: Article to process
            include_embedding: If True, fetches 384-dim embedding from ChromaDB (adds ~1.5KB per article)
        """
        start_time = time.time()
        retries = 0

        try:
            job_response = await self._make_request(
                method="POST",
                endpoint=self.get_endpoint(),
                data={"text": article.content, "metadata": self._build_metadata(article)},
            )

            job_id = job_response.get("job_id")
            article_id = job_response.get("article_id")
            is_duplicate = job_response.get("is_duplicate", False)

            if not job_id or not article_id:
                raise ProcessingError("Invalid job response: missing job_id or article_id")

            await self._poll_job_status(job_id, max_wait=30)
            article_data = await self._fetch_article(article_id, include_embedding=include_embedding)

            result = self._map_article_to_result(article_data, is_duplicate=is_duplicate)

            latency = time.time() - start_time
            self.metrics.record_request(layer=self.layer_name, success=True, latency=latency, retries=retries)
            self.cost_tracker.record_call(layer=self.layer_name, count=1)

            return result

        except Exception as e:
            latency = time.time() - start_time
            self.metrics.record_request(layer=self.layer_name, success=False, latency=latency, retries=retries)
            logger.error(f"Layer0 processing failed: {e}")
            raise ProcessingError(f"Failed to process article: {e}") from e

    async def analyze_batch(
        self, articles: List[ArticleInput], batch_size=None, include_embedding: bool = False
    ) -> List[Layer0Result]:
        """Analyze multiple articles using the batch endpoint.

        Submits all articles in one request, then polls all jobs concurrently,
        then fetches all results. Significantly faster than sequential analyze().

        Args:
            articles: List of articles to process
            batch_size: Max articles per batch API call (default: config.default_batch_size)

        Returns:
            List of Layer0Result objects in the same order as input
        """
        if not articles:
            return []

        batch_size = batch_size or self.config.default_batch_size
        all_results = []

        for i in range(0, len(articles), batch_size):
            batch = articles[i: i + batch_size]
            logger.info(f"Processing batch {i // batch_size + 1} ({len(batch)} articles)")

            batch_results = await self._analyze_batch_chunk(batch, include_embedding=include_embedding)

            all_results.extend(batch_results)

        logger.info(f"Batch complete: {len(all_results)}/{len(articles)} articles processed")
        return all_results

    async def _analyze_batch_chunk(
        self, articles: List[ArticleInput], include_embedding: bool = False
    ) -> List[Layer0Result]:
        """Submit a chunk to /v1/process/batch, poll all jobs concurrently, fetch results."""
        start_time = time.time()

        # Submit all at once
        payload = {
            "articles": [
                {"text": a.content, "metadata": self._build_metadata(a)}
                for a in articles
            ]
        }

        try:
            batch_response = await self._make_request(
                method="POST",
                endpoint="/v1/process/batch",
                data=payload,
            )
        except Exception as e:
            logger.warning(f"Batch endpoint failed ({e}), falling back to sequential")
            results = []
            for article in articles:
                try:
                    results.append(await self.analyze(article))
                except Exception as exc:
                    logger.error(f"Sequential fallback failed for {article.url}: {exc}")
            return results

        jobs = batch_response.get("jobs", [])
        if not jobs:
            raise ProcessingError("Batch response contained no jobs")

        # Poll all jobs concurrently
        async def poll_and_fetch(job: dict) -> Layer0Result:
            job_id = job.get("job_id")
            article_id = job.get("article_id")
            if not job_id or not article_id:
                raise ProcessingError(f"Invalid job entry: {job}")
            await self._poll_job_status(job_id, max_wait=60)
            article_data = await self._fetch_article(article_id, include_embedding=include_embedding)

            return self._map_article_to_result(article_data)

        results = await asyncio.gather(*[poll_and_fetch(j) for j in jobs], return_exceptions=True)

        # Separate successes from failures
        final = []
        for i, r in enumerate(results):
            if isinstance(r, Exception):
                logger.error(f"Failed to process article {i} in batch: {r}")
            else:
                final.append(r)

        latency = time.time() - start_time
        self.metrics.record_request(layer=self.layer_name, success=True, latency=latency, retries=0)
        self.cost_tracker.record_call(layer=self.layer_name, count=len(final))

        return final

    async def health_check(self) -> bool:
        """Check Layer 0 health."""
        try:
            await self._make_request(method="GET", endpoint="/health")
            return True
        except Exception as e:
            logger.error(f"Layer0 health check failed: {e}")
            return False

    async def process(self, text: str, metadata: dict = None) -> Layer0Result:
        """Alias for analyze() accepting raw text + metadata dict."""
        article = ArticleInput(
            content=text,
            title=metadata.get("title", "") if metadata else "",
            url=metadata.get("url") if metadata else None,
            source=metadata.get("source") if metadata else None,
        )
        return await self.analyze(article)

    async def search(
        self,
        query: str,
        limit: int = 10,
    ) -> dict:
        """
        Semantic search across all processed articles using embedding similarity.

        Finds conceptually related articles even when the query shares no exact
        terms with the source text. Results are token-level — a single article
        may appear multiple times if several of its tokens match. Deduplicate
        on result["metadata"]["source_id"] to get unique articles.

        Args:
            query: Natural language search query (embedded at request time).
            limit: Maximum results to return. Default 10, max 100.

        Returns:
            Dict with keys:
                success        — bool
                query          — echoed query string
                results_count  — number of results returned
                results        — list of token-level match objects, each with:
                                   token_id, text, distance, metadata
                                 metadata keys: title, source, url, source_id,
                                   published_date, importance, entity_type,
                                   context_sentiment

        Example:
            results = await client.layer0.search("federal reserve interest rates", limit=50)
            # Deduplicate to unique articles, best match per article:
            seen = {}
            for r in results["results"]:
                sid = r["metadata"]["source_id"]
                if sid not in seen or r["distance"] < seen[sid]["distance"]:
                    seen[sid] = r
            articles = sorted(seen.values(), key=lambda x: x["distance"])
        """
        response = await self._make_request(
            method="GET",
            endpoint="/v1/search",
            params={"query": query, "limit": limit},
        )
        self.cost_tracker.record_call(layer=self.layer_name, count=1)
        return response