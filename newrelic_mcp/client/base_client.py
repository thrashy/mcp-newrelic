"""
Base New Relic API client.

Provides common HTTP client functionality and NRQL query capabilities.
"""

import asyncio
import base64
import logging
from typing import Any

import httpx

from ..config import NewRelicConfig
from ..types import ApiError, DecodedEntityGuid, PaginatedResult
from ..utils.error_handling import API_ERRORS, handle_api_error
from ..utils.graphql_helpers import extract_nested_data, is_mutation
from ..utils.redaction import redact_secrets

logger = logging.getLogger(__name__)

_ERROR_CLASS_HINTS: dict[str, str] = {
    "TIMEOUT": (
        "Query timed out. Raise `timeout` (up to 120 s), or use a shorter time range "
        "(e.g. SINCE 1 hour ago), add LIMIT, or narrow with WHERE clauses."
    ),
    "SERVER_ERROR": (
        "NRDB failed to resolve the query; this happens on long windows over large event types. "
        "Retry, or use a shorter time range."
    ),
    "INVALID_INPUT": "Invalid NRQL. Check the syntax, function names and attribute names.",
}
_ERROR_MESSAGE_HINTS: dict[str, str] = {
    "NRQL Syntax Error": (
        "Invalid NRQL. Attribute names and aliases that contain an NRQL keyword need backticks, "
        "e.g. `url.full`, `jvm.memory.limit`, AS `limit`."
    ),
    "TIMESERIES supports a maximum": "Use a wider bucket, a shorter time range, or TIMESERIES MAX.",
}

NRQL_DEFAULT_TIMEOUT_SECONDS = 60
NRQL_MAX_TIMEOUT_SECONDS = 120
_HTTP_TIMEOUT_MARGIN_SECONDS = 10

_RETRYABLE_STATUS_CODES = frozenset({429, 502, 503, 504})
# A gateway error can arrive after the mutation was applied, so retrying it could create duplicates.
_MUTATION_RETRYABLE_STATUS_CODES = frozenset({429})
_MAX_ATTEMPTS = 3
_MAX_RETRY_WAIT_SECONDS = 10.0
_DEBUG_LOG_MAX_CHARS = 2000


def _error_hint(error: dict[str, Any]) -> str:
    message = str(error.get("message"))
    for prefix, hint in _ERROR_MESSAGE_HINTS.items():
        if message.startswith(prefix):
            return hint
    extensions = error.get("extensions") or {}
    if not str(extensions.get("errorCode")).startswith("NRDB:"):
        return ""
    return _ERROR_CLASS_HINTS.get(extensions.get("errorClass", ""), "")


def _format_graphql_error(error: dict[str, Any]) -> str:
    extensions = dict(error.get("extensions") or {})
    extensions.pop("errorClass", None)
    code = extensions.pop("errorCode", None)
    text = str(error.get("message"))
    if code:
        text += f" ({code})"
    if error.get("path"):
        text += f" at {'.'.join(str(part) for part in error['path'])}"
    if extensions:
        text += f" {extensions}"
    return text


def _retry_wait_seconds(retry_after: str | None, attempt: int) -> float:
    if retry_after:
        try:
            return min(max(float(retry_after), 0.0), _MAX_RETRY_WAIT_SECONDS)
        except ValueError:
            pass
    return min(0.5 * (2.0 ** (attempt - 1)), _MAX_RETRY_WAIT_SECONDS)


