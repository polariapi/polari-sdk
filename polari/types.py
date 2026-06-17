"""Core data models for Polari SDK."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


# ── Input Models ────────────────────────────────────────────────────────────

class ArticleInput(BaseModel):
    """Input model for article processing (Layer 0)."""
    title: str = Field(..., min_length=1, max_length=1000)
    content: str = Field(..., min_length=100)
    url: Optional[str] = None          # optional — used as deduplication key when present
    published_at: Optional[datetime] = None
    source: Optional[str] = Field(None, max_length=200)
    author: Optional[str] = Field(None, max_length=200)
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict)

    @field_validator("content")
    @classmethod
    def validate_content_length(cls, v: str) -> str:
        if len(v) < 100:
            raise ValueError("Content must be at least 100 characters")
        return v


# ── Layer 0 Models ──────────────────────────────────────────────────────────

class Layer0Result(BaseModel):
    """Result from Layer 0: Token Intelligence."""
    article_id: str
    quality_score: float = Field(..., ge=0.0, le=1.0)
    token_count: int = Field(..., ge=0)
    embedding: List[float] = Field(default_factory=lambda: [0.0] * 384)
    embedding_id: Optional[str] = None         # reference to stored 384-dim vector
    is_duplicate: bool = False
    semantic_hash: Optional[str] = None
    processing_time: float = Field(default=0.0, ge=0)  # not returned by API; reserved for future use


# ── Layer 1 Models ──────────────────────────────────────────────────────────

class EntityData(BaseModel):
    """Extracted entity information."""
    text: str
    label: str  # PERSON, ORG, GPE, LOC, EVENT
    start_char: int
    end_char: int


class SentenceData(BaseModel):
    """Processed sentence with embedding."""
    text: str
    index: int
    entities: List[EntityData] = Field(default_factory=list)
    embedding: Optional[List[float]] = None


class ProcessingStats(BaseModel):
    """Processing statistics."""
    sentence_count: int
    entity_count: int
    location_count: int
    embedding_dim: int
    processing_time_ms: float


class Layer1Input(BaseModel):
    """Input for Layer 1 processing."""
    article_id: str
    title: str = Field(..., max_length=500)
    content: str = Field(..., min_length=100)
    url: Optional[str] = None
    published_date: Optional[str] = None


class Layer1Result(BaseModel):
    """Result from Layer 1: Semantic Analysis."""
    success: bool
    article_id: str
    stats: ProcessingStats
    entities: Dict[str, List[str]]
    locations: List[str] = Field(default_factory=list)
    semantic_hash: str
    article_embedding: Optional[List[float]] = None
    sentences: List[SentenceData] = Field(default_factory=list)
    sentiment_score: Optional[float] = None    # -1.0 to +1.0
    sentiment_label: Optional[str] = None      # "positive" | "neutral" | "negative"
    processed_at: datetime


# ── Layer 2 Models ──────────────────────────────────────────────────────────

class Layer2Input(BaseModel):
    """Input for Layer 2 story clustering."""
    article_id: str
    title: str = Field(..., max_length=500)
    content: str = Field(..., min_length=100)
    url: Optional[str] = None
    published_date: Optional[str] = None


class ClusterMember(BaseModel):
    """An article's membership in a cluster."""
    article_id: str
    title: Optional[str] = None
    similarity_score: float = Field(..., ge=0.0, le=1.0)
    source: Optional[str] = None


# ── Deprecated types (retained to avoid breaking imports) ───────────────────
# Layer2Result, Layer3Result, GraphNode, GraphEdge, and Entity were stubs that
# never matched actual API response shapes. Layer 2 methods return ClusterResult
# or ClusterBatchResult; Layer 3 methods return plain dicts. These empty stubs
# are kept only so existing imports don't break. They will be removed in v1.0.

class Layer2Result(BaseModel):
    """Deprecated. Use ClusterResult or ClusterBatchResult instead."""
    pass


class GraphNode(BaseModel):
    """Deprecated. Layer 3 returns plain dicts."""
    pass


class GraphEdge(BaseModel):
    """Deprecated. Layer 3 returns plain dicts."""
    pass


class Layer3Result(BaseModel):
    """Deprecated. Layer 3 methods return plain dicts."""
    pass


class Entity(BaseModel):
    """Deprecated. Entity data is returned as Dict[str, List[str]] in Layer1Result."""
    pass



class HealthStatus(BaseModel):
    """API health status."""
    status: str
    layers: Dict[str, bool]
    latency_ms: float
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class Metrics(BaseModel):
    """Performance metrics."""
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    total_retries: int = 0
    average_latency: float = 0.0
    requests_by_layer: Dict[str, int] = Field(default_factory=dict)


class CostSummary(BaseModel):
    """API cost summary."""
    total_calls: int = 0
    total_cost: float = 0.0
    cost_by_layer: Dict[str, float] = Field(default_factory=dict)
    period_start: datetime = Field(default_factory=datetime.utcnow)
    period_end: datetime = Field(default_factory=datetime.utcnow)

# ── Layer 2 result types ──────────────────────────────────────────

class ClusterResult(BaseModel):
    cluster_id: str
    confidence: float
    is_new: bool
    already_clustered: bool

class ClusterSummary(BaseModel):
    cluster_id: str
    title: str
    article_ids: List[str]
    representative_id: Optional[str] = None
    article_count: int
    confidence: float
    is_new: bool
    source_count: int
    first_seen: datetime
    last_updated: datetime

class ClusterStats(BaseModel):
    total_articles: int
    clusters_formed: int
    articles_clustered: int
    singleton_articles: int
    already_clustered: int
    clustering_rate: float

class ClusterBatchResult(BaseModel):
    clusters: List[ClusterSummary]
    singleton_ids: List[str]
    stats: ClusterStats