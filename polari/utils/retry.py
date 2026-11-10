"""Retry logic with exponential backoff."""

import asyncio
import logging
from dataclasses import dataclass
from typing import Optional

from ..exceptions import PolariAPIError, RetryExhaustedError

logger = logging.getLogger(__name__)


@dataclass
class RetryContext:
    """Context for retry operations."""

    attempt: int = 0
    last_exception: Optional[Exception] = None


class ExponentialBackoff:
    """Exponential backoff retry strategy."""

    def __init__(
        self,
        max_retries: int = 3,
        base_delay: float = 1.0,
        max_delay: float = 60.0,
        exponential_base: float = 2.0,
        jitter: bool = True,
    ):
        """Initialize exponential backoff strategy.

        Args:
            max_retries: Maximum number of retry attempts
            base_delay: Initial delay in seconds
            max_delay: Maximum delay cap in seconds
            exponential_base: Base for exponential calculation
            jitter: Whether to add random jitter to delay
        """
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.exponential_base = exponential_base
        self.jitter = jitter

    @staticmethod
    def is_retryable(error: Exception) -> bool:  # POLARI_SDK_040
        """True for errors that can succeed on a second attempt.

        Rate limits (429), server errors (5xx), timeouts and network errors
        retry. Every other 4xx (400, 401, 403, 404, 422, ...) will not
        change on retry and is raised at once.
        """
        if isinstance(error, PolariAPIError):
            return error.status_code == 429 or error.status_code >= 500
        return True

    def calculate_delay(self, context: RetryContext) -> float:
        """Calculate delay for next retry.

        Args:
            context: Current retry context

        Returns:
            Delay in seconds
        """
        delay = min(
            self.base_delay * (self.exponential_base ** context.attempt), self.max_delay
        )

        if self.jitter:
            import random

            delay *= 0.5 + random.random()  # Add 0-50% jitter

        return delay

    async def execute(self, func, *args, **kwargs):
        """Execute function with retry logic.

        Args:
            func: Async function to execute
            *args: Positional arguments for func
            **kwargs: Keyword arguments for func

        Returns:
            Function result

        Raises:
            RetryExhaustedError: If max retries exceeded
        """
        context = RetryContext()

        for attempt in range(self.max_retries + 1):
            context.attempt = attempt

            try:
                return await func(*args, **kwargs)
            except Exception as e:
                if not self.is_retryable(e):  # POLARI_SDK_040
                    raise
                context.last_exception = e

                if attempt == self.max_retries:
                    logger.error(
                        f"Retry exhausted after {self.max_retries + 1} attempts: {e}"
                    )
                    raise RetryExhaustedError(
                        attempts=self.max_retries + 1, last_error=e
                    ) from e

                delay = self.calculate_delay(context)
                logger.warning(
                    f"Attempt {attempt + 1}/{self.max_retries + 1} failed: {e}. "
                    f"Retrying in {delay:.2f}s..."
                )
                await asyncio.sleep(delay)

        # Should never reach here
        raise RetryExhaustedError(attempts=self.max_retries + 1)