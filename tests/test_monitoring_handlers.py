"""Tests for monitoring tool handler strategies."""

import pytest

from newrelic_mcp.handlers.strategies.monitoring import (
    AlertViolationsHandler,
    AppErrorsHandler,
    AppPerformanceHandler,
    CreateDeploymentHandler,
    DeploymentsHandler,
    IncidentsHandler,
    InfrastructureHandler,
    NotificationsHandler,
    QueryNRQLHandler,
)
from newrelic_mcp.types import ApiError, PaginatedResult, ToolError
from newrelic_mcp.validators import ValidationError


def _nrql_response(rows: list) -> dict:
    return {"data": {"actor": {"account": {"nrql": {"results": rows, "metadata": {"messages": None}}}}}}


class TestQueryNRQLHandler:
    async def test_valid_query_returns_result(self, mock_client, config):
        rows = [{"facet": ["é", "b"], "count": 2}, {"facet": ["c", None], "count": 1}]
        mock_client.query_nrql.return_value = _nrql_response(rows)
        handler = QueryNRQLHandler(mock_client, config)

        result = await handler.handle({"query": "SELECT count(*) FROM Transaction SINCE 1 hour ago"}, "1234567")

        header, *lines = result[0].text.splitlines()
        assert header == "NRQL Query Results (2 rows, one JSON object per line):"
        assert lines == ['{"facet":["é","b"],"count":2}', '{"facet":["c",null],"count":1}']
        mock_client.query_nrql.assert_called_once()

    async def test_no_rows_suggests_checking_attribute_names(self, mock_client, config):
        mock_client.query_nrql.return_value = _nrql_response([])
        result = await QueryNRQLHandler(mock_client, config).handle({"query": "SELECT x FROM Span"}, "1234567")
        assert "0 rows" in result[0].text
        assert "keyset()" in result[0].text

    async def test_passes_timeout_and_surfaces_nrdb_messages(self, mock_client, config):
        mock_client.query_nrql.return_value = {
            "data": {"actor": {"account": {"nrql": {"results": [], "metadata": {"messages": ["Results truncated"]}}}}}
        }
        handler = QueryNRQLHandler(mock_client, config)

        result = await handler.handle({"query": "SELECT count(*) FROM Transaction", "timeout": 90}, "1234567")

        assert mock_client.query_nrql.call_args.args == ("1234567", "SELECT count(*) FROM Transaction", 90)
        assert "NRDB messages:\n- Results truncated" in result[0].text

    @pytest.mark.parametrize("timeout", [4, 121, "60", True])
    async def test_out_of_range_timeout_rejected(self, mock_client, config, timeout):
        handler = QueryNRQLHandler(mock_client, config)
        with pytest.raises(ValidationError):
            await handler.handle({"query": "SELECT count(*) FROM Transaction", "timeout": timeout}, "1234567")
        mock_client.query_nrql.assert_not_called()

    async def test_empty_query_returns_error(self, mock_client, config):
        handler = QueryNRQLHandler(mock_client, config)
        with pytest.raises(ValidationError):
            await handler.handle({"query": ""}, "1234567")


class TestAppPerformanceHandler:
    async def test_success_formats_metrics(self, mock_client, config):
        mock_client.monitoring.get_performance_metrics.return_value = {
            "avg_duration": 0.1205,
            "p95_duration": {"95": 0.45},
            "throughput": 35.2,
        }
        handler = AppPerformanceHandler(mock_client, config)
        result = await handler.handle({"app_name": "MyApp", "hours": 1}, "1234567")

        text = result[0].text
        assert "MyApp" in text
        assert "120.50ms" in text
        assert "450.00ms" in text
        assert "35.20 req/min" in text

    async def test_otel_source_is_labelled(self, mock_client, config):
        mock_client.monitoring.get_performance_metrics.return_value = {
            "avg_duration": 0.01,
            "throughput": 1.0,
            "request_count": 60,
            "source": "opentelemetry",
        }
        handler = AppPerformanceHandler(mock_client, config)
        result = await handler.handle({"app_name": "otel-svc"}, "1234567")
        assert "Source: OpenTelemetry HTTP server metrics (60 requests)" in result[0].text

    async def test_apm_source_has_no_label(self, mock_client, config):
        mock_client.monitoring.get_performance_metrics.return_value = {"avg_duration": 0.01, "throughput": 1.0}
        handler = AppPerformanceHandler(mock_client, config)
        result = await handler.handle({"app_name": "MyApp"}, "1234567")
        assert "Source" not in result[0].text

    async def test_error_in_metrics_raises_tool_error(self, mock_client, config):
        mock_client.monitoring.get_performance_metrics.return_value = ApiError("query failed")
        handler = AppPerformanceHandler(mock_client, config)
        with pytest.raises(ToolError, match="query failed"):
            await handler.handle({"app_name": "MyApp"}, "1234567")

    async def test_missing_metric_values_show_na(self, mock_client, config):
        mock_client.monitoring.get_performance_metrics.return_value = {}
        handler = AppPerformanceHandler(mock_client, config)
        result = await handler.handle({"app_name": "MyApp"}, "1234567")
        assert "N/A" in result[0].text


