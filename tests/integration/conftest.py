"""
Shared fixtures and helpers for Polari SDK integration tests.

Place this file at: tests/integration/conftest.py
"""

import os
import uuid


def fresh_url(base: str) -> str:
    """
    Return a URL that won't deduplicate against prior test runs.

    Layer 0 deduplicates on URL — reusing the same URL across test runs
    returns the same article_id from cache, which causes Layer 1 to return
    a cached result and Layer 2/3 to operate on stale data.

    Usage:
        url = fresh_url("https://example.com/my-test-article")
        # → "https://example.com/my-test-article-3f8a21bc"
    """
    return f"{base}-{uuid.uuid4().hex[:8]}"


def get_api_key() -> str:
    """
    Read the Polari API key from the environment.
    Raises clearly if not set — never falls back to a hardcoded key.
    """
    key = os.environ.get("POLARI_API_KEY")
    if not key:
        raise RuntimeError(
            "POLARI_API_KEY environment variable is not set.\n"
            "Export it before running integration tests:\n"
            "  export POLARI_API_KEY=pk_live_..."
        )
    return key

