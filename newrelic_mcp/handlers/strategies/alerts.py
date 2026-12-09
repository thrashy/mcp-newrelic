"""Alert tool handlers using Strategy pattern"""

from typing import Any

from mcp.types import TextContent

from ...client import NewRelicClient
from ...client.alerts_client import CONDITION_SETTING_KEYS
from ...types import PaginatedResult
from ...utils.alert_formatters import format_alert_condition, format_alert_policy, format_workflow
from .base import ToolHandlerStrategy, make_delete_handler


def _condition_settings(arguments: dict[str, Any]) -> dict[str, Any]:
    return {key: arguments[key] for key in CONDITION_SETTING_KEYS if key in arguments}


class CreateAlertPolicyHandler(ToolHandlerStrategy):
    """Handler for creating alert policies"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        name = arguments["name"]
        incident_preference = arguments.get("incident_preference", "PER_POLICY")

        result = self._unwrap(
            await self.client.alerts.create_alert_policy(account_id, name, incident_preference),
            f"creating alert policy '{name}'",
        )

        policy_id = result.get("id", "Unknown")
        return self._create_success_response(
            f"Alert policy '{name}' created successfully!\nPolicy ID: {policy_id}\n"
            f"Incident preference: {incident_preference}"
        )


class CreateNRQLConditionHandler(ToolHandlerStrategy):
    """Handler for creating NRQL alert conditions"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        policy_id = arguments["policy_id"]
        name = arguments["name"]
        nrql_query = arguments["nrql_query"]
        threshold = arguments["threshold"]
        threshold_duration = arguments.get("threshold_duration", 300)
        threshold_operator = arguments.get("threshold_operator", "ABOVE")
        priority = arguments.get("priority", "CRITICAL")
        aggregation_window = arguments.get("aggregation_window", 60)
        description = arguments.get("description")
        threshold_occurrences = arguments.get("threshold_occurrences", "AT_LEAST_ONCE")

        result = self._unwrap(
            await self.client.alerts.create_nrql_condition(
                account_id,
                policy_id,
                name,
                nrql_query,
                threshold,
                threshold_duration,
                threshold_operator,
                priority,
                aggregation_window,
                description,
                threshold_occurrences=threshold_occurrences,
                aggregation_method=arguments.get("aggregation_method", "EVENT_FLOW"),
                aggregation_delay=arguments.get("aggregation_delay"),
                aggregation_timer=arguments.get("aggregation_timer"),
                condition_type=arguments.get("condition_type", "STATIC"),
                baseline_direction=arguments.get("baseline_direction"),
                signal_seasonality=arguments.get("signal_seasonality"),
                warning_threshold=arguments.get("warning_threshold"),
                settings=_condition_settings(arguments),
            ),
            f"creating NRQL condition '{name}'",
        )

        condition_id = result.get("id", "Unknown")
        return self._create_success_response(
            f"NRQL alert condition '{name}' created successfully!\n"
            f"Condition ID: {condition_id}\nPolicy ID: {policy_id}\n"
            f"Threshold: {threshold_operator} {threshold} for {threshold_duration}s"
        )


class CreateNotificationDestinationHandler(ToolHandlerStrategy):
    """Handler for creating notification destinations"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        name = arguments["name"]
        destination_type = arguments["type"]
        properties = arguments["properties"]

        result = self._unwrap(
            await self.client.alerts.create_notification_destination(account_id, name, destination_type, properties),
            f"creating notification destination '{name}'",
        )

        destination_id = result.get("id", "Unknown")
        return self._create_success_response(
            f"Notification destination '{name}' ({destination_type}) created successfully!\n"
            f"Destination ID: {destination_id}"
        )


class CreateNotificationChannelHandler(ToolHandlerStrategy):
    """Handler for creating notification channels"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        name = arguments["name"]
        destination_id = arguments["destination_id"]
        channel_type = arguments["type"]
        product = arguments.get("product", "IINT")
        properties = arguments.get("properties", {})

        result = self._unwrap(
            await self.client.alerts.create_notification_channel(
                account_id, name, destination_id, channel_type, product, properties
            ),
            f"creating notification channel '{name}'",
        )

        channel_id = result.get("id", "Unknown")
        return self._create_success_response(
            f"Notification channel '{name}' ({channel_type}) created successfully!\n"
            f"Channel ID: {channel_id}\nDestination ID: {destination_id}"
        )