class TestAppErrorsHandler:
    async def test_success_formats_error_count(self, mock_client, config):
        mock_client.monitoring.get_error_metrics.return_value = {"error_count": 42, "avg_duration": 0.2}
        handler = AppErrorsHandler(mock_client, config)
        result = await handler.handle({"app_name": "MyApp", "hours": 2}, "1234567")

        text = result[0].text
        assert "42" in text
        assert "200.00ms" in text

    async def test_error_response_raises_tool_error(self, mock_client, config):
        mock_client.monitoring.get_error_metrics.return_value = ApiError("timeout")
        handler = AppErrorsHandler(mock_client, config)
        with pytest.raises(ToolError, match="timeout"):
            await handler.handle({"app_name": "MyApp"}, "1234567")


class TestIncidentsHandler:
    async def test_no_incidents_returns_message(self, mock_client, config):
        mock_client.monitoring.get_recent_incidents.return_value = PaginatedResult(items=[], total_count=0)
        handler = IncidentsHandler(mock_client, config)
        result = await handler.handle({"hours": 24}, "1234567")
        assert "No incidents" in result[0].text

    async def test_error_is_raised_not_reported_as_empty(self, mock_client, config):
        mock_client.monitoring.get_recent_incidents.return_value = ApiError("NRDB timeout")
        handler = IncidentsHandler(mock_client, config)
        with pytest.raises(ToolError, match="NRDB timeout"):
            await handler.handle({"hours": 24}, "1234567")

    async def test_incident_fields_and_truncation_note(self, mock_client, config):
        mock_client.monitoring.get_recent_incidents.return_value = PaginatedResult(
            items=[
                {
                    "incidentId": "abc",
                    "title": "CPU spike",
                    "state": "close",
                    "priority": "critical",
                    "entityName": "web",
                    "conditionName": "High CPU",
                    "conditionId": 42,
                    "policyName": "Infra",
                    "muted": True,
                    "closeCause": "EVALUATOR",
                    "durationSeconds": 600,
                    "incidentLink": "https://example/incident/abc",
                }
            ],
            total_count=4621,
        )
        handler = IncidentsHandler(mock_client, config)
        text = (await handler.handle({"hours": 24}, "1234567"))[0].text
        assert text.startswith("Showing the 1 most recent of 4621 incidents")
        for expected in ["abc", "High CPU (42)", "Infra", "Muted: True", "EVALUATOR after 600s", "/incident/abc"]:
            assert expected in text


class TestInfrastructureHandler:
    async def test_no_hosts_returns_message(self, mock_client, config):
        mock_client.monitoring.get_infrastructure_hosts.return_value = []
        handler = InfrastructureHandler(mock_client, config)
        result = await handler.handle({}, "1234567")
        assert "No infrastructure" in result[0].text

    async def test_hosts_formatted(self, mock_client, config):
        mock_client.monitoring.get_infrastructure_hosts.return_value = [
            {"hostname": "web-01", "cpu_percent": 75.3, "memory_percent": 60.0, "disk_percent": 40.0}
        ]
        handler = InfrastructureHandler(mock_client, config)
        result = await handler.handle({"hours": 1}, "1234567")
        assert "web-01" in result[0].text
        assert "75.3%" in result[0].text


class TestAlertViolationsHandler:
    async def test_no_violations(self, mock_client, config):
        mock_client.monitoring.get_alert_violations.return_value = PaginatedResult(items=[], total_count=0)
        handler = AlertViolationsHandler(mock_client, config)
        result = await handler.handle({"hours": 24}, "1234567")
        assert "No open incidents" in result[0].text

    async def test_violations_listed(self, mock_client, config):
        mock_client.monitoring.get_alert_violations.return_value = PaginatedResult(
            items=[{"title": "High CPU", "state": "open", "priority": "critical"}], total_count=1
        )
        handler = AlertViolationsHandler(mock_client, config)
        result = await handler.handle({}, "1234567")
        assert "High CPU" in result[0].text
        assert "critical" in result[0].text
        assert "Showing" not in result[0].text


