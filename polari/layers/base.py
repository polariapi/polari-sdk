"""Base layer interface for all Polari layers."""

import json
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
from ..exceptions import NotFoundError, PermissionDeniedError  # POLARI_SDK_040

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
        timeout: Optional[float] = None,
        max_retries: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Make HTTP request with error handling and backoff retry.

        Only rate limits (429), server errors (5xx), timeouts and network
        errors are retried. Every other 4xx will not change on retry and
        is raised at once.

        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint path
            data: Request body data
            params: Query parameters
            timeout: Seconds for this call (default: config.timeout)
            max_retries: Retries for this call (default: config.max_retries)

        Returns:
            Response JSON

        Raises:
            PolariAPIError: On API errors
            NetworkError: On network errors
            TimeoutError: On request timeout
        """
        # POLARI_SDK_040
        url = f"{getattr(self, 'base_url', self.config.base_url)}{endpoint}"
        effective_timeout = (
            timeout if timeout is not None else self.config.timeout
        )

        retry = ExponentialBackoff(
            max_retries=(
                self.config.max_retries if max_retries is None else max_retries
            ),
            base_delay=self.config.retry_backoff_factor,
        )

        async def _do_request():
            try:
                response = await self.http_client.request(
                    method=method,
                    url=url,
                    json=data,
                    params=params,
                    timeout=effective_timeout,
                )

                if response.status_code >= 400:
                    self._handle_error_response(response)

                return response.json()

            except httpx.TimeoutException as e:
                logger.error(f"Request timeout: {e}")
                raise TimeoutError(
                    f"Request timeout after {effective_timeout}s"
                ) from e
            except httpx.NetworkError as e:
                logger.error(f"Network error: {e}")
                raise NetworkError(f"Network error: {e}") from e

        return await retry.execute(_do_request)

    def _handle_error_response(self, response: httpx.Response) -> None:
        """Raise the SDK exception that matches an error response.

        Args:
            response: HTTP response object

        Raises:
            Appropriate PolariAPIError subclass
        """
        error_data: Optional[Dict[str, Any]] = None
        try:
            parsed = response.json()
            if isinstance(parsed, dict):
                error_data = parsed
        except Exception:
            pass

        if error_data is not None:
            detail = error_data.get(
                "detail", error_data.get("message", "Unknown error")
            )
        else:
            detail = response.text or "Unknown error"
        message, problems = _explain_detail(detail)

        status_code = response.status_code

        if status_code == 401:
            raise AuthenticationError(message, response=error_data)
        elif status_code == 403:
            raise PermissionDeniedError(message, response=error_data)
        elif status_code == 404:
            raise NotFoundError(message, response=error_data)
        elif status_code == 429:
            raise RateLimitError(message, response=error_data)
        elif status_code in (400, 422):
            raise ValidationError(
                message, status_code, response=error_data, problems=problems
            )
        elif status_code >= 500:
            raise ServerError(message, status_code, response=error_data)
        else:
            raise PolariAPIError(status_code, message, response=error_data)


def _problem_text(item: Any) -> str:
    """One readable line for an item of an error `detail`."""
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        section = item.get("section_id") or item.get("section")
        text = item.get("error") or item.get("message") or item.get("msg")
        loc = item.get("loc")
        if isinstance(loc, (list, tuple)) and text:
            return ".".join(str(p) for p in loc) + ": " + str(text)
        if section and text:
            return f"{section}: {text}"
        if text:
            return str(text)
    try:
        return json.dumps(item, default=str)[:300]
    except Exception:
        return str(item)[:300]


def _explain_detail(detail: Any):
    """Turn an API error `detail` into (message, problems).

    The API sends detail as a string, as {"message": ...} (optionally with
    a list of per-item errors), or as a list of validation errors.
    """
    if isinstance(detail, str):
        return detail, []
    if isinstance(detail, dict):
        problems: List[str] = []
        for key in ("errors", "problems", "sections", "details"):
            value = detail.get(key)
            if isinstance(value, list):
                problems.extend(_problem_text(p) for p in value)
            elif isinstance(value, dict):
                problems.extend(f"{k}: {v}" for k, v in value.items())
        message = detail.get("message") or detail.get("error")
        if not isinstance(message, str) or not message:
            message = json.dumps(detail, default=str)[:500]
        return message, problems
    if isinstance(detail, list):
        problems = [_problem_text(p) for p in detail]
        return ("; ".join(problems)[:500] or "Validation failed"), problems
    return str(detail), []
