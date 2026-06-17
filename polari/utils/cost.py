"""API cost tracking."""

import logging
from datetime import datetime
from typing import Dict

from ..types import CostSummary

logger = logging.getLogger(__name__)

# Cost per API call by layer (in USD)
LAYER_COSTS = {
    "layer0": 0.001,  # $0.001 per article
    "layer1": 0.002,  # $0.002 per article
    "layer2": 0.001,  # $0.001 per clustering operation
    "layer3": 0.003,  # $0.003 per graph operation
}


class CostTracker:
    """Tracks API usage costs."""

    def __init__(self, enabled: bool = True):
        """Initialize cost tracker.

        Args:
            enabled: Whether to track costs
        """
        self.enabled = enabled
        self._total_calls = 0
        self._calls_by_layer: Dict[str, int] = {}
        self._period_start = datetime.utcnow()

    def record_call(self, layer: str, count: int = 1) -> None:
        """Record API call(s).

        Args:
            layer: Layer identifier (layer0, layer1, etc.)
            count: Number of calls/articles processed
        """
        if not self.enabled:
            return

        self._total_calls += count

        if layer not in self._calls_by_layer:
            self._calls_by_layer[layer] = 0
        self._calls_by_layer[layer] += count

    def get_cost_summary(self) -> CostSummary:
        """Get current cost summary.

        Returns:
            CostSummary object
        """
        cost_by_layer = {
            layer: count * LAYER_COSTS.get(layer, 0.0)
            for layer, count in self._calls_by_layer.items()
        }

        return CostSummary(
            total_calls=self._total_calls,
            total_cost=sum(cost_by_layer.values()),
            cost_by_layer=cost_by_layer,
            period_start=self._period_start,
            period_end=datetime.utcnow(),
        )

    def reset(self) -> None:
        """Reset cost tracking."""
        self._total_calls = 0
        self._calls_by_layer.clear()
        self._period_start = datetime.utcnow()

    def log_summary(self) -> None:
        """Log cost summary."""
        if not self.enabled:
            return

        summary = self.get_cost_summary()
        logger.info(
            f"Cost Summary: {summary.total_calls} calls, "
            f"${summary.total_cost:.4f} total cost"
        )
        for layer, cost in summary.cost_by_layer.items():
            logger.info(f"  {layer}: ${cost:.4f}")