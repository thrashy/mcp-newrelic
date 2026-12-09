"""Common error handling utilities for New Relic MCP Server."""

import logging
from typing import Any

import httpx

from ..types import ApiError
from .redaction import redact_secrets

logger = logging.getLogger(__name__)

# Exception types that indicate API/network failures (not bugs in our code).
# GraphQL errors and JSON decode failures surface as ValueError from the base client;
# KeyError/TypeError are deliberately excluded so programming errors keep their traceback.
API_ERRORS = (httpx.HTTPError, ValueError)


def handle_api_error(operation_name: str, exception: Exception) -> ApiError:
    """Standardized error handling for API operations"""
    message = redact_secrets(str(exception))
    logger.error("%s failed: %s", operation_name, message)
    return ApiError(message)


def handle_graphql_notification_errors(create_result: dict[str, Any], operation_name: str) -> ApiError | None:
    """Turn an AiNotifications mutation's error (or deprecated errors list) into an ApiError"""
    error = create_result.get("error") or next(iter(create_result.get("errors") or []), None)
    if not error:
        return None
    parts = [str(error[key]) for key in ("type", "description", "details") if error.get(key)]
    parts += [f"{f.get('field')}: {f.get('message')}" for f in error.get("fields") or []]
    parts += [f"constraint {c.get('name')} needs {c.get('dependencies')}" for c in error.get("constraints") or []]
    return ApiError(f"{operation_name} failed: {redact_secrets('; '.join(parts) or str(error))}")


def format_resource_error(error: ApiError, section_title: str) -> str:
    """Format error response for resource handlers"""
    return f"# {section_title}\n\nError: {error.message}"
