"""Polari SDK main client."""

import logging
from typing import Optional

import httpx

from .config import PolariConfig
from ._version import __version__
from .exceptions import ConfigurationError
from .layers.layer0 import Layer0
from .types import CostSummary, HealthStatus, Metrics
from .utils import CostTracker, MetricsCollector

logger = logging.getLogger(__name__)


class PolariClient:
    """Main entry point for Polari SDK.

    Example:
        >>> client = PolariClient(api_key="pk_...")
        >>> result = await client.layer0.analyze(article)
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = "http://localhost:8000",
        timeout: int = 30,
        max_retries: int = 3,
        enable_metrics: bool = True,
        enable_cost_tracking: bool = True,
        log_level: str = "INFO",
        **config_overrides,
        
    ):
        """Initialize Polari SDK client.

        Args:
            api_key: Polari API key
            base_url: Base API URL (Layer 0). Layer 1-3 URLs come from config or defaults.
            timeout: Request timeout in seconds
            max_retries: Maximum retry attempts
            enable_metrics: Enable performance metrics collection
            enable_cost_tracking: Enable cost tracking
            log_level: Logging level
            **config_overrides: Additional config overrides (e.g. layer1_url, layer2_url)
        """
        logging.basicConfig(
            level=getattr(logging, log_level.upper()),
            format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        )

        self.config = PolariConfig(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=max_retries,
            enable_metrics=enable_metrics,
            enable_cost_tracking=enable_cost_tracking,
            log_level=log_level,
            **config_overrides,
        )

        self._metrics = MetricsCollector(enabled=enable_metrics)
        self._cost_tracker = CostTracker(enabled=enable_cost_tracking)

        self._http_client = httpx.AsyncClient(
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": f"polari-sdk-python/{__version__}",
            },
            timeout=httpx.Timeout(
                timeout=timeout,
                connect=self.config.connect_timeout,
                read=self.config.read_timeout,
            ),
        )

        # Lazy-initialized layer instances
        self._layer0 = None
        self._layer1 = None
        self._layer2 = None
        self._layer3 = None
        self._echo = None
        self._corpus = None
        self._pipeline = None

    @property
    def layer0(self) -> "Layer0":
        """Layer 0: Token Intelligence (port 8003)."""
        if self._layer0 is None:
            from polari.layers.layer0 import Layer0
            self._layer0 = Layer0(self)
        return self._layer0

    @property
    def layer1(self):
        """Layer 1: Semantic Analysis (port 8004)."""
        if self._layer1 is None:
            from polari.layers.layer1 import Layer1
            layer1_url = getattr(self.config, "layer1_url", "http://localhost:8004")
            self._layer1 = Layer1(self, base_url=layer1_url)
        return self._layer1

    @property
    def layer2(self):
        """Layer 2: Story Clustering (port 8005)."""
        if self._layer2 is None:
            from polari.layers.layer2 import Layer2
            layer2_url = getattr(self.config, "layer2_url", "http://localhost:8005")
            self._layer2 = Layer2(self, base_url=layer2_url)
        return self._layer2

    @property
    def layer3(self):
        """Layer 3: Intelligence Graph (port 8006)."""
        if self._layer3 is None:
            from polari.layers.layer3 import Layer3
            layer3_url = getattr(self.config, "layer3_url", "http://localhost:8006")
            self._layer3 = Layer3(self, base_url=layer3_url)
        return self._layer3


    @property
    def echo(self):
        """Echo: Public Discourse Enrichment (port 8007)."""
        if self._echo is None:
            from polari.layers.echo import Echo
            echo_url = getattr(self.config, "echo_url", "http://localhost:8007")
            self._echo = Echo(self, base_url=echo_url)
        return self._echo

    @property
    def corpus(self):
        """Corpus: versioned documents in your private namespace."""
        if self._corpus is None:  # POLARI_SDK_040
            from polari.layers.corpus import Corpus
            self._corpus = Corpus(self, base_url=self.config.corpus_url)
        return self._corpus

    @property
    def pipeline(self):
        """Pipeline: sync article ingest through layers 0 to 2."""
        if self._pipeline is None:
            from polari.layers.pipeline import Pipeline
            self._pipeline = Pipeline(self, base_url=self.config.pipeline_url)
        return self._pipeline

    async def health_check(self) -> HealthStatus:
        """Check API health across all four layers concurrently.

        Returns:
            HealthStatus with per-layer results and overall status:
                healthy  — all four layers responding
                degraded — at least one layer responding
                down     — no layers responding
        """
        import asyncio
        import time

        start = time.time()
        results = await asyncio.gather(
            self.layer0.health_check(),
            self.layer1.health_check(),
            self.layer2.health_check(),
            self.layer3.health_check(),
            self.echo.health_check(), 
            return_exceptions=True,
        )
        layers_status = {
            "layer0": results[0] is True,
            "layer1": results[1] is True,
            "layer2": results[2] is True,
            "layer3": results[3] is True,
            "echo": results[4] is True,
        }
        latency_ms = (time.time() - start) * 1000

        if all(layers_status.values()):
            status = "healthy"
        elif any(layers_status.values()):
            status = "degraded"
        else:
            status = "down"

        return HealthStatus(status=status, layers=layers_status, latency_ms=latency_ms)


    def get_metrics(self) -> Metrics:
        """Get performance metrics."""
        return self._metrics.get_metrics()

    def get_cost_summary(self) -> CostSummary:
        """Get API cost summary."""
        return self._cost_tracker.get_cost_summary()

    async def close(self) -> None:
        """Close HTTP client and cleanup resources."""
        await self._http_client.aclose()
        logger.info("PolariClient closed")

    async def __aenter__(self) -> "PolariClient":
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()

    @classmethod
    def from_env(cls, **overrides) -> "PolariClient":
        """Create client from environment variables (POLARI_API_KEY).

        Any other keyword (for example corpus_url or layer1_url) is passed
        through to the client; none are dropped.
        """
        config = PolariConfig.from_env(**overrides)
        handled = (
            "api_key",
            "base_url",
            "timeout",
            "max_retries",
            "enable_metrics",
            "enable_cost_tracking",
            "log_level",
        )
        extra = {k: v for k, v in overrides.items() if k not in handled}
        return cls(
            api_key=config.api_key,
            base_url=config.base_url,
            timeout=config.timeout,
            max_retries=config.max_retries,
            enable_metrics=config.enable_metrics,
            enable_cost_tracking=config.enable_cost_tracking,
            log_level=config.log_level,
            **extra,
        )