class CreateWorkflowHandler(ToolHandlerStrategy):
    """Handler for creating workflows"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        name = arguments["name"]
        channel_ids = arguments["channel_ids"]
        enabled = arguments.get("enabled", True)
        filter_name = arguments.get("filter_name", "Filter-name")
        filter_predicates = arguments.get("filter_predicates", [])

        result = self._unwrap(
            await self.client.alerts.create_workflow(
                account_id,
                name,
                channel_ids,
                enabled,
                filter_name,
                filter_predicates,
                muting_rules_handling=arguments.get("muting_rules_handling", "NOTIFY_ALL_ISSUES"),
            ),
            f"creating workflow '{name}'",
        )

        workflow_id = result.get("id", "Unknown")
        return self._create_success_response(
            f"Workflow '{name}' created successfully!\nWorkflow ID: {workflow_id}\n"
            f"Connected to {len(channel_ids)} notification channel(s)"
        )


class ListAlertPoliciesHandler(ToolHandlerStrategy):
    """Handler for listing alert policies"""

    async def handle(self, _arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        result = await self.client.alerts.get_alert_policies(account_id)
        return self._handle_list_response(
            result,
            error_context="listing alert policies",
            empty_message="No alert policies found.",
            item_noun="alert policies",
            format_item=format_alert_policy,
        )


DeleteAlertPolicyHandler = make_delete_handler(
    "Alert policy", "policy_id", lambda c: c.alerts.delete_alert_policy, error_noun="alert policy"
)


class UpdateAlertPolicyHandler(ToolHandlerStrategy):
    """Handler for updating alert policies"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        policy_id = arguments["policy_id"]
        name = arguments.get("name")
        incident_preference = arguments.get("incident_preference")

        result = self._unwrap(
            await self.client.alerts.update_alert_policy(account_id, policy_id, name, incident_preference),
            f"updating alert policy '{policy_id}'",
        )

        updated_name = result.get("name", policy_id)
        return self._create_success_response(f"Alert policy '{updated_name}' updated successfully.")


DeleteNRQLConditionHandler = make_delete_handler(
    "Alert condition", "condition_id", lambda c: c.alerts.delete_nrql_condition, error_noun="condition"
)


class UpdateNRQLConditionHandler(ToolHandlerStrategy):
    """Handler for updating NRQL alert conditions"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        condition_id = arguments["condition_id"]
        self._unwrap(
            await self.client.alerts.update_nrql_condition(
                account_id,
                condition_id,
                name=arguments.get("name"),
                nrql_query=arguments.get("nrql_query"),
                enabled=arguments.get("enabled"),
                threshold=arguments.get("threshold"),
                threshold_operator=arguments.get("threshold_operator"),
                threshold_duration=arguments.get("threshold_duration"),
                description=arguments.get("description"),
                priority=arguments.get("priority"),
                aggregation_window=arguments.get("aggregation_window"),
                threshold_occurrences=arguments.get("threshold_occurrences"),
                aggregation_method=arguments.get("aggregation_method"),
                aggregation_delay=arguments.get("aggregation_delay"),
                aggregation_timer=arguments.get("aggregation_timer"),
                baseline_direction=arguments.get("baseline_direction"),
                signal_seasonality=arguments.get("signal_seasonality"),
                settings=_condition_settings(arguments),
            ),
            f"updating condition '{condition_id}'",
        )
        return self._create_success_response(f"Alert condition '{condition_id}' updated successfully.")


DeleteNotificationDestinationHandler = make_delete_handler(
    "Notification destination",
    "destination_id",
    lambda c: c.alerts.delete_notification_destination,
    error_noun="destination",
)


DeleteNotificationChannelHandler = make_delete_handler(
    "Notification channel",
    "channel_id",
    lambda c: c.alerts.delete_notification_channel,
    error_noun="channel",
)


class UpdateWorkflowHandler(ToolHandlerStrategy):
    """Handler for updating workflows"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        workflow_id = arguments["workflow_id"]
        self._unwrap(
            await self.client.alerts.update_workflow(
                account_id,
                workflow_id,
                name=arguments.get("name"),
                enabled=arguments.get("enabled"),
                destination_configurations=arguments.get("destination_configurations"),
                issues_filter=arguments.get("issues_filter"),
            ),
            f"updating workflow '{workflow_id}'",
        )
        return self._create_success_response(f"Workflow '{workflow_id}' updated successfully.")


