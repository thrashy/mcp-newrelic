"""Monitoring tool handlers using Strategy pattern"""

import json
from typing import Any

from mcp.types import TextContent

from ...client.base_client import NRQL_DEFAULT_TIMEOUT_SECONDS
from ...types import ApiError, PaginatedResult
from ...utils.alert_formatters import format_epoch_ms, format_number
from ...utils.graphql_helpers import extract_nested_data, extract_nrql_results
from ...validators import InputValidator
from .base import ToolHandlerStrategy


class QueryNRQLHandler(ToolHandlerStrategy):
    """Handler for NRQL query execution"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        query = InputValidator.validate_nrql_query(arguments["query"])
        timeout = InputValidator.validate_nrql_timeout(arguments.get("timeout", NRQL_DEFAULT_TIMEOUT_SECONDS))
        result = await self.client.query_nrql(account_id, query, timeout)
        rows = extract_nrql_results(result)
        if rows:
            text = f"NRQL Query Results ({len(rows)} rows, one JSON object per line):\n" + "\n".join(
                json.dumps(row, separators=(",", ":"), ensure_ascii=False) for row in rows
            )
        else:
            text = (
                "NRQL Query Results: 0 rows. If that is unexpected, check the attribute names with "
                "SELECT keyset() FROM <event type>, or widen the time range."
            )
        messages = extract_nested_data(result, ["data", "actor", "account", "nrql", "metadata", "messages"])
        if messages:
            text += "\nNRDB messages:\n" + "\n".join(f"- {m}" for m in messages)
        return [TextContent(type="text", text=text)]


def _format_source(metrics: dict[str, Any]) -> str:
    if metrics.get("source") == "opentelemetry":
        return f"\n- Source: OpenTelemetry HTTP server metrics ({metrics.get('request_count')} requests)"
    return ""


class AppPerformanceHandler(ToolHandlerStrategy):
    """Handler for application performance metrics"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        app_name = InputValidator.validate_app_name(arguments["app_name"])
        hours = InputValidator.validate_time_range(arguments.get("hours", 1))

        metrics = self._unwrap(
            await self.client.monitoring.get_performance_metrics(account_id, app_name, hours),
            f"getting performance metrics for {app_name}",
        )

        avg_duration = self._format_duration(metrics.get("avg_duration"))
        p95_duration = self._format_duration(metrics.get("p95_duration"))
        throughput = self._format_throughput(metrics.get("throughput"))

        return self._create_success_response(
            f"Performance metrics for '{app_name}' (last {hours}h):\n"
            f"- Average response time: {avg_duration}\n"
            f"- 95th percentile: {p95_duration}\n"
            f"- Throughput: {throughput}"
            f"{_format_source(metrics)}"
        )

    @staticmethod
    def _format_throughput(throughput: Any) -> str:
        """Format throughput with proper units"""
        return f"{throughput:.2f} req/min" if isinstance(throughput, int | float) else "N/A"


class AppErrorsHandler(ToolHandlerStrategy):
    """Handler for application error metrics"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        app_name = InputValidator.validate_app_name(arguments["app_name"])
        hours = InputValidator.validate_time_range(arguments.get("hours", 1))

        metrics = self._unwrap(
            await self.client.monitoring.get_error_metrics(account_id, app_name, hours),
            f"getting error metrics for {app_name}",
        )

        error_count = metrics.get("error_count", "N/A")
        avg_duration = self._format_duration(metrics.get("avg_duration"))

        return self._create_success_response(
            f"Error metrics for '{app_name}' (last {hours}h):\n"
            f"- Error count: {error_count}\n"
            f"- Average error duration: {avg_duration}"
            f"{_format_source(metrics)}"
        )


def _format_incident(incident: dict[str, Any]) -> str:
    lines = [
        f"- **{incident.get('title') or 'Unknown'}**",
        f"  Incident: {incident.get('incidentId') or incident.get('facet') or 'Unknown'}",
        f"  Entity: {incident.get('entityName') or incident.get('targetName') or 'Unknown'}",
        f"  State: {incident.get('state') or 'Unknown'}  Priority: {incident.get('priority') or 'Unknown'}"
        f"  Muted: {incident.get('muted')}",
        f"  Condition: {incident.get('conditionName') or 'Unknown'} ({format_number(incident.get('conditionId'))})"
        f"  Policy: {incident.get('policyName') or 'Unknown'}",
        f"  Opened: {format_epoch_ms(incident.get('openTime'))}  Last event: {format_epoch_ms(incident.get('lastSeen'))}",
    ]
    if incident.get("state") == "close":
        lines.append(
            f"  Closed by: {incident.get('closeCause') or 'Unknown'} after {format_number(incident.get('durationSeconds'))}s"
        )
    if incident.get("incidentLink"):
        lines.append(f"  Link: {incident['incidentLink']}")
    return "\n".join(lines) + "\n\n"


def _incident_response(
    handler: ToolHandlerStrategy, result: PaginatedResult | ApiError, *, error_context: str, noun: str, empty: str
) -> list[TextContent]:
    response = handler._handle_list_response(
        result, error_context=error_context, empty_message=empty, item_noun=noun, format_item=_format_incident
    )
    if isinstance(result, PaginatedResult) and result.total_count and result.total_count > len(result.items):
        found = f"Found {len(result.items)} {noun}:\n\n"
        response[0].text = (
            f"Showing the {len(result.items)} most recent of {result.total_count} {noun}; "
            "narrow with hours or app_name to see the rest.\n\n" + response[0].text.removeprefix(found)
        )
    return response


class IncidentsHandler(ToolHandlerStrategy):
    """Handler for incidents retrieval"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        hours = InputValidator.validate_time_range(arguments.get("hours", 24))
        app_name = arguments.get("app_name")
        if app_name:
            app_name = InputValidator.validate_app_name(app_name)

        scope = f" for {app_name}" if app_name else ""
        return _incident_response(
            self,
            await self.client.monitoring.get_recent_incidents(account_id, hours, app_name),
            error_context="getting incidents",
            noun=f"incidents{scope} in the last {hours} hours",
            empty=f"No incidents found{scope} in the last {hours} hours.",
        )


