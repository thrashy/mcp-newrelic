"""Tests for AlertsClient."""

from unittest.mock import AsyncMock, MagicMock

from newrelic_mcp.client.alerts_client import AlertsClient
from newrelic_mcp.client.base_client import BaseNewRelicClient
from newrelic_mcp.types import ApiError, PaginatedResult


def _make_client() -> AlertsClient:
    base = MagicMock()
    base.execute_graphql = AsyncMock()
    base.paginate_graphql = AsyncMock()
    base.extract_mutation_result = BaseNewRelicClient.extract_mutation_result.__get__(base)
    base.execute_mutation = BaseNewRelicClient.execute_mutation.__get__(base)
    return AlertsClient(base)


class TestCreateAlertPolicy:
    async def test_success(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"alertsPolicyCreate": {"id": "p1", "name": "Test", "incidentPreference": "PER_POLICY"}}
        }
        result = await client.create_alert_policy("1234567", "Test")
        assert result["id"] == "p1"

    async def test_empty_response(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {"data": {"alertsPolicyCreate": {}}}
        result = await client.create_alert_policy("1234567", "Test")
        assert isinstance(result, ApiError)

    async def test_exception(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(side_effect=ValueError("fail"))
        result = await client.create_alert_policy("1234567", "Test")
        assert isinstance(result, ApiError)


class TestGetAlertPolicies:
    async def test_success(self):
        client = _make_client()
        client._base.paginate_graphql.return_value = PaginatedResult(
            items=[{"id": "p1", "name": "Prod"}], total_count=1
        )
        result = await client.get_alert_policies("1234567")
        assert isinstance(result, PaginatedResult)
        assert len(result.items) == 1
        assert result.items[0]["name"] == "Prod"

    async def test_exception(self):
        client = _make_client()
        client._base.paginate_graphql = AsyncMock(side_effect=ValueError("fail"))
        result = await client.get_alert_policies("1234567")
        assert isinstance(result, ApiError)


class TestGetAlertConditions:
    async def test_with_policy_filter(self):
        client = _make_client()
        client._base.paginate_graphql.return_value = PaginatedResult(
            items=[{"id": "c1", "name": "High CPU"}], total_count=1
        )
        result = await client.get_alert_conditions("1234567", policy_id="p1")
        assert isinstance(result, PaginatedResult)
        assert len(result.items) == 1

    async def test_exception(self):
        client = _make_client()
        client._base.paginate_graphql = AsyncMock(side_effect=ValueError("fail"))
        result = await client.get_alert_conditions("1234567")
        assert isinstance(result, ApiError)


class TestDeleteAlertPolicy:
    async def test_success(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {"data": {"alertsPolicyDelete": {"id": "p1", "name": "Test"}}}
        result = await client.delete_alert_policy("1234567", "p1")
        assert result["success"] is True

    async def test_empty_response(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {"data": {"alertsPolicyDelete": {}}}
        result = await client.delete_alert_policy("1234567", "p1")
        assert isinstance(result, ApiError)


class TestUpdateAlertPolicy:
    async def test_success(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"alertsPolicyUpdate": {"id": "p1", "name": "Updated", "incidentPreference": "PER_CONDITION"}}
        }
        result = await client.update_alert_policy("1234567", "p1", name="Updated")
        assert result["name"] == "Updated"

    async def test_exception(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(side_effect=ValueError("fail"))
        result = await client.update_alert_policy("1234567", "p1")
        assert isinstance(result, ApiError)


class TestCreateNRQLCondition:
    async def test_success(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {
                "alertsNrqlConditionStaticCreate": {
                    "id": "c1",
                    "name": "High Errors",
                    "enabled": True,
                    "nrql": {"query": "SELECT count(*) FROM TransactionError"},
                    "terms": [{"operator": "ABOVE", "threshold": 5}],
                }
            }
        }
        result = await client.create_nrql_condition(
            "1234567", "p1", "High Errors", "SELECT count(*) FROM TransactionError", 5.0
        )
        assert result["id"] == "c1"

    async def test_empty_response(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {"data": {"alertsNrqlConditionStaticCreate": {}}}
        result = await client.create_nrql_condition("1234567", "p1", "Test", "SELECT 1", 1.0)
        assert isinstance(result, ApiError)


class TestDeleteNRQLCondition:
    async def test_success(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {"data": {"alertsConditionDelete": {"id": "c1"}}}
        result = await client.delete_nrql_condition("1234567", "c1")
        assert result["success"] is True

    async def test_empty_response(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {"data": {"alertsConditionDelete": {}}}
        result = await client.delete_nrql_condition("1234567", "c1")
        assert isinstance(result, ApiError)


class TestGetDestinations:
    async def test_success(self):
        client = _make_client()
        client._base.paginate_graphql.return_value = PaginatedResult(
            items=[{"id": "d1", "name": "Slack", "type": "SLACK"}], total_count=1
        )
        result = await client.get_destinations("1234567")
        query, variables = client._base.paginate_graphql.call_args.args[:2]
        assert "$cursor: String" in query and "destinations(cursor: $cursor)" in query
        assert variables == {"accountId": 1234567}
        assert isinstance(result, PaginatedResult)
        assert len(result.items) == 1


class TestGetWorkflows:
    async def test_name_filter_is_sent_to_nerdgraph(self):
        client = _make_client()
        client._base.paginate_graphql.return_value = PaginatedResult(items=[])
        await client.get_workflows("1234567", name_like="checkout")
        assert client._base.paginate_graphql.call_args.args[1]["filters"] == {"nameLike": "checkout"}

    async def test_create_sends_muting_rules_handling(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {"data": {"aiWorkflowsCreateWorkflow": {"workflow": {"id": "w1"}}}}
        await client.create_workflow("1234567", "W", ["c1"], muting_rules_handling="DONT_NOTIFY_FULLY_MUTED_ISSUES")
        data = client._base.execute_graphql.call_args.args[1]["createWorkflowData"]
        assert data["mutingRulesHandling"] == "DONT_NOTIFY_FULLY_MUTED_ISSUES"

    async def test_success(self):
        client = _make_client()
        client._base.paginate_graphql.return_value = PaginatedResult(
            items=[{"id": "w1", "name": "Prod Workflow"}], total_count=1
        )
        result = await client.get_workflows("1234567")
        query, variables = client._base.paginate_graphql.call_args.args[:2]
        assert "workflows(cursor: $cursor, filters: $filters)" in query
        assert "mutingRulesHandling" in query
        assert "notificationTriggers" in query
        assert variables["filters"] is None
        assert isinstance(result, PaginatedResult)
        assert len(result.items) == 1
        assert result.items[0]["name"] == "Prod Workflow"


class TestUpdateMutingRule:
    async def test_success_sends_only_provided_fields(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"alertsMutingRuleUpdate": {"id": "mr1", "name": "Renamed", "enabled": False}}
        }
        result = await client.update_muting_rule("1234567", "mr1", name="Renamed", enabled=False)
        assert result["id"] == "mr1"
        assert result["name"] == "Renamed"
        variables = client._base.execute_graphql.call_args.args[1]
        assert variables["id"] == "mr1"
        assert variables["rule"] == {"name": "Renamed", "enabled": False}

    async def test_conditions_included_when_provided(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {"data": {"alertsMutingRuleUpdate": {"id": "mr1"}}}
        conditions = [{"attribute": "policyName", "operator": "EQUALS", "values": ["Prod"]}]
        await client.update_muting_rule("1234567", "mr1", condition_operator="OR", conditions=conditions)
        variables = client._base.execute_graphql.call_args.args[1]
        assert variables["rule"] == {"condition": {"operator": "OR", "conditions": conditions}}

    async def test_operator_alone_keeps_current_conditions(self):
        client = _make_client()
        conditions = [{"attribute": "policyName", "operator": "EQUALS", "values": ["Prod"]}]
        client._base.execute_graphql = AsyncMock(
            side_effect=[
                {
                    "data": {
                        "actor": {
                            "account": {
                                "alerts": {"mutingRule": {"condition": {"operator": "AND", "conditions": conditions}}}
                            }
                        }
                    }
                },
                {"data": {"alertsMutingRuleUpdate": {"id": "mr1"}}},
            ]
        )
        await client.update_muting_rule("1234567", "mr1", condition_operator="OR")
        assert client._base.execute_graphql.call_args.args[1]["rule"] == {
            "condition": {"operator": "OR", "conditions": conditions}
        }

    async def test_conditions_alone_keep_current_operator(self):
        client = _make_client()
        conditions = [{"attribute": "policyId", "operator": "EQUALS", "values": ["1"]}]
        client._base.execute_graphql = AsyncMock(
            side_effect=[
                {
                    "data": {
                        "actor": {
                            "account": {"alerts": {"mutingRule": {"condition": {"operator": "OR", "conditions": []}}}}
                        }
                    }
                },
                {"data": {"alertsMutingRuleUpdate": {"id": "mr1"}}},
            ]
        )
        await client.update_muting_rule("1234567", "mr1", conditions=conditions)
        assert client._base.execute_graphql.call_args.args[1]["rule"]["condition"]["operator"] == "OR"

    async def test_missing_rule_is_an_error_without_mutating(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(
            return_value={"data": {"actor": {"account": {"alerts": {"mutingRule": None}}}}}
        )
        result = await client.update_muting_rule("1234567", "mr1", condition_operator="OR")
        assert isinstance(result, ApiError)
        client._base.execute_graphql.assert_awaited_once()

    async def test_action_on_window_ended_sent(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {"data": {"alertsMutingRuleUpdate": {"id": "mr1"}}}
        await client.update_muting_rule("1234567", "mr1", action_on_window_ended="DO_NOTHING")
        assert client._base.execute_graphql.call_args.args[1]["rule"] == {"actionOnMutingRuleWindowEnded": "DO_NOTHING"}
        assert "actionOnMutingRuleWindowEnded" in client._base.execute_graphql.call_args.args[0]

    async def test_empty_response(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {"data": {"alertsMutingRuleUpdate": {}}}
        result = await client.update_muting_rule("1234567", "mr1", name="X")
        assert isinstance(result, ApiError)

    async def test_exception(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(side_effect=ValueError("fail"))
        result = await client.update_muting_rule("1234567", "mr1", name="X")
        assert isinstance(result, ApiError)


class TestUpdateWorkflow:
    async def test_success_sends_only_provided_fields(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"aiWorkflowsUpdateWorkflow": {"workflow": {"id": "wf1", "name": "Renamed"}, "errors": None}}
        }
        result = await client.update_workflow("1234567", "wf1", name="Renamed", enabled=True)
        assert result["id"] == "wf1"
        assert result["name"] == "Renamed"
        variables = client._base.execute_graphql.call_args.args[1]
        assert variables["updateWorkflowData"] == {"id": "wf1", "name": "Renamed", "workflowEnabled": True}

    async def test_destination_configurations_passed_through(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"aiWorkflowsUpdateWorkflow": {"workflow": {"id": "wf1"}, "errors": None}}
        }
        await client.update_workflow("1234567", "wf1", destination_configurations=[{"channelId": "ch9"}])
        variables = client._base.execute_graphql.call_args.args[1]
        assert variables["updateWorkflowData"]["destinationConfigurations"] == [{"channelId": "ch9"}]

    async def test_issues_filter_wrapped_in_filter_input(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"aiWorkflowsUpdateWorkflow": {"workflow": {"id": "wf1"}, "errors": None}}
        }
        issues_filter = {
            "name": "f",
            "type": "FILTER",
            "predicates": [{"attribute": "labels.policyIds", "operator": "EXACTLY_MATCHES", "values": ["1"]}],
        }
        await client.update_workflow("1234567", "wf1", issues_filter=issues_filter)
        variables = client._base.execute_graphql.call_args.args[1]
        assert variables["updateWorkflowData"]["issuesFilter"] == {"filterInput": issues_filter}

    async def test_with_errors(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"aiWorkflowsUpdateWorkflow": {"workflow": None, "errors": [{"description": "not found"}]}}
        }
        result = await client.update_workflow("1234567", "wf1", name="X")
        assert isinstance(result, ApiError)

    async def test_exception(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(side_effect=ValueError("fail"))
        result = await client.update_workflow("1234567", "wf1", name="X")
        assert isinstance(result, ApiError)


class TestDeleteNotificationChannel:
    async def test_success(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"aiNotificationsDeleteChannel": {"ids": ["ch1"], "error": None}}
        }
        result = await client.delete_notification_channel("1234567", "ch1")
        assert result["success"] is True
        assert result["id"] == "ch1"

    async def test_error_with_details(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"aiNotificationsDeleteChannel": {"ids": [], "error": {"details": "channel in use"}}}
        }
        result = await client.delete_notification_channel("1234567", "ch1")
        assert isinstance(result, ApiError)
        assert "channel in use" in result.message

    async def test_exception(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(side_effect=ValueError("fail"))
        result = await client.delete_notification_channel("1234567", "ch1")
        assert isinstance(result, ApiError)


def _condition_response(condition_type: str = "STATIC", terms: list | None = None) -> dict:
    condition = {"id": "c1", "type": condition_type, "terms": terms or []}
    return {"data": {"actor": {"account": {"alerts": {"nrqlCondition": condition}}}}}


def _update_response(mutation: str = "alertsNrqlConditionStaticUpdate") -> dict:
    return {"data": {mutation: {"id": "c1", "name": "Cond", "enabled": True}}}


class TestNRQLConditionReads:
    async def test_list_selects_full_configuration_and_name_like(self):
        client = _make_client()
        client._base.paginate_graphql.return_value = PaginatedResult(items=[])
        await client.get_alert_conditions("1234567", name_like="latency")
        query, variables = client._base.paginate_graphql.call_args.args[:2]
        assert variables["searchCriteria"] == {"nameLike": "latency"}
        for field in [
            "expiration {",
            "fillOption",
            "fillValue",
            "slideBy",
            "evaluationDelay",
            "violationTimeLimitSeconds",
            "runbookUrl",
            "titleTemplate",
            "... on AlertsNrqlBaselineCondition { baselineDirection signalSeasonality }",
        ]:
            assert field in query

    async def test_get_by_id_uses_the_same_fields(self):
        client = _make_client()
        client._base.execute_graphql.return_value = _condition_response("BASELINE")
        result = await client.get_nrql_condition("1234567", "c1")
        assert result["type"] == "BASELINE"
        assert "baselineDirection" in client._base.execute_graphql.call_args.args[0]


class TestUpdateNRQLConditionType:
    async def test_baseline_condition_uses_baseline_mutation(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(
            side_effect=[_condition_response("BASELINE"), _update_response("alertsNrqlConditionBaselineUpdate")]
        )
        result = await client.update_nrql_condition("1234567", "c1", nrql_query="SELECT 1")
        assert result["id"] == "c1"
        mutation = client._base.execute_graphql.call_args.args[0]
        assert "alertsNrqlConditionBaselineUpdate" in mutation
        assert "AlertsNrqlConditionUpdateBaselineInput!" in mutation

    async def test_static_condition_uses_static_mutation(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(side_effect=[_condition_response(), _update_response()])
        await client.update_nrql_condition("1234567", "c1", nrql_query="SELECT 1")
        mutation = client._base.execute_graphql.call_args.args[0]
        assert "alertsNrqlConditionStaticUpdate" in mutation
        assert "AlertsNrqlConditionUpdateStaticInput!" in mutation

    async def test_unsupported_type_is_rejected_without_mutating(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(side_effect=[_condition_response("OUTLIER")])
        result = await client.update_nrql_condition("1234567", "c1", name="Cond")
        assert isinstance(result, ApiError)
        assert "OUTLIER" in result.message
        client._base.execute_graphql.assert_awaited_once()

    async def test_missing_condition_returns_error(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(
            side_effect=[{"data": {"actor": {"account": {"alerts": {"nrqlCondition": None}}}}}]
        )
        result = await client.update_nrql_condition("1234567", "c1", name="Cond")
        assert isinstance(result, ApiError)


class TestUpdateNRQLConditionAggregationWindow:
    async def test_aggregation_window_sets_signal(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(side_effect=[_condition_response(), _update_response()])
        result = await client.update_nrql_condition("1234567", "c1", aggregation_window=120)
        assert result["id"] == "c1"
        variables = client._base.execute_graphql.call_args.args[1]
        assert variables["condition"]["signal"] == {"aggregationWindow": 120}

    async def test_omitted_when_not_provided(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(side_effect=[_condition_response(), _update_response()])
        await client.update_nrql_condition("1234567", "c1", name="Cond")
        variables = client._base.execute_graphql.call_args.args[1]
        assert "signal" not in variables["condition"]


class TestNRQLConditionAggregationMethod:
    async def _create_signal(self, **kwargs) -> dict:
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"alertsNrqlConditionStaticCreate": {"id": "c1", "name": "T", "enabled": True}}
        }
        await client.create_nrql_condition("1234567", "p1", "T", "SELECT 1", 1.0, **kwargs)
        return client._base.execute_graphql.call_args.args[1]["condition"]["signal"]

    async def _update_signal(self, **kwargs) -> dict:
        client = _make_client()
        client._base.execute_graphql = AsyncMock(side_effect=[_condition_response(), _update_response()])
        await client.update_nrql_condition("1234567", "c1", **kwargs)
        return client._base.execute_graphql.call_args.args[1]["condition"]["signal"]

    async def test_create_defaults_to_event_flow_not_cadence(self):
        signal = await self._create_signal()
        assert signal == {"aggregationWindow": 60, "aggregationMethod": "EVENT_FLOW", "aggregationDelay": 120}

    async def test_create_event_timer_sends_timer_only(self):
        signal = await self._create_signal(aggregation_method="EVENT_TIMER", aggregation_timer=30)
        assert signal == {"aggregationWindow": 60, "aggregationMethod": "EVENT_TIMER", "aggregationTimer": 30}

    async def test_update_to_event_flow_clears_offset_and_timer(self):
        signal = await self._update_signal(aggregation_method="EVENT_FLOW")
        assert signal == {
            "aggregationMethod": "EVENT_FLOW",
            "evaluationOffset": None,
            "aggregationDelay": 120,
            "aggregationTimer": None,
        }

    async def test_update_to_event_timer_clears_offset_and_delay(self):
        signal = await self._update_signal(aggregation_method="EVENT_TIMER", aggregation_timer=30)
        assert signal == {
            "aggregationMethod": "EVENT_TIMER",
            "evaluationOffset": None,
            "aggregationDelay": None,
            "aggregationTimer": 30,
        }

    async def test_update_delay_alone_keeps_method(self):
        signal = await self._update_signal(aggregation_delay=60)
        assert signal == {"aggregationDelay": 60}


class TestNRQLConditionThresholdOccurrences:
    async def test_create_defaults_to_at_least_once(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"alertsNrqlConditionStaticCreate": {"id": "c1", "name": "T", "enabled": True}}
        }
        await client.create_nrql_condition("1234567", "p1", "T", "SELECT 1", 1.0)
        term = client._base.execute_graphql.call_args.args[1]["condition"]["terms"][0]
        assert term["thresholdOccurrences"] == "AT_LEAST_ONCE"

    async def test_create_honors_override(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"alertsNrqlConditionStaticCreate": {"id": "c1", "name": "T", "enabled": True}}
        }
        await client.create_nrql_condition("1234567", "p1", "T", "SELECT 1", 1.0, threshold_occurrences="ALL")
        term = client._base.execute_graphql.call_args.args[1]["condition"]["terms"][0]
        assert term["thresholdOccurrences"] == "ALL"

    async def test_update_overrides_occurrences_and_preserves_existing_threshold(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(
            side_effect=[
                {
                    "data": {
                        "actor": {
                            "account": {
                                "alerts": {
                                    "nrqlCondition": {
                                        "id": "c1",
                                        "type": "STATIC",
                                        "terms": [
                                            {
                                                "operator": "ABOVE",
                                                "priority": "CRITICAL",
                                                "threshold": 0.2,
                                                "thresholdDuration": 60,
                                                "thresholdOccurrences": "AT_LEAST_ONCE",
                                            }
                                        ],
                                    }
                                }
                            }
                        }
                    }
                },
                {"data": {"alertsNrqlConditionStaticUpdate": {"id": "c1", "name": "Cond", "enabled": True}}},
            ]
        )
        result = await client.update_nrql_condition(
            "1234567", "c1", threshold_duration=300, threshold_occurrences="ALL"
        )
        assert result["id"] == "c1"
        term = client._base.execute_graphql.call_args.args[1]["condition"]["terms"][0]
        assert term["thresholdOccurrences"] == "ALL"
        assert term["thresholdDuration"] == 300
        assert term["threshold"] == 0.2


_CRITICAL = {
    "operator": "ABOVE",
    "priority": "CRITICAL",
    "threshold": 10.0,
    "thresholdDuration": 300,
    "thresholdOccurrences": "ALL",
    "prediction": None,
}
_WARNING = {**_CRITICAL, "priority": "WARNING", "threshold": 5.0}


class TestUpdateNRQLConditionTerms:
    async def _update_terms(self, terms: list, **kwargs) -> list | ApiError:
        client = _make_client()
        client._base.execute_graphql = AsyncMock(side_effect=[_condition_response(terms=terms), _update_response()])
        result = await client.update_nrql_condition("1234567", "c1", **kwargs)
        if isinstance(result, ApiError):
            return result
        return client._base.execute_graphql.call_args.args[1]["condition"]["terms"]

    async def test_warning_change_keeps_critical_term(self):
        terms = await self._update_terms([_CRITICAL, _WARNING], priority="WARNING", threshold=7.0)
        assert terms == [
            {k: v for k, v in _CRITICAL.items() if v is not None},
            {k: v for k, v in {**_WARNING, "threshold": 7.0}.items() if v is not None},
        ]

    async def test_default_targets_critical_and_keeps_warning(self):
        terms = await self._update_terms([_WARNING, _CRITICAL], threshold=20.0)
        assert [(t["priority"], t["threshold"]) for t in terms] == [("WARNING", 5.0), ("CRITICAL", 20.0)]

    async def test_default_targets_only_term_when_no_critical(self):
        terms = await self._update_terms([_WARNING], threshold=6.0)
        assert [(t["priority"], t["threshold"]) for t in terms] == [("WARNING", 6.0)]

    async def test_new_priority_adds_term_from_existing_shape(self):
        terms = await self._update_terms([_CRITICAL], priority="WARNING", threshold=5.0)
        assert terms[1] == {
            "operator": "ABOVE",
            "priority": "WARNING",
            "threshold": 5.0,
            "thresholdDuration": 300,
            "thresholdOccurrences": "ALL",
        }
        assert terms[0]["threshold"] == 10.0

    async def test_new_priority_without_threshold_is_rejected(self):
        result = await self._update_terms([_CRITICAL], priority="WARNING", threshold_duration=600)
        assert isinstance(result, ApiError)
        assert "WARNING" in result.message

    async def test_terms_omitted_without_threshold_fields(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(
            side_effect=[_condition_response(terms=[_CRITICAL]), _update_response()]
        )
        await client.update_nrql_condition("1234567", "c1", name="Cond")
        assert "terms" not in client._base.execute_graphql.call_args.args[1]["condition"]


class TestNRQLConditionSettings:
    async def test_create_sends_settings_and_warning_term(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {"data": {"alertsNrqlConditionStaticCreate": {"id": "c1"}}}
        await client.create_nrql_condition(
            "1234567",
            "p1",
            "T",
            "SELECT 1",
            10.0,
            warning_threshold=5.0,
            settings={
                "runbook_url": "https://rb",
                "title_template": "{{conditionName}}",
                "violation_time_limit_seconds": 86400,
                "fill_option": "STATIC",
                "fill_value": 0,
                "slide_by": 30,
                "evaluation_delay": 60,
                "expiration_duration": 600,
                "close_violations_on_expiration": True,
            },
        )
        condition = client._base.execute_graphql.call_args.args[1]["condition"]
        assert [(t["priority"], t["threshold"]) for t in condition["terms"]] == [("CRITICAL", 10.0), ("WARNING", 5.0)]
        assert condition["terms"][1]["thresholdDuration"] == condition["terms"][0]["thresholdDuration"]
        assert condition["runbookUrl"] == "https://rb"
        assert condition["titleTemplate"] == "{{conditionName}}"
        assert condition["violationTimeLimitSeconds"] == 86400
        assert condition["signal"]["fillOption"] == "STATIC"
        assert condition["signal"]["fillValue"] == 0
        assert condition["signal"]["slideBy"] == 30
        assert condition["signal"]["evaluationDelay"] == 60
        assert condition["signal"]["aggregationMethod"] == "EVENT_FLOW"
        assert condition["expiration"] == {"expirationDuration": 600, "closeViolationsOnExpiration": True}

    async def test_update_expiration_keeps_current_flags(self):
        client = _make_client()
        current = _condition_response()
        current["data"]["actor"]["account"]["alerts"]["nrqlCondition"]["expiration"] = {
            "expirationDuration": 600,
            "openViolationOnExpiration": True,
            "closeViolationsOnExpiration": False,
            "ignoreOnExpectedTermination": None,
        }
        client._base.execute_graphql = AsyncMock(side_effect=[current, _update_response()])
        await client.update_nrql_condition("1234567", "c1", settings={"expiration_duration": 1200})
        assert client._base.execute_graphql.call_args.args[1]["condition"] == {
            "expiration": {
                "expirationDuration": 1200,
                "openViolationOnExpiration": True,
                "closeViolationsOnExpiration": False,
            }
        }

    async def test_update_baseline_direction(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(
            side_effect=[_condition_response("BASELINE"), _update_response("alertsNrqlConditionBaselineUpdate")]
        )
        await client.update_nrql_condition("1234567", "c1", baseline_direction="UPPER_ONLY", signal_seasonality="DAILY")
        condition = client._base.execute_graphql.call_args.args[1]["condition"]
        assert condition == {"baselineDirection": "UPPER_ONLY", "signalSeasonality": "DAILY"}

    async def test_update_baseline_fields_rejected_on_static(self):
        client = _make_client()
        client._base.execute_graphql = AsyncMock(side_effect=[_condition_response()])
        result = await client.update_nrql_condition("1234567", "c1", baseline_direction="UPPER_ONLY")
        assert isinstance(result, ApiError)
        client._base.execute_graphql.assert_awaited_once()


class TestDeleteWorkflow:
    async def test_success(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"aiWorkflowsDeleteWorkflow": {"id": "wf1", "errors": None}}
        }
        result = await client.delete_workflow("1234567", "wf1")
        assert result["success"] is True

    async def test_with_errors(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"aiWorkflowsDeleteWorkflow": {"id": "wf1", "errors": [{"description": "not found"}]}}
        }
        result = await client.delete_workflow("1234567", "wf1")
        assert isinstance(result, ApiError)


class TestCreateBaselineNRQLCondition:
    async def test_baseline_uses_baseline_mutation_and_direction(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"alertsNrqlConditionBaselineCreate": {"id": "c9", "name": "T", "enabled": True}}
        }
        result = await client.create_nrql_condition(
            "1234567",
            "p1",
            "T",
            "SELECT 1",
            3.0,
            threshold_duration=600,
            condition_type="BASELINE",
            baseline_direction="LOWER_ONLY",
            signal_seasonality="WEEKLY",
        )
        assert result["id"] == "c9"
        query, variables = client._base.execute_graphql.call_args.args
        assert "alertsNrqlConditionBaselineCreate" in query
        assert "AlertsNrqlConditionBaselineInput!" in query
        assert variables["condition"]["baselineDirection"] == "LOWER_ONLY"
        assert variables["condition"]["signalSeasonality"] == "WEEKLY"

    async def test_static_sends_no_baseline_fields(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {"alertsNrqlConditionStaticCreate": {"id": "c1", "name": "T", "enabled": True}}
        }
        await client.create_nrql_condition("1234567", "p1", "T", "SELECT 1", 1.0)
        query, variables = client._base.execute_graphql.call_args.args
        assert "baselineDirection" not in query
        assert "baselineDirection" not in variables["condition"]

    async def test_baseline_without_direction_is_rejected_before_calling_api(self):
        client = _make_client()
        result = await client.create_nrql_condition("1234567", "p1", "T", "SELECT 1", 3.0, condition_type="BASELINE")
        assert isinstance(result, ApiError)
        client._base.execute_graphql.assert_not_called()

    async def test_baseline_below_operator_is_rejected(self):
        client = _make_client()
        result = await client.create_nrql_condition(
            "1234567",
            "p1",
            "T",
            "SELECT 1",
            3.0,
            threshold_operator="BELOW",
            condition_type="BASELINE",
            baseline_direction="LOWER_ONLY",
        )
        assert isinstance(result, ApiError)
        client._base.execute_graphql.assert_not_called()


class TestCreateNotificationErrors:
    async def test_destination_validation_error_is_returned(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {
                "aiNotificationsCreateDestination": {
                    "destination": None,
                    "error": {"details": "Invalid input", "fields": [{"field": "email", "message": "invalid"}]},
                }
            }
        }
        result = await client.create_notification_destination("1234567", "d", "EMAIL", {"email": "x"})
        assert isinstance(result, ApiError)
        assert "email: invalid" in result.message
        mutation = client._base.execute_graphql.call_args.args[0]
        assert "AiNotificationsDataValidationError" in mutation
        assert "errors {" not in mutation

    async def test_channel_response_error_is_returned(self):
        client = _make_client()
        client._base.execute_graphql.return_value = {
            "data": {
                "aiNotificationsCreateChannel": {
                    "channel": None,
                    "error": {"type": "INVALID_PARAMETER", "description": "bad destination", "details": ""},
                }
            }
        }
        result = await client.create_notification_channel("1234567", "c", "d1", "EMAIL")
        assert isinstance(result, ApiError)
        assert "INVALID_PARAMETER; bad destination" in result.message
