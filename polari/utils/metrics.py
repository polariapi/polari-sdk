"""Performance metrics collection."""

import logging
from datetime import datetime
from typing import Dict

from ..types import Metrics

logger = logging.getLogger(__name__)


class MetricsCollector:
    """Collects and tracks SDK performance metrics."""

    def __init__(self, enabled: bool = True):
        """Initialize metrics collector.

        Args:
            enabled: Whether to collect metrics
        """
        self.enabled = enabled
        self._total_requests = 0
        self._successful_requests = 0
        self._failed_requests = 0
        self._total_retries = 0
        self._total_latency = 0.0
        self._requests_by_layer: Dict[str, int] = {}

    def record_request(
        self, layer: str, success: bool, latency: float, retries: int = 0
    ) -> None:
        """Record a request.

        Args:
            layer: Layer identifier (layer0, layer1, etc.)
            success: Whether request succeeded
            latency: Request latency in seconds
            retries: Number of retry attempts
        """
        if not self.enabled:
            return

        self._total_requests += 1

        if success:
            self._successful_requests += 1
        else:
            self._failed_requests += 1

        self._total_retries += retries
        self._total_latency += latency

        if layer not in self._requests_by_layer:
            self._requests_by_layer[layer] = 0
        self._requests_by_layer[layer] += 1

    def get_metrics(self) -> Metrics:
        """Get current metrics snapshot.

        Returns:
            Metrics object
        """
        return Metrics(
            total_requests=self._total_requests,
            successful_requests=self._successful_requests,
            failed_requests=self._failed_requests,
            total_retries=self._total_retries,
            average_latency=(
                self._total_latency / self._total_requests if self._total_requests > 0 else 0.0
            ),
            requests_by_layer=self._requests_by_layer.copy(),
        )

    def reset(self) -> None:
        """Reset all metrics."""
        self._total_requests = 0
        self._successful_requests = 0
        self._failed_requests = 0
        self._total_retries = 0
        self._total_latency = 0.0
        self._requests_by_layer.clear()

    def log_summary(self) -> None:
        """Log metrics summary."""
        if not self.enabled:
            return

        metrics = self.get_metrics()
        logger.info(
            f"Metrics Summary: {metrics.total_requests} requests, "
            f"{metrics.successful_requests} successful, "
            f"{metrics.failed_requests} failed, "
            f"{metrics.total_retries} retries, "
            f"avg latency: {metrics.average_latency:.3f}s"
        )