class InfrastructureHandler(ToolHandlerStrategy):
    """Handler for infrastructure hosts"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        hours = InputValidator.validate_time_range(arguments.get("hours", 1))
        result = await self.client.monitoring.get_infrastructure_hosts(account_id, hours)
        return self._handle_list_response(
            result,
            error_context="getting infrastructure hosts",
            empty_message=f"No infrastructure hosts found in the last {hours} hours.",
            item_noun=f"infrastructure hosts (last {hours}h)",
            format_item=self._format_host,
        )

    @staticmethod
    def _format_host(host: dict[str, Any]) -> str:
        text = f"- **{host.get('hostname', 'Unknown')}**\n"
        for label, key in [("CPU", "cpu_percent"), ("Memory", "memory_percent"), ("Disk", "disk_percent")]:
            value = host.get(key)
            if value is not None:
                text += f"  {label}: {value:.1f}%\n"
        return text + "\n"


class AlertViolationsHandler(ToolHandlerStrategy):
    """Handler for incidents that are still open"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        hours = InputValidator.validate_time_range(arguments.get("hours", 24))
        return _incident_response(
            self,
            await self.client.monitoring.get_alert_violations(account_id, hours),
            error_context="getting alert violations",
            noun=f"open incidents (opened or updated in the last {hours}h)",
            empty=f"No open incidents among those opened or updated in the last {hours} hours.",
        )


class NotificationsHandler(ToolHandlerStrategy):
    """Handler for workflow notification attempts"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        hours = InputValidator.validate_time_range(arguments.get("hours", 24))
        workflow_name = arguments.get("workflow_name")
        failed_only = bool(arguments.get("failed_only", False))
        result = await self.client.monitoring.get_notifications(account_id, hours, workflow_name, failed_only)
        kind = "failed notifications" if failed_only else "notifications"
        scope = f" from workflow '{workflow_name}'" if workflow_name else ""
        return self._handle_list_response(
            result,
            error_context="getting notifications",
            empty_message=f"No {kind}{scope} in the last {hours} hours.",
            item_noun=f"{kind}{scope} (last {hours}h, newest first)",
            format_item=self._format_notification,
        )

    @staticmethod
    def _format_notification(n: dict[str, Any]) -> str:
        text = (
            f"- **{n.get('issueName') or 'Unknown issue'}**\n"
            f"  {n.get('status')} via {n.get('destinationName')} ({n.get('destinationType')}), "
            f"workflow {n.get('workflowName')}, trigger {n.get('trigger')}\n"
            f"  Time: {format_epoch_ms(n.get('timestamp'))}\n"
        )
        if n.get("notificationResult"):
            text += f"  Result: {n['notificationResult']}\n"
        if n.get("issueLink"):
            text += f"  Issue: {n['issueLink']}\n"
        return text + "\n"


class DeploymentsHandler(ToolHandlerStrategy):
    """Handler for deployments"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        app_name = arguments.get("app_name")
        hours = InputValidator.validate_time_range(arguments.get("hours", 168))
        if app_name:
            app_name = InputValidator.validate_app_name(app_name)

        scope = f"for {app_name} " if app_name else ""
        result = await self.client.monitoring.get_deployments(account_id, app_name, hours)
        return self._handle_list_response(
            result,
            error_context="getting deployments",
            empty_message=f"No deployments found {scope}in the last {hours} hours.",
            item_noun=f"deployments {scope}(last {hours}h)",
            format_item=self._format_deployment,
        )

    @staticmethod
    def _format_deployment(deployment: dict[str, Any]) -> str:
        app = deployment.get("entity.name") or deployment.get("appName") or "Unknown App"
        timestamp = format_epoch_ms(deployment.get("timestamp", deployment.get("createdAt")))
        revision = deployment.get("revision") or deployment.get("version") or deployment.get("commit") or "Unknown"
        description = deployment.get("description", "")
        user = deployment.get("user", "")
        text = f"- **{app}**\n  Time: {timestamp}\n  Revision: {revision}\n"
        if deployment.get("eventType()") == "ChangeTrackingEvent":
            text += f"  Change: {deployment.get('category') or 'Unknown'} / {deployment.get('type') or 'Unknown'}\n"
        if user:
            text += f"  User: {user}\n"
        if description:
            text += f"  Description: {description}\n"
        return text + "\n"


class CreateDeploymentHandler(ToolHandlerStrategy):
    """Handler for recording a deployment"""

    async def handle(self, arguments: dict[str, Any], _account_id: str) -> list[TextContent]:
        guid = self._require_guid(arguments, "entity_guid")
        version = arguments["version"]
        details = {k: v for k, v in arguments.items() if k not in ("entity_guid", "version", "account_id")}
        result = self._unwrap(
            await self.client.monitoring.create_deployment(guid, version, **details), "creating deployment"
        )
        event = result.get("changeTrackingEvent") or {}
        entity = (event.get("entity") or {}).get("name") or guid
        text = f"Deployment of version '{version}' recorded on {entity}.\nChange ID: {event.get('changeTrackingId')}"
        for message in result.get("messages") or []:
            text += f"\nNote: {message}"
        return self._create_success_response(text)
