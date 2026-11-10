"""Configuration management for Polari SDK."""

import os
from dataclasses import dataclass, field
from typing import Optional, Tuple

from .exceptions import ConfigurationError


@dataclass
class PolariConfig:
    """SDK Configuration."""

    # Authentication
    api_key: str
    base_url: str = "https://api.polariapi.com"
    layer0_url: str = "https://layer0.api.polariapi.com"
    layer1_url: str = "https://layer1.api.polariapi.com"
    layer2_url: str = "https://layer2.api.polariapi.com"
    layer3_url: str = "https://layer3.api.polariapi.com"
    echo_url: str = "https://echo.api.polariapi.com"
    # POLARI_SDK_040: document and sync-ingest routes
    corpus_url: str = "https://api.polariapi.com"
    pipeline_url: str = "https://api.polariapi.com"
    # Timeouts (seconds)
    timeout: int = 30
    connect_timeout: int = 10
    read_timeout: int = 30
    # Document and sync ingest can run long (nginx allows 120s)
    ingest_timeout: float = 130.0

    # Retry policy
    max_retries: int = 3
    retry_backoff_factor: float = 1.0
    retry_statuses: Tuple[int, ...] = (429, 500, 502, 503, 504)

    # Batch processing
    default_batch_size: int = 10
    max_batch_size: int = 50

    # Features
    enable_metrics: bool = True
    enable_cost_tracking: bool = True
    enable_caching: bool = False

    # Logging
    log_level: str = "INFO"
    log_requests: bool = False
    log_responses: bool = False

    # Layer-specific thresholds
    layer0_quality_threshold: float = 0.55
    layer2_similarity_threshold: float = 0.7
    layer2_min_cluster_size: int = 2

    # Internal
    _validated: bool = field(default=False, init=False, repr=False)

    def __post_init__(self) -> None:
        """Validate configuration after initialization."""
        if not self._validated:
            self._validate()
            self._validated = True

    def _validate(self) -> None:
        """Validate configuration values."""
        if not self.api_key:
            raise ConfigurationError("API key is required")

        if self.timeout <= 0:
            raise ConfigurationError("Timeout must be positive")

        if self.max_retries < 0:
            raise ConfigurationError("Max retries cannot be negative")

        if not 0.0 <= self.layer0_quality_threshold <= 1.0:
            raise ConfigurationError("Quality threshold must be between 0 and 1")

        if not 0.0 <= self.layer2_similarity_threshold <= 1.0:
            raise ConfigurationError("Similarity threshold must be between 0 and 1")

        if self.layer2_min_cluster_size < 2:
            raise ConfigurationError("Min cluster size must be at least 2")

        if self.default_batch_size > self.max_batch_size:
            raise ConfigurationError("Default batch size cannot exceed max batch size")

    @classmethod
    def from_env(cls, **overrides: any) -> "PolariConfig":
        """Load configuration from environment variables.

        Args:
            **overrides: Override specific config values

        Returns:
            PolariConfig instance

        Environment Variables:
            POLARI_API_KEY: API key (required)
            POLARI_BASE_URL: Base API URL
            POLARI_TIMEOUT: Request timeout in seconds
            POLARI_MAX_RETRIES: Maximum retry attempts
            POLARI_LOG_LEVEL: Logging level
        """
        api_key = os.getenv("POLARI_API_KEY")
        if not api_key and "api_key" not in overrides:
            raise ConfigurationError("POLARI_API_KEY environment variable not set")

        return cls(
            api_key=overrides.get("api_key", api_key or ""),
            base_url=overrides.get("base_url", os.getenv("POLARI_BASE_URL", cls.base_url)),
            timeout=int(overrides.get("timeout", os.getenv("POLARI_TIMEOUT", cls.timeout))),
            max_retries=int(
                overrides.get("max_retries", os.getenv("POLARI_MAX_RETRIES", cls.max_retries))
            ),
            log_level=overrides.get("log_level", os.getenv("POLARI_LOG_LEVEL", cls.log_level)),
            **{k: v for k, v in overrides.items() if k not in ["api_key", "base_url", "timeout", "max_retries", "log_level"]},
        )