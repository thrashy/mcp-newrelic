"""Tests for MonitoringClient."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from newrelic_mcp.client.monitoring_client import MonitoringClient
from newrelic_mcp.types import ApiError, PaginatedResult


def _make_client() -> MonitoringClient:
    base = MagicMock()
    base.query_nrql = AsyncMock()
    return MonitoringClient(base)


def _nrql_response(results: list) -> dict:
    return {"data": {"actor": {"account": {"nrql": {"results": results}}}}}


class TestGetApplications:
    async def test_returns_app_list(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response([{"applications": ["App1", "App2"]}])
        apps = await client.get_applications("1234567")
        assert len(apps) == 2
        assert apps[0]["name"] == "App1"
        assert apps[1]["appName"] == "App2"

    async def test_empty_results(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response([])
        apps = await client.get_applications("1234567")
        assert apps == []

    async def test_merges_otel_services_without_duplicates(self):
        client = _make_client()
        client._base.query_nrql = AsyncMock(
            side_effect=[
                _nrql_response([{"applications": ["App1", "Both"]}]),
                _nrql_response([{"applications": ["Both", "otel-svc"]}]),
            ]
        )
        apps = await client.get_applications("1234567")
        assert [app["name"] for app in apps] == ["App1", "Both", "otel-svc"]
        assert "service.name" in client._base.query_nrql.await_args.args[1]


class TestGetRecentIncidents:
    async def test_one_row_per_incident_with_total(self):
        client = _make_client()
        client._base.query_nrql = AsyncMock(
            side_effect=[_nrql_response([{"incidentId": "a", "title": "Incident 1"}]), _nrql_response([{"total": 7}])]
        )
        result = await client.get_recent_incidents("1234567", 24)
        assert isinstance(result, PaginatedResult)
        assert result.items[0]["title"] == "Incident 1"
        assert result.total_count == 7
        nrql = client._base.query_nrql.await_args_list[0].args[1]
        assert nrql.startswith("SELECT max(timestamp) AS 'lastSeen'")
        assert "FACET incidentId LIMIT 50" in nrql
        for field in ["conditionId", "conditionName", "policyName", "muted", "closeCause", "durationSeconds"]:
            assert f"latest({field})" in nrql
        assert "uniqueCount(incidentId)" in client._base.query_nrql.await_args_list[1].args[1]

    async def test_scopes_to_entity_name(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response([])
        await client.get_recent_incidents("1234567", 24, "MyApp")
        nrql = client._base.query_nrql.await_args.args[1]
        assert "AND (entity.name = 'MyApp' OR targetName = 'MyApp')" in nrql

    async def test_query_failure_is_an_error_not_an_empty_list(self):
        client = _make_client()
        client._base.query_nrql = AsyncMock(side_effect=ValueError("NRDB timeout"))
        result = await client.get_recent_incidents("1234567", 24)
        assert isinstance(result, ApiError)
        assert "NRDB timeout" in result.message
        assert client._base.query_nrql.await_count == 1


class TestGetErrorMetrics:
    async def test_returns_metrics(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response([{"error_count": 5, "avg_duration": 0.3}])
        result = await client.get_error_metrics("1234567", "MyApp", 1)
        assert result["error_count"] == 5

    async def test_fallback_query(self):
        client = _make_client()
        client._base.query_nrql = AsyncMock(
            side_effect=[_nrql_response([]), _nrql_response([]), _nrql_response([{"error_count": 2}])]
        )
        result = await client.get_error_metrics("1234567", "MyApp", 1)
        assert result["error_count"] == 2

    async def test_otel_service_skips_apm(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response(
            [{"error_count": 34, "avg_duration": 0.003, "request_count": 17156}]
        )
        result = await client.get_error_metrics("1234567", "otel-svc", 1)
        assert result["error_count"] == 34
        assert result["source"] == "opentelemetry"
        client._base.query_nrql.assert_awaited_once()
        nrql = client._base.query_nrql.await_args.args[1]
        assert "service.name = 'otel-svc'" in nrql
        assert "http.response.status_code >= 500" in nrql

    async def test_otel_without_requests_falls_back_to_apm(self):
        client = _make_client()
        client._base.query_nrql = AsyncMock(
            side_effect=[
                _nrql_response([{"error_count": 0, "avg_duration": None, "request_count": 0}]),
                _nrql_response([{"error_count": 5, "avg_duration": 0.3}]),
            ]
        )
        result = await client.get_error_metrics("1234567", "MyApp", 1)
        assert result == {"error_count": 5, "avg_duration": 0.3}
        assert "FROM TransactionError" in client._base.query_nrql.await_args.args[1]

    async def test_exception_returns_error(self):
        client = _make_client()
        client._base.query_nrql = AsyncMock(side_effect=ValueError("boom"))
        result = await client.get_error_metrics("1234567", "MyApp", 1)
        assert isinstance(result, ApiError)


class TestGetPerformanceMetrics:
    async def test_returns_metrics(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response(
            [{"avg_duration": 0.5, "p95_duration": 1.2, "throughput": 100}]
        )
        result = await client.get_performance_metrics("1234567", "MyApp", 1)
        assert result["avg_duration"] == 0.5

    async def test_no_data(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response([])
        result = await client.get_performance_metrics("1234567", "MyApp", 1)
        assert result["avg_duration"] == "No data"

    async def test_otel_service_skips_apm(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response(
            [{"avg_duration": 0.01, "p95_duration": {"95": 0.024}, "throughput": 300000.0, "request_count": 9}]
        )
        result = await client.get_performance_metrics("1234567", "otel-svc", 1)
        assert result["source"] == "opentelemetry"
        client._base.query_nrql.assert_awaited_once()
        assert "FROM Metric WHERE service.name = 'otel-svc'" in client._base.query_nrql.await_args.args[1]

    async def test_otel_without_requests_falls_back_to_apm(self):
        client = _make_client()
        client._base.query_nrql = AsyncMock(
            side_effect=[
                _nrql_response([{"avg_duration": None, "p95_duration": {"95": 0.0}, "request_count": 0}]),
                _nrql_response([{"avg_duration": 0.5, "p95_duration": 1.2, "throughput": 100}]),
            ]
        )
        result = await client.get_performance_metrics("1234567", "MyApp", 1)
        assert result["avg_duration"] == 0.5
        assert "FROM Transaction" in client._base.query_nrql.await_args.args[1]

    async def test_exception_returns_error(self):
        client = _make_client()
        client._base.query_nrql = AsyncMock(side_effect=ValueError("timeout"))
        result = await client.get_performance_metrics("1234567", "MyApp", 1)
        assert isinstance(result, ApiError)


class TestGetInfrastructureHosts:
    async def test_returns_hosts(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response([{"hostname": "host1", "cpu_percent": 55.0}])
        hosts = await client.get_infrastructure_hosts("1234567", 1)
        assert hosts.items == [{"hostname": "host1", "cpu_percent": 55.0}]
        assert hosts.truncated is False

    async def test_failure_is_an_error(self):
        client = _make_client()
        client._base.query_nrql = AsyncMock(side_effect=ValueError("fail"))
        result = await client.get_infrastructure_hosts("1234567", 1)
        assert isinstance(result, ApiError)


class TestGetAlertViolations:
    async def test_keeps_only_open_incidents(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response(
            [{"incidentId": "a", "state": "open"}, {"incidentId": "b", "state": "close"}]
        )
        result = await client.get_alert_violations("1234567", 24)
        assert [r["incidentId"] for r in result.items] == ["a"]
        assert result.total_count == 1
        assert "LIMIT MAX" in client._base.query_nrql.await_args.args[1]

    async def test_query_failure_is_an_error(self):
        client = _make_client()
        client._base.query_nrql = AsyncMock(side_effect=ValueError("fail"))
        result = await client.get_alert_violations("1234567", 24)
        assert isinstance(result, ApiError)


class TestGetDeployments:
    async def test_returns_deployments(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response([{"appName": "MyApp", "revision": "abc123"}])
        deployments = await client.get_deployments("1234567", "MyApp", 168)
        assert len(deployments.items) == 1

    async def test_without_app_name(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response([])
        deployments = await client.get_deployments("1234567", None, 168)
        assert deployments.items == []

    async def test_matches_change_tracking_entity_name(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response([])
        await client.get_deployments("1234567", "MyApp", 168)
        nrql = client._base.query_nrql.await_args.args[1]
        assert "entity.name = 'MyApp'" in nrql
        assert "appName = 'MyApp'" in nrql

    async def test_reads_deployment_and_change_tracking_events(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response([])
        await client.get_deployments("1234567", None, 168)
        nrql = client._base.query_nrql.await_args.args[1]
        assert "FROM Deployment, ChangeTrackingEvent" in nrql
        assert "Transaction" not in nrql

    async def test_failure_does_not_fall_back_to_transactions(self):
        client = _make_client()
        client._base.query_nrql = AsyncMock(
            side_effect=[ValueError("fail"), _nrql_response([{"transaction_count": 1}])]
        )
        result = await client.get_deployments("1234567", "MyApp", 168)
        assert isinstance(result, ApiError)
        assert client._base.query_nrql.await_count == 1

    async def test_both_fail(self):
        client = _make_client()
        client._base.query_nrql = AsyncMock(side_effect=ValueError("fail"))
        result = await client.get_deployments("1234567", None, 168)
        assert isinstance(result, ApiError)


class TestGetNotifications:
    async def test_filters_by_workflow_and_failure(self):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response([{"status": "FAIL"}])
        rows = await client.get_notifications("1234567", 24, "P1 APM", failed_only=True)
        assert rows.items == [{"status": "FAIL"}]
        nrql = client._base.query_nrql.await_args.args[1]
        assert "FROM NrAiNotification WHERE workflowName = 'P1 APM' AND status != 'SUCCESS' SINCE 24 hours ago" in nrql

    async def test_error_is_returned(self):
        client = _make_client()
        client._base.query_nrql = AsyncMock(side_effect=ValueError("fail"))
        assert isinstance(await client.get_notifications("1234567"), ApiError)


class TestRowCaps:
    @pytest.mark.parametrize(
        "method,cap", [("get_deployments", 50), ("get_infrastructure_hosts", 50), ("get_notifications", 100)]
    )
    @pytest.mark.parametrize("extra", [0, 1])
    async def test_only_reports_cut_off_when_rows_were_dropped(self, method, cap, extra):
        client = _make_client()
        client._base.query_nrql.return_value = _nrql_response([{"n": i} for i in range(cap + extra)])
        result = await getattr(client, method)("1234567")
        assert len(result.items) == cap
        assert result.truncated is bool(extra)
        assert client._base.query_nrql.await_args.args[1].endswith(f"LIMIT {cap + 1}")


class TestCreateDeployment:
    async def test_sends_only_the_fields_that_were_set(self):
        client = _make_client()
        client._base.execute_mutation = AsyncMock(return_value={"changeTrackingEvent": {"changeTrackingId": "ct-1"}})
        await client.create_deployment("GUID1234567", "1.2.3", commit="abc", deployment_type="CANARY", user="ci")
        mutation, variables, key, _ = client._base.execute_mutation.await_args.args
        assert "changeTrackingCreateEvent" in mutation
        assert key == "changeTrackingCreateEvent"
        assert variables == {
            "event": {
                "entitySearch": {"query": "id = 'GUID1234567'"},
                "categoryAndTypeData": {
                    "kind": {"category": "DEPLOYMENT", "type": "CANARY"},
                    "categoryFields": {"deployment": {"version": "1.2.3", "commit": "abc"}},
                },
                "user": "ci",
            }
        }
