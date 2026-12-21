"""Tool handlers for New Relic MCP Server."""

import logging
from itertools import islice
from typing import Any

from jsonschema import Draft202012Validator
from mcp.types import CallToolResult, TextContent, Tool, ToolAnnotations

from ..client import NewRelicClient
from ..config import NewRelicConfig
from ..types import ToolError
from ..utils.redaction import redact_secrets
from ..validators import ValidationError
from .strategies.alerts import (
    CreateAlertPolicyHandler,
    CreateMutingRuleHandler,
    CreateNotificationChannelHandler,
    CreateNotificationDestinationHandler,
    CreateNRQLConditionHandler,
    CreateWorkflowHandler,
    DeleteAlertPolicyHandler,
    DeleteMutingRuleHandler,
    DeleteNotificationChannelHandler,
    DeleteNotificationDestinationHandler,
    DeleteNRQLConditionHandler,
    DeleteWorkflowHandler,
    GetAlertConditionHandler,
    ListAlertConditionsHandler,
    ListAlertPoliciesHandler,
    ListMutingRulesHandler,
    ListNotificationChannelsHandler,
    ListNotificationDestinationsHandler,
    ListWorkflowsHandler,
    UpdateAlertPolicyHandler,
    UpdateMutingRuleHandler,
    UpdateNRQLConditionHandler,
    UpdateWorkflowHandler,
)
from .strategies.dashboard import (
    AddDashboardPageHandler,
    AddWidgetHandler,
    CreateDashboardHandler,
    CreateDashboardSnapshotHandler,
    DeleteDashboardHandler,
    DeleteWidgetHandler,
    ExportDashboardHandler,
    GetDashboardsHandler,
    GetWidgetsHandler,
    ReplaceDashboardHandler,
    UndeleteDashboardHandler,
    UpdateDashboardHandler,
    UpdateWidgetHandler,
)
from .strategies.entities import (
    AddTagsHandler,
    CreateServiceLevelHandler,
    DecodeEntityGuidHandler,
    DeleteServiceLevelHandler,
    DeleteTagsHandler,
    DeleteTagValuesHandler,
    EntitySearchHandler,
    GetEntityHandler,
    GetEntityTagsHandler,
    GetServiceLevelHandler,
    GetSyntheticResultsHandler,
    ListServiceLevelsHandler,
    ListSyntheticMonitorsHandler,
    ReplaceTagsHandler,
    UpdateServiceLevelHandler,
)
from .strategies.monitoring import (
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
from .strategies.nerdgraph import NerdGraphQueryHandler
from .tool_definitions import get_all_tools

logger = logging.getLogger(__name__)

# Tools that mutate New Relic state. Gated behind writes_enabled (default off).
WRITE_TOOLS = frozenset(
    {
        "create_dashboard",
        "update_dashboard",
        "add_widget_to_dashboard",
        "update_widget",
        "delete_widget",
        "delete_dashboard",
        "undelete_dashboard",
        "add_dashboard_page",
        "replace_dashboard",
        "create_dashboard_snapshot_url",
        "create_alert_policy",
        "update_alert_policy",
        "delete_alert_policy",
        "create_nrql_condition",
        "update_nrql_condition",
        "delete_nrql_condition",
        "create_notification_destination",
        "delete_notification_destination",
        "create_notification_channel",
        "delete_notification_channel",
        "create_workflow",
        "update_workflow",
        "delete_workflow",
        "create_muting_rule",
        "update_muting_rule",
        "delete_muting_rule",
        "add_tags_to_entity",
        "replace_tags_on_entity",
        "delete_tags_from_entity",
        "delete_tag_values",
        "create_service_level",
        "update_service_level",
        "delete_service_level",
        "create_deployment",
    }
)

# Subset of WRITE_TOOLS that modify or remove existing state (vs. pure creates).
# Additionally gated behind destructive_enabled. create_muting_rule counts because it suppresses alerts.
DESTRUCTIVE_TOOLS = frozenset(
    {
        "update_dashboard",
        "update_widget",
        "delete_widget",
        "delete_dashboard",
        "replace_dashboard",
        "update_alert_policy",
        "delete_alert_policy",
        "update_nrql_condition",
        "delete_nrql_condition",
        "delete_notification_destination",
        "delete_notification_channel",
        "update_workflow",
        "delete_workflow",
        "create_muting_rule",
        "update_muting_rule",
        "delete_muting_rule",
        "replace_tags_on_entity",
        "delete_tags_from_entity",
        "delete_tag_values",
        "update_service_level",
        "delete_service_level",
    }
)


# account_id is accepted everywhere, including on tools that do not publish it.
_ARGUMENT_VALIDATORS = {
    tool.name: Draft202012Validator(
        {
            **tool.input_schema,
            "properties": {**tool.input_schema.get("properties", {}), "account_id": {"type": ["string", "integer"]}},
            "additionalProperties": False,
        }
    )
    for tool in get_all_tools()
}
_MAX_ARGUMENT_ERRORS = 5
_MAX_ARGUMENT_ERROR_CHARS = 300


def argument_error(name: str, arguments: dict[str, Any]) -> str | None:
    """Check arguments against the tool's input schema, which the low-level MCP server does not do itself."""
    lines = []
    for error in islice(_ARGUMENT_VALIDATORS[name].iter_errors(arguments), _MAX_ARGUMENT_ERRORS):
        message = redact_secrets(error.message)
        if len(message) > _MAX_ARGUMENT_ERROR_CHARS:
            half = _MAX_ARGUMENT_ERROR_CHARS // 2
            message = f"{message[:half]}...{message[-half:]}"
        location = error.json_path.removeprefix("$").removeprefix(".")
        lines.append(f"{location}: {message}" if location else message)
        if error.validator == "additionalProperties" and not location:
            lines.append(f"Valid arguments: {', '.join(sorted(error.schema['properties']))}")
    return "\n".join([f"Invalid arguments for {name}:", *lines]) if lines else None


def tool_access_error(config: NewRelicConfig, name: str) -> str | None:
    """Enforce allow/deny lists and write/destructive gating. Returns an error message or None."""
    allowed = config.effective_allowed_tools
    if allowed is not None and name not in allowed:
        return f"Tool '{name}' is not in the configured allowlist."
    if name in config.effective_disabled_tools:
        return f"Tool '{name}' is disabled by configuration."
    if name == "nerdgraph_query" and not config.nerdgraph_enabled:
        return (
            f"Tool '{name}' runs raw NerdGraph and is disabled. "
            "Set NEW_RELIC_MCP_ENABLE_NERDGRAPH=true (or --enable-nerdgraph) to allow it."
        )
    if name in WRITE_TOOLS and not config.writes_enabled:
        return (
            f"Tool '{name}' is a write operation and writes are disabled. "
            "Set NEW_RELIC_MCP_ENABLE_WRITES=true (or --enable-writes) to allow it."
        )
    if name in DESTRUCTIVE_TOOLS and not config.destructive_enabled:
        return (
            f"Tool '{name}' is destructive and destructive operations are disabled. "
            "Set NEW_RELIC_MCP_ENABLE_DESTRUCTIVE=true (or --enable-destructive) to allow it."
        )
    return None


def exposed_tools(config: NewRelicConfig) -> list[Tool]:
    """The tools this configuration lets a client call, annotated with whether they change New Relic state."""
    raw_mutations = {"nerdgraph_query"} if config.mutations_enabled else set()
    return [
        tool.model_copy(
            update={
                "annotations": ToolAnnotations(
                    read_only_hint=tool.name not in WRITE_TOOLS | raw_mutations,
                    destructive_hint=tool.name in DESTRUCTIVE_TOOLS | raw_mutations,
                    open_world_hint=True,
                )
            }
        )
        for tool in get_all_tools()
        if tool_access_error(config, tool.name) is None
    ]


class ToolHandlers:
    """Handles MCP tool operations using Strategy pattern"""

    def __init__(self, client: NewRelicClient, config: NewRelicConfig):
        self.client = client
        self.config = config
        self._strategies = {
            "query_nrql": QueryNRQLHandler(client, config),
            "nerdgraph_query": NerdGraphQueryHandler(client, config),
            "get_app_performance": AppPerformanceHandler(client, config),
            "get_app_errors": AppErrorsHandler(client, config),
            "get_incidents": IncidentsHandler(client, config),
            "get_infrastructure_hosts": InfrastructureHandler(client, config),
            "get_alert_violations": AlertViolationsHandler(client, config),
            "get_deployments": DeploymentsHandler(client, config),
            "create_deployment": CreateDeploymentHandler(client, config),
            "get_alert_notifications": NotificationsHandler(client, config),
            "get_dashboards": GetDashboardsHandler(client, config),
            "create_dashboard": CreateDashboardHandler(client, config),
            "update_dashboard": UpdateDashboardHandler(client, config),
            "add_widget_to_dashboard": AddWidgetHandler(client, config),
            "get_dashboard_widgets": GetWidgetsHandler(client, config),
            "update_widget": UpdateWidgetHandler(client, config),
            "delete_widget": DeleteWidgetHandler(client, config),
            "delete_dashboard": DeleteDashboardHandler(client, config),
            "undelete_dashboard": UndeleteDashboardHandler(client, config),
            "add_dashboard_page": AddDashboardPageHandler(client, config),
            "export_dashboard": ExportDashboardHandler(client, config),
            "replace_dashboard": ReplaceDashboardHandler(client, config),
            "create_dashboard_snapshot_url": CreateDashboardSnapshotHandler(client, config),
            "create_alert_policy": CreateAlertPolicyHandler(client, config),
            "update_alert_policy": UpdateAlertPolicyHandler(client, config),
            "delete_alert_policy": DeleteAlertPolicyHandler(client, config),
            "create_nrql_condition": CreateNRQLConditionHandler(client, config),
            "update_nrql_condition": UpdateNRQLConditionHandler(client, config),
            "delete_nrql_condition": DeleteNRQLConditionHandler(client, config),
            "create_notification_destination": CreateNotificationDestinationHandler(client, config),
            "delete_notification_destination": DeleteNotificationDestinationHandler(client, config),
            "create_notification_channel": CreateNotificationChannelHandler(client, config),
            "delete_notification_channel": DeleteNotificationChannelHandler(client, config),
            "create_workflow": CreateWorkflowHandler(client, config),
            "update_workflow": UpdateWorkflowHandler(client, config),
            "delete_workflow": DeleteWorkflowHandler(client, config),
            "create_muting_rule": CreateMutingRuleHandler(client, config),
            "list_muting_rules": ListMutingRulesHandler(client, config),
            "update_muting_rule": UpdateMutingRuleHandler(client, config),
            "delete_muting_rule": DeleteMutingRuleHandler(client, config),
            "list_alert_policies": ListAlertPoliciesHandler(client, config),
            "list_alert_conditions": ListAlertConditionsHandler(client, config),
            "get_alert_condition": GetAlertConditionHandler(client, config),
            "list_notification_destinations": ListNotificationDestinationsHandler(client, config),
            "list_notification_channels": ListNotificationChannelsHandler(client, config),
            "list_workflows": ListWorkflowsHandler(client, config),
            "entity_search": EntitySearchHandler(client, config),
            "decode_entity_guid": DecodeEntityGuidHandler(client, config),
            "get_entity": GetEntityHandler(client, config),
            "get_entity_tags": GetEntityTagsHandler(client, config),
            "add_tags_to_entity": AddTagsHandler(client, config),
            "replace_tags_on_entity": ReplaceTagsHandler(client, config),
            "delete_tags_from_entity": DeleteTagsHandler(client, config),
            "delete_tag_values": DeleteTagValuesHandler(client, config),
            "list_service_levels": ListServiceLevelsHandler(client, config),
            "get_service_level": GetServiceLevelHandler(client, config),
            "create_service_level": CreateServiceLevelHandler(client, config),
            "update_service_level": UpdateServiceLevelHandler(client, config),
            "delete_service_level": DeleteServiceLevelHandler(client, config),
            "list_synthetic_monitors": ListSyntheticMonitorsHandler(client, config),
            "get_synthetic_results": GetSyntheticResultsHandler(client, config),
        }

    async def handle_tool_call(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        try:
            strategy = self._strategies.get(name)
            if strategy is None:
                return self._failure(f"Unknown tool: {name}")

            access_error = self._validate_tool_access(name)
            if access_error:
                return self._failure(f"Error: {access_error}")

            invalid = argument_error(name, arguments)
            if invalid:
                return self._failure(f"Error: {invalid}")

            account_id, account_error = self._resolve_account_id(arguments, strategy.requires_account_id)
            if account_error:
                return self._failure(f"Error: {account_error}")

            return CallToolResult(content=list(await strategy.handle(arguments, account_id or "")))

        except (ValidationError, ToolError) as e:
            return self._failure(f"Error: {redact_secrets(str(e))}")
        except Exception as e:
            message = redact_secrets(str(e))
            logger.error("Error calling tool %s: %s", name, message)
            return self._failure(f"Error executing {name}: {message}")

    @staticmethod
    def _failure(text: str) -> CallToolResult:
        return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)

    def _validate_tool_access(self, name: str) -> str | None:
        return tool_access_error(self.config, name)

    def _resolve_account_id(
        self, arguments: dict[str, Any], requires_account_id: bool
    ) -> tuple[str | None, str | None]:
        """Resolve the target account, blocking cross-account overrides unless enabled."""
        requested = arguments.get("account_id")
        configured = self.config.account_id
        account_id = requested or configured

        if requires_account_id and not account_id:
            return None, "Account ID not provided. Provide via config file, command line, or account_id parameter."

        if requested and configured and str(requested) != str(configured) and not self.config.account_override_enabled:
            return None, (
                "account_id override is disabled. "
                "Set NEW_RELIC_MCP_ALLOW_ACCOUNT_OVERRIDE=true (or --allow-account-override) for multi-account use."
            )

        return account_id, None
