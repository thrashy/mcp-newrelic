"""Contract test: every advertised tool has a handler strategy and vice versa."""

from unittest.mock import MagicMock

from newrelic_mcp.config import NewRelicConfig
from newrelic_mcp.handlers.tool_definitions import get_all_tools
from newrelic_mcp.handlers.tool_handlers import ToolHandlers


def test_tool_definitions_match_handler_strategies():
    handlers = ToolHandlers(MagicMock(), NewRelicConfig())

    tool_names = {tool.name for tool in get_all_tools()}
    strategy_names = set(handlers._strategies)

    assert tool_names == strategy_names, (
        f"Tools without a strategy: {sorted(tool_names - strategy_names)}; "
        f"strategies without a tool definition: {sorted(strategy_names - tool_names)}"
    )


def test_workflow_predicate_operators_match_nerdgraph():
    tools = {tool.name: tool for tool in get_all_tools()}
    create_ops = tools["create_workflow"].input_schema["properties"]["filter_predicates"]["items"]["properties"]
    update_ops = tools["update_workflow"].input_schema["properties"]["issues_filter"]["properties"]["predicates"]
    for operator_schema in (create_ops["operator"], update_ops["items"]["properties"]["operator"]):
        assert "EXACTLY_MATCHES" in operator_schema["enum"]
        assert not {"NOT_EQUAL", "IN", "NOT_IN"} & set(operator_schema["enum"])


def _props(name: str) -> dict:
    return {tool.name: tool for tool in get_all_tools()}[name].input_schema["properties"]


def test_nrql_condition_operators_and_limits_match_nerdgraph():
    for name in ("create_nrql_condition", "update_nrql_condition"):
        props = _props(name)
        assert props["threshold_operator"]["enum"] == [
            "ABOVE",
            "ABOVE_OR_EQUALS",
            "BELOW",
            "BELOW_OR_EQUALS",
            "EQUALS",
            "NOT_EQUALS",
        ]
        assert props["threshold_duration"]["maximum"] == 86400
        assert props["aggregation_window"]["maximum"] == 21600


def test_muting_rule_operators_match_nerdgraph():
    for name in ("create_muting_rule", "update_muting_rule"):
        operators = _props(name)["conditions"]["items"]["properties"]["operator"]["enum"]
        assert "NOT_CONTAINS" in operators
        assert "DOES_NOT_CONTAIN" not in operators


def test_notification_types_are_nerdgraph_enum_values():
    assert "PAGERDUTY" not in _props("create_notification_destination")["type"]["enum"]
    assert "PAGERDUTY_SERVICE_INTEGRATION" in _props("create_notification_destination")["type"]["enum"]
    channel_types = _props("create_notification_channel")["type"]["enum"]
    assert not {"PAGERDUTY", "SERVICE_NOW"} & set(channel_types)
    assert "SERVICENOW_INCIDENTS" in channel_types
