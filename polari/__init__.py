"""Polari SDK - Official Python SDK for Polari API.

Example:
    >>> from polari import PolariClient, ArticleInput
    >>>
    >>> client = PolariClient(api_key="pk_...")
    >>> article = ArticleInput(
    ...     title="Breaking News",
    ...     content="Article content here...",
    ...     url="https://example.com/article"
    ... )
    >>> result = await client.layer0.analyze(article)
    >>> print(f"Quality: {result.quality_score}")
"""

from .client import PolariClient
from .config import PolariConfig
from .exceptions import (
    AuthenticationError,
    ConfigurationError,
    NetworkError,
    PolariAPIError,
    PolariError,
    ProcessingError,
    RateLimitError,
    RetryExhaustedError,
    ServerError,
    TimeoutError,
    ValidationError,
)
from .types import (
    # Input types
    ArticleInput,
    # Layer result types
    Layer0Result,
    Layer1Result,
    # Layer 2 result types
    ClusterResult,
    ClusterBatchResult,
    ClusterSummary,
    ClusterStats,
    ClusterMember,
    # Shared types
    HealthStatus,
    Metrics,
    CostSummary,
    # Deprecated — retained for import compatibility, will be removed in v1.0
    Layer2Result,
    Layer3Result,
    GraphNode,
    GraphEdge,
    Entity,
)

from ._version import __version__  # POLARI_SDK_040
from .exceptions import NotFoundError, PermissionDeniedError
from .corpus_types import (
    Document,
    DocumentInfo,
    DocumentIngestResult,
    DocumentOutcome,
    PipelineLayer0,
    PipelineLayer1,
    PipelineLayer2,
    PipelineLayer3,
    PipelineResult,
    SectionDetail,
    SectionHit,
    SectionInput,
    SectionLink,
    RemovedSection,
    SectionOutcome,
    SectionSearchResult,
    SectionSummary,
)

__all__ = [
    # Main client
    "PolariClient",
    "PolariConfig",
    # Input types
    "ArticleInput",
    # Layer 0 results
    "Layer0Result",
    # Layer 1 results
    "Layer1Result",
    # Layer 2 results
    "ClusterResult",
    "ClusterBatchResult",
    "ClusterSummary",
    "ClusterStats",
    "ClusterMember",
    # Shared types
    "HealthStatus",
    "Metrics",
    "CostSummary",
    # Exceptions
    "PolariError",
    "PolariAPIError",
    "AuthenticationError",
    "RateLimitError",
    "ValidationError",
    "ServerError",
    "NetworkError",
    "TimeoutError",
    "ConfigurationError",
    "ProcessingError",
    "RetryExhaustedError",
    # Deprecated — will be removed in v1.0
    "Layer2Result",
    "Layer3Result",
    "GraphNode",
    "GraphEdge",
    "Entity",
]

__all__ += [  # POLARI_SDK_040
    "NotFoundError",
    "PermissionDeniedError",
    "Document",
    "DocumentInfo",
    "DocumentIngestResult",
    "DocumentOutcome",
    "RemovedSection",
    "PipelineLayer0",
    "PipelineLayer1",
    "PipelineLayer2",
    "PipelineLayer3",
    "PipelineResult",
    "SectionDetail",
    "SectionHit",
    "SectionInput",
    "SectionLink",
    "SectionOutcome",
    "SectionSearchResult",
    "SectionSummary",
]