class DeleteWorkflowHandler(ToolHandlerStrategy):
    """Handler for deleting workflows"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        workflow_id = arguments["workflow_id"]
        delete_channels = arguments.get("delete_channels", False)
        self._unwrap(
            await self.client.alerts.delete_workflow(account_id, workflow_id, delete_channels),
            f"deleting workflow '{workflow_id}'",
        )
        return self._create_success_response(f"Workflow '{workflow_id}' deleted successfully.")


async def _add_policy_names(client: NewRelicClient, account_id: str, conditions: list[dict[str, Any]]) -> None:
    if not any(c.get("policyId") for c in conditions):
        return
    policies = await client.alerts.get_alert_policies(account_id)
    policy_map = (
        {str(p["id"]): p.get("name", "Unknown") for p in policies.items}
        if isinstance(policies, PaginatedResult)
        else {}
    )
    for condition in conditions:
        pid = str(condition.get("policyId", ""))
        condition["policyName"] = policy_map.get(pid, f"Policy {pid}")


class ListAlertConditionsHandler(ToolHandlerStrategy):
    """Handler for listing alert conditions"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        policy_id = arguments.get("policy_id")
        name = arguments.get("name")
        query = arguments.get("query")

        result = await self.client.alerts.get_alert_conditions(
            account_id, policy_id, name=name, query=query, name_like=arguments.get("name_like")
        )

        if isinstance(result, PaginatedResult) and result.items:
            await _add_policy_names(self.client, account_id, result.items)

        scope = f" for policy {policy_id}" if policy_id else ""
        return self._handle_list_response(
            result,
            error_context="listing alert conditions",
            empty_message=f"No alert conditions found{scope}.",
            item_noun=f"alert conditions{scope}",
            format_item=format_alert_condition,
        )


class GetAlertConditionHandler(ToolHandlerStrategy):
    """Handler for reading one NRQL alert condition"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        condition_id = arguments["condition_id"]
        condition = self._unwrap(
            await self.client.alerts.get_nrql_condition(account_id, condition_id),
            f"getting condition '{condition_id}'",
        )
        await _add_policy_names(self.client, account_id, [condition])
        return self._create_success_response(format_alert_condition(condition))


class CreateMutingRuleHandler(ToolHandlerStrategy):
    """Handler for creating muting rules"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        name = arguments["name"]
        description = arguments.get("description")
        enabled = arguments.get("enabled", True)
        condition_operator = arguments.get("condition_operator", "AND")
        conditions = arguments["conditions"]
        schedule = arguments.get("schedule")

        result = self._unwrap(
            await self.client.alerts.create_muting_rule(
                account_id,
                name,
                description,
                enabled,
                condition_operator,
                conditions,
                schedule,
                action_on_window_ended=arguments.get("action_on_window_ended"),
            ),
            f"creating muting rule '{name}'",
        )

        rule_id = result.get("id", "Unknown")
        schedule_info = result.get("schedule", {})
        schedule_str = ""
        if schedule_info:
            repeat = schedule_info.get("repeat", "")
            tz = schedule_info.get("timeZone", "")
            start = schedule_info.get("startTime", "")
            end = schedule_info.get("endTime", "")
            schedule_str = f"\nSchedule: {repeat} {start} - {end} ({tz})"

        return self._create_success_response(
            f"Muting rule '{name}' created successfully!\nRule ID: {rule_id}\nEnabled: {enabled}{schedule_str}"
        )


