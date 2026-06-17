"""Base layer interface for all Polari layers."""

import logging
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

import httpx

from ..config import PolariConfig
from ..exceptions import (
    AuthenticationError,
    NetworkError,
    PolariAPIError,
    RateLimitError,
    ServerError,
    TimeoutError,
    ValidationError,
)
from ..utils import CostTracker, MetricsCollector
from ..utils.retry import ExponentialBackoff

logger = logging.getLogger(__name__)


class BaseLayer(ABC):
    """Abstract base class for all layer implementations."""

    def __init__(
        self,
        http_client: httpx.AsyncClient,
        config: PolariConfig,
        metrics: MetricsCollector,
        cost_tracker: CostTracker,
    ):
        """Initialize base layer.

        Args:
            http_client: Shared HTTP client
            config: SDK configuration
            metrics: Metrics collector
            cost_tracker: Cost tracker
        """
        self.http_client = http_client
        self.config = config
        self.metrics = metrics
        self.cost_tracker = cost_tracker
        self.layer_name = self.__class__.__name__.lower()

    @abstractmethod
    def get_endpoint(self) -> str:
        """Get the API endpoint for this layer.

        Returns:
            Endpoint path (e.g., "/v1/layer0/process")
        """
        pass

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Make HTTP request with error handling and exponential backoff retry.

        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint path
            data: Request body data
            params: Query parameters

        Returns:
            Response JSON

        Raises:
            PolariAPIError: On API errors
            NetworkError: On network errors
            TimeoutError: On request timeout
        """
        url = f"{getattr(self, 'base_url', self.config.base_url)}{endpoint}"

        retry = ExponentialBackoff(
            max_retries=self.config.max_retries,
            base_delay=self.config.retry_backoff_factor,
        )

        async def _do_request():
            try:
                response = await self.http_client.request(
                    method=method,
                    url=url,
                    json=data,
                    params=params,
                    timeout=self.config.timeout,
                )

                if response.status_code >= 400:
                    # Only retry 429 (rate limit) and 5xx (server errors)
                    # Never retry 401/403/400/422 - these won't change on retry
                    if response.status_code in (401, 403, 400, 404, 422):

                        self._handle_error_response(response)  # Raises, NOT retried
                    else:
                        self._handle_error_response(response)  # 429/5xx - retried

                return response.json()

            except httpx.TimeoutException as e:
                logger.error(f"Request timeout: {e}")
                raise TimeoutError(f"Request timeout after {self.config.timeout}s") from e
            except httpx.NetworkError as e:
                logger.error(f"Network error: {e}")
                raise NetworkError(f"Network error: {e}") from e

        return await retry.execute(_do_request)

    def _handle_error_response(self, response: httpx.Response) -> None:
        """Handle error HTTP responses.

        Args:
            response: HTTP response object

        Raises:
            Appropriate PolariAPIError subclass
        """
        try:
            error_data = response.json()
            message = error_data.get("detail", error_data.get("message", "Unknown error"))
        except Exception:
            message = response.text or "Unknown error"

        status_code = response.status_code

        if status_code == 401:
            raise AuthenticationError(message, response=error_data if 'error_data' in locals() else None)
        elif status_code == 429:
            raise RateLimitError(message, response=error_data if 'error_data' in locals() else None)
        elif status_code in (400, 422):
            raise ValidationError(message, status_code, response=error_data if 'error_data' in locals() else None)
        elif status_code >= 500:
            raise ServerError(message, status_code, response=error_data if 'error_data' in locals() else None)
        else:
            raise PolariAPIError(status_code, message, response=error_data if 'error_data' in locals() else None)