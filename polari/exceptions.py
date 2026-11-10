"""Polari SDK exception hierarchy."""

from typing import Any, Dict, List, Optional


class PolariError(Exception):
    """Base exception for all Polari SDK errors."""

    pass


class PolariAPIError(PolariError):
    """API returned an error response."""

    def __init__(self, status_code: int, message: str, response: Optional[Dict[str, Any]] = None):
        self.status_code = status_code
        self.message = message
        self.response = response or {}
        super().__init__(f"API Error {status_code}: {message}")


class RateLimitError(PolariAPIError):
    """Rate limit exceeded (429)."""

    def __init__(self, message: str = "Rate limit exceeded", response: Optional[Dict[str, Any]] = None):
        super().__init__(429, message, response)


class AuthenticationError(PolariAPIError):
    """Authentication failed (401)."""

    def __init__(self, message: str = "Authentication failed", response: Optional[Dict[str, Any]] = None):
        super().__init__(401, message, response)


class ValidationError(PolariAPIError):
    """Request validation failed (400/422).

    `problems` lists one message per rejected item when the API gives them,
    for example one entry per rejected section of a document.
    """

    def __init__(
        self,
        message: str = "Validation failed",
        status_code: int = 400,
        response: Optional[Dict[str, Any]] = None,
        problems: Optional[List[str]] = None,
    ):
        super().__init__(status_code, message, response)
        self.problems = list(problems or [])  # POLARI_SDK_040


class PermissionDeniedError(PolariAPIError):
    """The key is valid but not allowed to do this (403)."""

    def __init__(
        self,
        message: str = "Permission denied",
        response: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(403, message, response)


class NotFoundError(PolariAPIError):
    """The thing asked for does not exist in your namespace (404)."""

    def __init__(
        self,
        message: str = "Not found",
        response: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(404, message, response)


class ServerError(PolariAPIError):
    """Server error (5xx)."""

    def __init__(
        self,
        message: str = "Server error",
        status_code: int = 500,
        response: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(status_code, message, response)


class NetworkError(PolariError):
    """Network connectivity issue."""

    pass


class TimeoutError(PolariError):
    """Request timeout."""

    pass


class ConfigurationError(PolariError):
    """Invalid configuration."""

    pass


class ProcessingError(PolariError):
    """Error during article processing."""

    pass


class RetryExhaustedError(PolariError):
    """Max retry attempts exhausted."""

    def __init__(self, attempts: int, last_error: Optional[Exception] = None):
        self.attempts = attempts
        self.last_error = last_error
        super().__init__(f"Retry exhausted after {attempts} attempts")