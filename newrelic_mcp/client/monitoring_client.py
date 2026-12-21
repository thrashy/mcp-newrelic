"""
New Relic Monitoring API client.

Handles applications, performance metrics, error tracking, and infrastructure monitoring.
"""

import logging
from typing import Any

from ..types import ApiError, PaginatedResult
from ..utils.error_handling import API_ERRORS, handle_api_error
from ..utils.graphql_helpers import escape_nrql_string, extract_nrql_results
from .base_client import BaseNewRelicClient

logger = logging.getLogger(__name__)

OTEL_HTTP_DURATION = "http.server.request.duration"
OTEL_HTTP_ERROR = "http.response.status_code >= 500 OR error.type IS NOT NULL"

INCIDENT_LIMIT = 50
HOST_LIMIT = 50
DEPLOYMENT_LIMIT = 50
NOTIFICATION_LIMIT = 100
# max(timestamp) comes first because NRQL orders facets by the first aggregate.
_INCIDENT_SELECT = ", ".join(
    [
        "max(timestamp) AS 'lastSeen'",
        "min(openTime) AS 'openTime'",
        "latest(event) AS 'state'",
        *(
            f"latest({attribute}) AS '{alias}'"
            for attribute, alias in [
                ("title", "title"),
                ("priority", "priority"),
                ("entity.name", "entityName"),
                ("targetName", "targetName"),
                ("conditionName", "conditionName"),
                ("conditionId", "conditionId"),
                ("policyName", "policyName"),
                ("muted", "muted"),
                ("closeCause", "closeCause"),
                ("durationSeconds", "durationSeconds"),
                ("incidentLink", "incidentLink"),
            ]
        ),
    ]
)