class ListMutingRulesHandler(ToolHandlerStrategy):
    """Handler for listing muting rules"""

    async def handle(self, _arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        result = await self.client.alerts.get_muting_rules(account_id)
        return self._handle_list_response(
            result,
            error_context="listing muting rules",
            empty_message="No muting rules found.",
            item_noun="muting rules",
            format_item=self._format_rule,
        )

    @staticmethod
    def _format_rule(rule: dict[str, Any]) -> str:
        name = rule.get("name", "Unknown")
        rule_id = rule.get("id", "Unknown")
        enabled = rule.get("enabled", "Unknown")
        description = rule.get("description")

        condition = rule.get("condition", {})
        cond_operator = condition.get("operator", "AND")
        sub_conditions = condition.get("conditions", [])

        schedule = rule.get("schedule", {})

        lines = [f"- **{name}**", f"  ID: {rule_id}", f"  Enabled: {enabled}"]

        if description:
            lines.append(f"  Description: {description}")

        if sub_conditions:
            cond_parts = []
            for c in sub_conditions:
                attr = c.get("attribute", "")
                op = c.get("operator", "")
                vals = c.get("values", [])
                cond_parts.append(f"{attr} {op} {vals}")
            lines.append(f"  Conditions ({cond_operator}): {'; '.join(cond_parts)}")

        if schedule:
            repeat = schedule.get("repeat", "ONE_TIME")
            tz = schedule.get("timeZone", "")
            start = schedule.get("startTime", "")
            end = schedule.get("endTime", "")
            days = schedule.get("weeklyRepeatDays", [])
            sched_str = f"{repeat} {start} - {end} ({tz})"
            if days:
                sched_str += f" [{', '.join(days)}]"
            if schedule.get("repeatCount"):
                sched_str += f", {schedule['repeatCount']} times"
            lines.append(f"  Schedule: {sched_str}")

        if rule.get("actionOnMutingRuleWindowEnded"):
            lines.append(f"  When the window ends: {rule['actionOnMutingRuleWindowEnded']}")

        lines.append("")
        return "\n".join(lines) + "\n"


class UpdateMutingRuleHandler(ToolHandlerStrategy):
    """Handler for updating muting rules"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        rule_id = arguments["rule_id"]
        self._unwrap(
            await self.client.alerts.update_muting_rule(
                account_id,
                rule_id,
                name=arguments.get("name"),
                description=arguments.get("description"),
                enabled=arguments.get("enabled"),
                condition_operator=arguments.get("condition_operator"),
                conditions=arguments.get("conditions"),
                schedule=arguments.get("schedule"),
                action_on_window_ended=arguments.get("action_on_window_ended"),
            ),
            f"updating muting rule '{rule_id}'",
        )
        return self._create_success_response(f"Muting rule '{rule_id}' updated successfully.")


DeleteMutingRuleHandler = make_delete_handler(
    "Muting rule", "rule_id", lambda c: c.alerts.delete_muting_rule, error_noun="muting rule"
)


class ListNotificationDestinationsHandler(ToolHandlerStrategy):
    """Handler for listing notification destinations"""

    async def handle(self, _arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        result = await self.client.alerts.get_destinations(account_id)
        return self._handle_list_response(
            result,
            error_context="listing notification destinations",
            empty_message="No notification destinations found.",
            item_noun="notification destinations",
            format_item=self._format_destination,
        )

    @staticmethod
    def _format_destination(dest: dict[str, Any]) -> str:
        name = dest.get("name", "Unknown")
        dest_id = dest.get("id", "Unknown")
        dest_type = dest.get("type", "Unknown")
        return f"- **{name}**\n  ID: {dest_id}\n  Type: {dest_type}\n\n"


class ListNotificationChannelsHandler(ToolHandlerStrategy):
    """Handler for listing notification channels"""

    async def handle(self, _arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        result = await self.client.alerts.get_notification_channels(account_id)
        return self._handle_list_response(
            result,
            error_context="listing notification channels",
            empty_message="No notification channels found.",
            item_noun="notification channels",
            format_item=self._format_channel,
        )

    @staticmethod
    def _format_channel(channel: dict[str, Any]) -> str:
        name = channel.get("name", "Unknown")
        channel_id = channel.get("id", "Unknown")
        channel_type = channel.get("type", "Unknown")
        destination_id = channel.get("destinationId", "Unknown")
        return f"- **{name}**\n  ID: {channel_id}\n  Type: {channel_type}\n  Destination ID: {destination_id}\n\n"


class ListWorkflowsHandler(ToolHandlerStrategy):
    """Handler for listing workflows"""

    async def handle(self, arguments: dict[str, Any], account_id: str) -> list[TextContent]:
        result = await self.client.alerts.get_workflows(account_id, name_like=arguments.get("name"))
        return self._handle_list_response(
            result,
            error_context="listing workflows",
            empty_message="No workflows found.",
            item_noun="workflows",
            format_item=format_workflow,
        )