class TestDeploymentsHandler:
    async def test_no_deployments_with_app_name(self, mock_client, config):
        mock_client.monitoring.get_deployments.return_value = []
        handler = DeploymentsHandler(mock_client, config)
        result = await handler.handle({"app_name": "MyApp"}, "1234567")
        assert "No deployments" in result[0].text
        assert "MyApp" in result[0].text

    async def test_deployments_listed(self, mock_client, config):
        mock_client.monitoring.get_deployments.return_value = [
            {"appName": "MyApp", "timestamp": "2026-01-01", "revision": "abc123", "description": "v2 release"}
        ]
        handler = DeploymentsHandler(mock_client, config)
        result = await handler.handle({}, "1234567")
        assert "MyApp" in result[0].text
        assert "abc123" in result[0].text
        assert "v2 release" in result[0].text

    async def test_change_tracking_deployment_rendered(self, mock_client, config):
        mock_client.monitoring.get_deployments.return_value = [
            {
                "entity.name": "example-api_prod",
                "timestamp": 1700000000000,
                "version": "origin/prod-release",
                "user": "thrashy",
                "description": "prod release",
            }
        ]
        handler = DeploymentsHandler(mock_client, config)
        result = await handler.handle({}, "1234567")
        assert "example-api_prod" in result[0].text
        assert "origin/prod-release" in result[0].text
        assert "thrashy" in result[0].text
        assert "Unknown App" not in result[0].text

    async def test_change_tracking_event_shows_category(self, mock_client, config):
        mock_client.monitoring.get_deployments.return_value = [
            {"eventType()": "ChangeTrackingEvent", "entity.name": "api", "category": "Deployment", "type": "Basic"}
        ]
        handler = DeploymentsHandler(mock_client, config)
        result = await handler.handle({}, "1234567")
        assert "Change: Deployment / Basic" in result[0].text


class TestNotificationsHandler:
    async def test_failed_delivery_rendered(self, mock_client, config):
        mock_client.monitoring.get_notifications.return_value = [
            {
                "issueName": "P99 latency",
                "status": "FAIL",
                "destinationName": "Ops Webhook",
                "destinationType": "WEBHOOK",
                "workflowName": "P1 APM",
                "trigger": "INCIDENT_CLOSED",
            }
        ]
        text = (await NotificationsHandler(mock_client, config).handle({"failed_only": True}, "1"))[0].text
        mock_client.monitoring.get_notifications.assert_called_once_with("1", 24, None, True)
        assert "Found 1 failed notifications" in text
        assert "FAIL via Ops Webhook (WEBHOOK), workflow P1 APM, trigger INCIDENT_CLOSED" in text


class TestIncidentFormatting:
    async def test_float_ids_and_epoch_times_are_readable_with_one_header(self, mock_client, config):
        mock_client.monitoring.get_recent_incidents.return_value = PaginatedResult(
            items=[
                {
                    "incidentId": "abc",
                    "state": "close",
                    "conditionName": "Throughput Drop",
                    "conditionId": 7654321.0,
                    "durationSeconds": 60.0,
                    "openTime": 1796809740000.0,
                    "lastSeen": 1796810317962.0,
                }
            ],
            total_count=2,
        )
        text = (await IncidentsHandler(mock_client, config).handle({"hours": 24}, "1"))[0].text
        assert "Throughput Drop (7654321)" in text
        assert "after 60s" in text
        assert "Opened: 2026-12-09 09:49:00 UTC" in text
        assert "Found 1" not in text


class TestNotificationTime:
    async def test_timestamp_is_utc(self, mock_client, config):
        mock_client.monitoring.get_notifications.return_value = [
            {"issueName": "X", "status": "FAIL", "timestamp": 1796840931697}
        ]
        text = (await NotificationsHandler(mock_client, config).handle({}, "1"))[0].text
        assert "Time: 2026-12-09 18:28:51 UTC" in text


class TestCutOffLists:
    async def test_deployments_say_more_exist(self, mock_client, config):
        mock_client.monitoring.get_deployments.return_value = PaginatedResult(
            items=[{"entity.name": "api", "version": "1"}], truncated=True
        )
        result = await DeploymentsHandler(mock_client, config).handle({}, "1234567")
        assert "more exist" in result[0].text

    async def test_host_with_a_null_metric_is_listed(self, mock_client, config):
        mock_client.monitoring.get_infrastructure_hosts.return_value = PaginatedResult(
            items=[{"hostname": "h1", "cpu_percent": 12.34, "disk_percent": None}]
        )
        result = await InfrastructureHandler(mock_client, config).handle({}, "1234567")
        assert "CPU: 12.3%" in result[0].text
        assert "Disk" not in result[0].text


class TestCreateDeploymentHandler:
    GUID = "MTIzNDU2Nzg5MA=="

    async def test_reports_the_recorded_change(self, mock_client, config):
        mock_client.monitoring.create_deployment.return_value = {
            "changeTrackingEvent": {"changeTrackingId": "ct-1", "entity": {"name": "api"}},
            "messages": ["user was truncated"],
        }
        arguments = {"entity_guid": self.GUID, "version": "1.2.3", "commit": "abc"}
        result = await CreateDeploymentHandler(mock_client, config).handle(arguments, "1234567")
        mock_client.monitoring.create_deployment.assert_awaited_once_with(self.GUID, "1.2.3", commit="abc")
        for expected in ("1.2.3", "api", "ct-1", "user was truncated"):
            assert expected in result[0].text

    async def test_api_failure_is_an_error(self, mock_client, config):
        mock_client.monitoring.create_deployment.return_value = ApiError("matched no entity")
        with pytest.raises(ToolError, match="matched no entity"):
            await CreateDeploymentHandler(mock_client, config).handle(
                {"entity_guid": self.GUID, "version": "1"}, "1234567"
            )
