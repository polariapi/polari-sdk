"""Unit tests for Polari SDK core components."""

import pytest
from polari import (
    ArticleInput,
    ConfigurationError,
    PolariClient,
    PolariConfig,
)
from polari.utils import ExponentialBackoff, RetryContext


class TestPolariConfig:
    """Test configuration management."""

    def test_valid_config(self):
        """Test valid configuration."""
        config = PolariConfig(api_key="pk_test_123")
        assert config.api_key == "pk_test_123"
        assert config.timeout == 30
        assert config.max_retries == 3

    def test_missing_api_key(self):
        """Test that missing API key raises error."""
        with pytest.raises(ConfigurationError):
            PolariConfig(api_key="")

    def test_invalid_timeout(self):
        """Test that invalid timeout raises error."""
        with pytest.raises(ConfigurationError):
            PolariConfig(api_key="pk_test", timeout=-1)

    def test_invalid_quality_threshold(self):
        """Test that invalid quality threshold raises error."""
        with pytest.raises(ConfigurationError):
            PolariConfig(api_key="pk_test", layer0_quality_threshold=1.5)


class TestArticleInput:
    """Test article input validation."""

    def test_valid_article(self):
        """Test valid article creation."""
        article = ArticleInput(
            title="Test Article",
            content="x" * 100,  # Min 100 chars
            url="https://example.com/article",
        )
        assert article.title == "Test Article"
        assert len(article.content) == 100

    def test_short_content(self):
        """Test that short content raises validation error."""
        with pytest.raises(ValueError, match="at least 100 characters"):
            ArticleInput(
                title="Test",
                content="too short",
                url="https://example.com",
            )

    def test_url_is_optional_and_not_validated(self):
        """url is a dedup key, not a validated field: any string is kept."""
        art = ArticleInput(title="Test", content="x" * 100, url="not-a-url")
        assert art.url == "not-a-url"
        assert ArticleInput(title="Test", content="x" * 100).url is None


class TestExponentialBackoff:
    """Test retry logic."""

    def test_calculate_delay(self):
        """Test delay calculation."""
        strategy = ExponentialBackoff(max_retries=3, base_delay=1.0, jitter=False)
        context = RetryContext(attempt=0)

        delay = strategy.calculate_delay(context)
        assert delay == 1.0

        context.attempt = 1
        delay = strategy.calculate_delay(context)
        assert delay == 2.0

        context.attempt = 2
        delay = strategy.calculate_delay(context)
        assert delay == 4.0

    def test_max_delay(self):
        """Test max delay cap."""
        strategy = ExponentialBackoff(
            max_retries=5, base_delay=1.0, max_delay=5.0, jitter=False
        )
        context = RetryContext(attempt=10)

        delay = strategy.calculate_delay(context)
        assert delay <= 5.0


class TestPolariClient:
    """Test Polari client."""

    def test_client_initialization(self):
        """Test client can be initialized."""
        client = PolariClient(api_key="pk_test_123")
        assert client.config.api_key == "pk_test_123"
        assert client.layer0 is not None

    def test_client_from_env(self, monkeypatch):
        """Test client creation from environment."""
        monkeypatch.setenv("POLARI_API_KEY", "pk_env_test")
        client = PolariClient.from_env()
        assert client.config.api_key == "pk_env_test"

    def test_missing_env_api_key(self, monkeypatch):
        """Test that missing env API key raises error."""
        monkeypatch.delenv("POLARI_API_KEY", raising=False)
        with pytest.raises(ConfigurationError):
            PolariClient.from_env()