class MonitoringClient:
    """Client for New Relic monitoring APIs"""

    def __init__(self, base: BaseNewRelicClient):
        self._base = base

    async def _query_capped(self, account_id: str, query: str, cap: int, operation: str) -> PaginatedResult | ApiError:
        """Run a NRQL query for up to cap rows, flagging the result when more exist."""
        try:
            result = await self._base.query_nrql(account_id, f"{query} LIMIT {cap + 1}")
            return PaginatedResult.capped(extract_nrql_results(result), cap)
        except API_ERRORS as e:
            return handle_api_error(operation, e)

    async def _query_otel_http(
        self, account_id: str, service_name: str, hours: int, select: str
    ) -> dict[str, Any] | None:
        """Aggregate an OpenTelemetry service's HTTP server metric, or None if it reports none.

        Aggregates return one row even with no data, so request_count is what tells
        an OTel service apart from an APM app or a typo.
        """
        safe_name = escape_nrql_string(service_name)
        query = (
            f"SELECT {select}, count({OTEL_HTTP_DURATION}) as request_count FROM Metric "
            f"WHERE service.name = '{safe_name}' SINCE {hours} hours ago"
        )
        rows = extract_nrql_results(await self._base.query_nrql(account_id, query))
        if rows and rows[0].get("request_count"):
            return {**rows[0], "source": "opentelemetry"}
        return None

    async def get_applications(self, account_id: str) -> list[dict[str, Any]] | ApiError:
        """List APM applications and OpenTelemetry services"""
        queries = [
            "SELECT uniques(appName) as 'applications' FROM Transaction SINCE 1 day ago LIMIT 100",
            f"SELECT uniques(service.name, 1000) as 'applications' FROM Metric "
            f"WHERE metricName = '{OTEL_HTTP_DURATION}' SINCE 1 hour ago",
        ]
        try:
            names: dict[str, None] = {}
            for query in queries:
                for item in extract_nrql_results(await self._base.query_nrql(account_id, query)):
                    names.update(dict.fromkeys(item.get("applications") or []))
            if not names:
                logger.warning("No applications found in NRQL results")
            return [{"name": name, "appName": name} for name in names]
        except API_ERRORS as e:
            return handle_api_error("get applications", e)

    async def get_recent_incidents(
        self, account_id: str, hours: int = 24, app_name: str | None = None, *, open_only: bool = False
    ) -> PaginatedResult | ApiError:
        """One row per incident opened or closed in the window, most recent first.

        total_count counts the matching incidents (open ones only, with open_only) so callers can tell rows were cut.
        """
        where = "WHERE event IN ('open', 'close')"
        if app_name:
            safe_name = escape_nrql_string(app_name)
            where += f" AND (entity.name = '{safe_name}' OR targetName = '{safe_name}')"
        window = f"FROM NrAiIncident {where} SINCE {hours} hours ago"
        # ponytail: open_only filters the newest 5000 incidents client-side; NRQL has no HAVING on latest(event)
        limit = "MAX" if open_only else INCIDENT_LIMIT
        try:
            rows = extract_nrql_results(
                await self._base.query_nrql(
                    account_id, f"SELECT {_INCIDENT_SELECT} {window} FACET incidentId LIMIT {limit}"
                )
            )
            totals = (
                []
                if open_only
                else extract_nrql_results(
                    await self._base.query_nrql(account_id, f"SELECT uniqueCount(incidentId) AS 'total' {window}")
                )
            )
        except API_ERRORS as e:
            return handle_api_error("get incidents", e)
        if open_only:
            open_rows = [r for r in rows if r.get("state") == "open"]
            return PaginatedResult(items=open_rows[:INCIDENT_LIMIT], total_count=len(open_rows))
        return PaginatedResult(items=rows, total_count=totals[0].get("total") if totals else None)

    async def get_error_metrics(self, account_id: str, app_name: str, hours: int = 1) -> dict[str, Any] | ApiError:
        """Get error metrics for an OpenTelemetry service or APM application"""
        safe_name = escape_nrql_string(app_name)
        query = (
            f"SELECT count(*) as error_count, average(duration) as avg_duration "
            f"FROM TransactionError WHERE appName = '{safe_name}' SINCE {hours} hours ago"
        )
        try:
            otel = await self._query_otel_http(
                account_id,
                app_name,
                hours,
                f"filter(count({OTEL_HTTP_DURATION}), WHERE {OTEL_HTTP_ERROR}) as error_count, "
                f"filter(average({OTEL_HTTP_DURATION}), WHERE {OTEL_HTTP_ERROR}) as avg_duration",
            )
            if otel:
                return otel

            result = await self._base.query_nrql(account_id, query)
            nrql_results = extract_nrql_results(result)

            if nrql_results:
                return nrql_results[0]

            # Fallback query
            query = (
                f"SELECT count(*) as error_count FROM Transaction "
                f"WHERE appName = '{safe_name}' AND error IS TRUE SINCE {hours} hours ago"
            )
            result = await self._base.query_nrql(account_id, query)
            nrql_results = extract_nrql_results(result)
            return nrql_results[0] if nrql_results else {"error_count": 0, "avg_duration": None}

        except API_ERRORS as e:
            return handle_api_error("get error metrics", e)

    async def get_performance_metrics(
        self, account_id: str, app_name: str, hours: int = 1
    ) -> dict[str, Any] | ApiError:
        """Get performance metrics for an OpenTelemetry service or APM application"""
        safe_name = escape_nrql_string(app_name)
        query = (
            f"SELECT average(duration) as avg_duration, percentile(duration, 95) as p95_duration, "
            f"rate(count(*), 1 minute) as throughput FROM Transaction "
            f"WHERE appName = '{safe_name}' SINCE {hours} hours ago"
        )
        try:
            otel = await self._query_otel_http(
                account_id,
                app_name,
                hours,
                f"average({OTEL_HTTP_DURATION}) as avg_duration, "
                f"percentile({OTEL_HTTP_DURATION}, 95) as p95_duration, "
                f"rate(count({OTEL_HTTP_DURATION}), 1 minute) as throughput",
            )
            if otel:
                return otel

            result = await self._base.query_nrql(account_id, query)
            nrql_results = extract_nrql_results(result)

            if nrql_results:
                return nrql_results[0]

            logger.warning("No performance data found for app: %s", app_name)
            return {"avg_duration": "No data", "p95_duration": "No data", "throughput": "No data"}

        except API_ERRORS as e:
            return handle_api_error("get performance metrics", e)

    async def get_infrastructure_hosts(self, account_id: str, hours: int = 1) -> PaginatedResult | ApiError:
        """Get infrastructure hosts and their metrics"""
        query = (
            f"SELECT latest(cpuPercent) as cpu_percent, latest(memoryUsedPercent) as memory_percent, "
            f"latest(diskUsedPercent) as disk_percent FROM SystemSample FACET hostname SINCE {hours} hours ago"
        )
        return await self._query_capped(account_id, query, HOST_LIMIT, "get infrastructure hosts")

    async def get_alert_violations(self, account_id: str, hours: int = 24) -> PaginatedResult | ApiError:
        """Incidents in the window whose latest event is still 'open'"""
        return await self.get_recent_incidents(account_id, hours, open_only=True)

    async def get_notifications(
        self, account_id: str, hours: int = 24, workflow_name: str | None = None, failed_only: bool = False
    ) -> PaginatedResult | ApiError:
        """Workflow notification attempts (NrAiNotification), most recent first"""
        filters = []
        if workflow_name:
            filters.append(f"workflowName = '{escape_nrql_string(workflow_name)}'")
        if failed_only:
            filters.append("status != 'SUCCESS'")
        where = f"WHERE {' AND '.join(filters)} " if filters else ""
        query = (
            "SELECT timestamp, issueName, workflowName, destinationType, destinationName, status, "
            f"notificationResult, trigger, issueLink FROM NrAiNotification {where}SINCE {hours} hours ago"
        )
        return await self._query_capped(account_id, query, NOTIFICATION_LIMIT, "get notifications")

    async def get_deployments(
        self, account_id: str, app_name: str | None = None, hours: int = 168
    ) -> PaginatedResult | ApiError:
        """Get deployment markers and change tracking events"""
        where = ""
        if app_name:
            safe_name = escape_nrql_string(app_name)
            where = f"WHERE entity.name = '{safe_name}' OR appName = '{safe_name}' "
        query = (
            "SELECT eventType(), entity.name, appName, version, revision, commit, user, description, "
            f"category, type, timestamp FROM Deployment, ChangeTrackingEvent {where}SINCE {hours} hours ago"
        )
        return await self._query_capped(account_id, query, DEPLOYMENT_LIMIT, "get deployments")

    async def create_deployment(
        self,
        entity_guid: str,
        version: str,
        *,
        deployment_type: str = "BASIC",
        commit: str | None = None,
        changelog: str | None = None,
        deep_link: str | None = None,
        description: str | None = None,
        user: str | None = None,
        group_id: str | None = None,
    ) -> dict[str, Any] | ApiError:
        """Record a deployment of an entity as a change tracking event"""
        mutation = """
        mutation($event: ChangeTrackingCreateEventInput!) {
          changeTrackingCreateEvent(changeTrackingEvent: $event) {
            changeTrackingEvent { changeTrackingId timestamp entity { guid name } }
            messages
          }
        }
        """
        deployment = {"version": version, "commit": commit, "changelog": changelog, "deepLink": deep_link}
        details = {"description": description, "user": user, "groupId": group_id}
        event = {
            "entitySearch": {"query": f"id = '{escape_nrql_string(entity_guid)}'"},
            "categoryAndTypeData": {
                "kind": {"category": "DEPLOYMENT", "type": deployment_type},
                "categoryFields": {"deployment": {k: v for k, v in deployment.items() if v is not None}},
            },
            **{k: v for k, v in details.items() if v is not None},
        }
        return await self._base.execute_mutation(
            mutation, {"event": event}, "changeTrackingCreateEvent", "create deployment"
        )