class BaseNewRelicClient:
    """Base client for interacting with New Relic APIs"""

    def __init__(self, config: NewRelicConfig):
        if not config.api_key:
            raise ValueError("New Relic API key is required to construct a client")
        self.config = config
        self.base_url = "https://api.newrelic.com" if config.effective_region == "US" else "https://api.eu.newrelic.com"
        self.headers: dict[str, str] = {"Api-Key": config.api_key, "Content-Type": "application/json"}
        self._http_client = httpx.AsyncClient(
            base_url=self.base_url,
            headers=self.headers,
            timeout=config.effective_timeout,
        )

    async def aclose(self) -> None:
        """Close the underlying HTTP client."""
        await self._http_client.aclose()

    async def _post_with_retry(self, payload: dict[str, Any], timeout: float | None = None) -> httpx.Response:
        """POST to /graphql, retrying rate-limit and transient gateway errors with backoff."""
        effective_timeout = timeout or self.config.effective_timeout
        retryable = _MUTATION_RETRYABLE_STATUS_CODES if is_mutation(payload["query"]) else _RETRYABLE_STATUS_CODES
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            try:
                response = await self._http_client.post("/graphql", json=payload, timeout=effective_timeout)
            except httpx.TimeoutException as e:
                raise ValueError(
                    f"request timed out after {effective_timeout}s — increase NEW_RELIC_TIMEOUT or narrow the query"
                ) from e
            if response.status_code not in retryable or attempt == _MAX_ATTEMPTS:
                return response
            wait = _retry_wait_seconds(response.headers.get("Retry-After"), attempt)
            logger.warning(
                "HTTP %s from NerdGraph, retrying in %.1fs (attempt %d/%d)",
                response.status_code,
                wait,
                attempt,
                _MAX_ATTEMPTS,
            )
            await asyncio.sleep(wait)
        raise RuntimeError("unreachable")

    async def _execute_http_request(self, payload: dict[str, Any], timeout: float | None = None) -> dict[str, Any]:
        """Execute HTTP request with common error handling"""
        response = await self._post_with_retry(payload, timeout)
        response.raise_for_status()
        result: dict[str, Any] = response.json()

        if "errors" in result:
            errors = result["errors"] or []
            safe_errors = redact_secrets("; ".join(_format_graphql_error(e) for e in errors))
            logger.error("GraphQL errors: %s", safe_errors)
            hint = _error_hint(errors[0]) if errors else ""
            msg = f"GraphQL query failed: {safe_errors}"
            if hint:
                msg += f"\nHint: {hint}"
            raise ValueError(msg)

        return result

    def extract_mutation_result(
        self, result: dict[str, Any], mutation_key: str, *, error_message: str = "Mutation failed"
    ) -> dict[str, Any] | ApiError:
        """Extract mutation result, returning ApiError if empty or if errors are present."""
        mutation_result: dict[str, Any] = (result.get("data") or {}).get(mutation_key) or {}
        errors = mutation_result.get("errors")
        if errors:
            return ApiError(f"{error_message}: {errors}")
        if not mutation_result:
            return ApiError(error_message)
        return mutation_result

    async def execute_mutation(
        self, mutation: str, variables: dict[str, Any], mutation_key: str, operation: str
    ) -> dict[str, Any] | ApiError:
        """Execute a GraphQL mutation and extract its result, mapping failures to ApiError."""
        try:
            result = await self.execute_graphql(mutation, variables)
            return self.extract_mutation_result(result, mutation_key, error_message=f"Failed to {operation}")
        except API_ERRORS as e:
            return handle_api_error(operation, e)

    async def query_nrql(
        self, account_id: str, query: str, timeout: int = NRQL_DEFAULT_TIMEOUT_SECONDS
    ) -> dict[str, Any]:
        """Execute a NRQL query using GraphQL variables to prevent injection.

        timeout is NRDB's server-side limit in seconds (NerdGraph defaults to 5 when it is omitted).
        """
        graphql_query = {
            "query": """
            query($accountId: Int!, $nrqlQuery: Nrql!, $timeout: Seconds) {
                actor {
                    account(id: $accountId) {
                        nrql(query: $nrqlQuery, timeout: $timeout) {
                            results
                            metadata { messages }
                        }
                    }
                }
            }
            """,
            "variables": {
                "accountId": int(account_id),
                "nrqlQuery": query,
                "timeout": timeout,
            },
        }

        logger.debug("Executing NRQL query: %s", query)
        http_timeout = max(self.config.effective_timeout, timeout + _HTTP_TIMEOUT_MARGIN_SECONDS)
        result = await self._execute_http_request(graphql_query, http_timeout)
        logger.debug("Query result: %s", str(result)[:_DEBUG_LOG_MAX_CHARS])
        return result

    @staticmethod
    def decode_entity_guid(guid: str) -> DecodedEntityGuid:
        """Decode a NR entity GUID (base64) into its components.

        Follows the same format as the Go client (newrelic-client-go):
        base64(accountId|domain|entityType|domainId)
        Handles both padded and unpadded (RawStdEncoding) base64.
        """
        try:
            # Normalize padding — handles both padded and unpadded input
            padded = guid + "=" * (-len(guid) % 4)
            decoded = base64.b64decode(padded).decode("utf-8")
        except Exception as e:
            raise ValueError(f"Invalid entity GUID — not valid base64: {e}") from e

        parts = decoded.split("|")
        if len(parts) < 4:
            raise ValueError(
                f"Invalid entity GUID — expected at least 4 parts delimited by '|', got {len(parts)}: {decoded}"
            )

        try:
            account_id = int(parts[0])
        except ValueError as e:
            raise ValueError(f"Invalid account ID in entity GUID: {parts[0]}") from e

        return DecodedEntityGuid(
            account_id=account_id,
            domain=parts[1],
            entity_type=parts[2],
            domain_id=parts[3],
        )

    async def get_entity(self, guid: str) -> dict[str, Any] | ApiError:
        """Look up a single entity by GUID, returning key details."""
        query = """
        query($guid: EntityGuid!) {
          actor {
            entity(guid: $guid) {
              guid
              name
              entityType
              domain
              type
              alertSeverity
              reporting
              permalink
              account { id name }
              tags { key values }
              goldenMetrics { metrics { title query } }
              recentAlertViolations { label level alertSeverity openedAt closedAt violationUrl }
              relatedEntities {
                results {
                  type
                  source { entity { guid name entityType } }
                  target { entity { guid name entityType } }
                }
              }
              ... on ApmApplicationEntity {
                language
                applicationId
                runningAgentVersions { minVersion maxVersion }
              }
              ... on SyntheticMonitorEntity {
                monitorType
                monitorId
                period
              }
              ... on InfrastructureHostEntity {
                hostSummary { cpuUtilizationPercent memoryUsedPercent }
              }
            }
          }
        }
        """
        try:
            result = await self.execute_graphql(query, {"guid": guid})
            entity: dict[str, Any] | None = result.get("data", {}).get("actor", {}).get("entity")
            if not entity:
                return ApiError(f"Entity not found for GUID: {guid}")
            return entity
        except (httpx.HTTPError, ValueError) as e:
            return ApiError(f"Failed to get entity: {e}")

    async def execute_graphql(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        """Execute a GraphQL query with optional variables"""
        payload: dict[str, Any] = {"query": query}
        if variables:
            payload["variables"] = variables

        return await self._execute_http_request(payload)

    async def paginate_graphql(
        self,
        query: str,
        variables: dict[str, Any],
        data_path: list[str],
        items_key: str,
        *,
        max_pages: int = 10,
        limit: int | None = None,
    ) -> PaginatedResult:
        """Execute a paginated GraphQL query using cursor-based pagination.

        Follows nextCursor through up to max_pages pages, collecting items from
        the given data_path and items_key.
        """
        all_items: list[dict[str, Any]] = []
        cursor: str | None = None
        total_count: int | None = None

        for _ in range(max_pages):
            result = await self.execute_graphql(query, {**variables, "cursor": cursor})
            page_data = extract_nested_data(result, data_path)
            all_items.extend(page_data.get(items_key, []))
            total_count = page_data.get("totalCount", total_count)
            cursor = page_data.get("nextCursor")
            if not cursor or (limit is not None and len(all_items) >= limit):
                break

        truncated = bool(cursor) or (limit is not None and len(all_items) > limit)
        if limit is not None:
            all_items = all_items[:limit]

        return PaginatedResult(items=all_items, total_count=total_count, truncated=truncated)

    async def entity_search_paginated(
        self, search_query: str, entity_fragment: str, *, limit: int | None = None
    ) -> PaginatedResult:
        """Run a cursor-paginated entitySearch query with the given entity fields fragment."""
        query = f"""
        query($searchQuery: String!, $cursor: String) {{
          actor {{
            entitySearch(query: $searchQuery) {{
              results(cursor: $cursor) {{
                entities {{
                  {entity_fragment}
                }}
                nextCursor
              }}
              count
            }}
          }}
        }}
        """
        return await self.paginate_graphql(
            query,
            {"searchQuery": search_query},
            ["data", "actor", "entitySearch", "results"],
            "entities",
            limit=limit,
        )
