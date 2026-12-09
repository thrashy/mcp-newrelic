"""
New Relic Alerts API client.

Handles alert policies, conditions, destinations, channels, and workflows.
"""

import logging
from typing import Any

from ..types import ApiError, PaginatedResult
from ..utils.error_handling import API_ERRORS, handle_api_error, handle_graphql_notification_errors
from ..utils.graphql_helpers import extract_nested_data
from .base_client import BaseNewRelicClient

logger = logging.getLogger(__name__)


NRQL_UPDATE_MUTATIONS = {
    "STATIC": ("alertsNrqlConditionStaticUpdate", "AlertsNrqlConditionUpdateStaticInput"),
    "BASELINE": ("alertsNrqlConditionBaselineUpdate", "AlertsNrqlConditionUpdateBaselineInput"),
}

NRQL_CREATE_MUTATIONS = {
    "STATIC": ("alertsNrqlConditionStaticCreate", "AlertsNrqlConditionStaticInput"),
    "BASELINE": ("alertsNrqlConditionBaselineCreate", "AlertsNrqlConditionBaselineInput"),
}

DEFAULT_EVENT_FLOW_DELAY = 120


def _signal_input(
    aggregation_window: int | None,
    aggregation_method: str | None,
    aggregation_delay: int | None,
    aggregation_timer: int | None,
) -> dict[str, Any]:
    """Build a NRQL condition signal. Setting a method nulls the cadence offset and the other method's setting,
    because NerdGraph rejects an update that leaves a stored evaluationOffset next to an aggregationMethod."""
    signal: dict[str, Any] = {}
    if aggregation_window is not None:
        signal["aggregationWindow"] = aggregation_window
    if aggregation_method is not None:
        signal["aggregationMethod"] = aggregation_method
        signal["evaluationOffset"] = None
        signal["aggregationDelay"] = (
            (aggregation_delay if aggregation_delay is not None else DEFAULT_EVENT_FLOW_DELAY)
            if aggregation_method == "EVENT_FLOW"
            else None
        )
        signal["aggregationTimer"] = aggregation_timer if aggregation_method == "EVENT_TIMER" else None
    else:
        if aggregation_delay is not None:
            signal["aggregationDelay"] = aggregation_delay
        if aggregation_timer is not None:
            signal["aggregationTimer"] = aggregation_timer
    return signal


NRQL_CONDITION_FIELDS = """
id
name
description
enabled
type
policyId
runbookUrl
titleTemplate
violationTimeLimitSeconds
nrql { query }
terms {
  operator
  priority
  threshold
  thresholdDuration
  thresholdOccurrences
  disableHealthStatusReporting
  disableEventCreation
}
signal {
  aggregationWindow
  aggregationMethod
  aggregationDelay
  aggregationTimer
  evaluationOffset
  evaluationDelay
  fillOption
  fillValue
  slideBy
}
expiration {
  expirationDuration
  openViolationOnExpiration
  closeViolationsOnExpiration
  ignoreOnExpectedTermination
}
... on AlertsNrqlBaselineCondition { baselineDirection signalSeasonality }
... on AlertsNrqlStaticCondition { terms { prediction { predictBy preferPredictionViolation } } }
createdAt
updatedAt
"""

_SETTING_FIELDS = {
    "runbook_url": (None, "runbookUrl"),
    "title_template": (None, "titleTemplate"),
    "violation_time_limit_seconds": (None, "violationTimeLimitSeconds"),
    "fill_option": ("signal", "fillOption"),
    "fill_value": ("signal", "fillValue"),
    "slide_by": ("signal", "slideBy"),
    "evaluation_delay": ("signal", "evaluationDelay"),
    "expiration_duration": ("expiration", "expirationDuration"),
    "open_violation_on_expiration": ("expiration", "openViolationOnExpiration"),
    "close_violations_on_expiration": ("expiration", "closeViolationsOnExpiration"),
    "ignore_on_expected_termination": ("expiration", "ignoreOnExpectedTermination"),
}
CONDITION_SETTING_KEYS = tuple(_SETTING_FIELDS)


def _apply_settings(
    condition: dict[str, Any], settings: dict[str, Any] | None, current_expiration: dict[str, Any] | None = None
) -> None:
    """Copy optional condition settings (tool argument names) into a NerdGraph condition input.

    Expiration is sent whole, starting from current_expiration, so an update of one flag keeps the others.
    """
    for key, value in (settings or {}).items():
        if value is None or key not in _SETTING_FIELDS:
            continue
        section, field = _SETTING_FIELDS[key]
        if section is None:
            condition[field] = value
        elif section == "expiration" and "expiration" not in condition:
            condition["expiration"] = {k: v for k, v in (current_expiration or {}).items() if v is not None}
            condition["expiration"][field] = value
        else:
            condition.setdefault(section, {})[field] = value


_TERM_DEFAULTS = {"operator": "ABOVE", "thresholdDuration": 300, "thresholdOccurrences": "AT_LEAST_ONCE"}


def _merge_term(
    existing_terms: list[dict[str, Any]], priority: str | None, changes: dict[str, Any]
) -> list[dict[str, Any]] | ApiError:
    """Return every existing term with only the targeted priority's term changed, since NerdGraph replaces the list.

    Without a priority the CRITICAL term is targeted, or the only term when there is no CRITICAL one.
    """
    terms = [{k: v for k, v in term.items() if v is not None} for term in existing_terms]
    priorities = [str(term.get("priority", "")).upper() for term in terms]
    if priority is None:
        priority = priorities[0] if len(terms) == 1 else "CRITICAL"
    priority = priority.upper()
    updates = {k: v for k, v in changes.items() if v is not None}
    for term in terms:
        if str(term.get("priority", "")).upper() == priority:
            term.update(updates)
            return terms
    if "threshold" not in updates:
        return ApiError(f"The condition has no {priority} term; pass threshold to add one")
    template = {k: v for k, v in (terms[0] if terms else _TERM_DEFAULTS).items() if k in _TERM_DEFAULTS}
    return [*terms, {**_TERM_DEFAULTS, **template, **updates, "priority": priority}]


class AlertsClient:
    """Client for New Relic alerts APIs"""

    def __init__(self, base: BaseNewRelicClient):
        self._base = base

    async def create_alert_policy(
        self, account_id: str, name: str, incident_preference: str = "PER_POLICY"
    ) -> dict[str, Any] | ApiError:
        """Create a new alert policy"""
        mutation = """
        mutation($accountId: Int!, $policy: AlertsPolicyInput!) {
          alertsPolicyCreate(accountId: $accountId, policy: $policy) {
            id
            name
            incidentPreference
          }
        }
        """

        policy_input = {"name": name, "incidentPreference": incident_preference}

        return await self._base.execute_mutation(
            mutation,
            {"accountId": int(account_id), "policy": policy_input},
            "alertsPolicyCreate",
            "create alert policy",
        )

    async def create_nrql_condition(
        self,
        account_id: str,
        policy_id: str,
        name: str,
        nrql_query: str,
        threshold: float,
        threshold_duration: int = 300,
        threshold_operator: str = "ABOVE",
        priority: str = "CRITICAL",
        aggregation_window: int = 60,
        description: str | None = None,
        threshold_occurrences: str = "AT_LEAST_ONCE",
        aggregation_method: str = "EVENT_FLOW",
        aggregation_delay: int | None = None,
        aggregation_timer: int | None = None,
        condition_type: str = "STATIC",
        baseline_direction: str | None = None,
        signal_seasonality: str | None = None,
        warning_threshold: float | None = None,
        settings: dict[str, Any] | None = None,
    ) -> dict[str, Any] | ApiError:
        """Create a NRQL alert condition (STATIC threshold or BASELINE anomaly).

        warning_threshold adds a WARNING term next to the priority term; settings takes the optional
        CONDITION_SETTING_KEYS (runbook, title template, fill, slide-by, loss of signal, ...).
        """
        if condition_type not in NRQL_CREATE_MUTATIONS:
            return ApiError(f"Creating {condition_type} NRQL conditions is not supported")
        is_baseline = condition_type == "BASELINE"
        if is_baseline and not baseline_direction:
            return ApiError("BASELINE conditions need baseline_direction (LOWER_ONLY, UPPER_ONLY, UPPER_AND_LOWER)")
        if is_baseline and threshold_operator != "ABOVE":
            return ApiError("BASELINE conditions only accept threshold_operator ABOVE (deviations from the baseline)")
        mutation_name, input_type = NRQL_CREATE_MUTATIONS[condition_type]
        baseline_fields = "baselineDirection\n            signalSeasonality" if is_baseline else ""

        mutation = f"""
        mutation($accountId: Int!, $policyId: ID!, $condition: {input_type}!) {{
          {mutation_name}(accountId: $accountId, policyId: $policyId, condition: $condition) {{
            id
            {baseline_fields}
            name
            enabled
            nrql {{
              query
            }}
            signal {{
              aggregationWindow
              aggregationMethod
              aggregationDelay
              aggregationTimer
            }}
            terms {{
              operator
              priority
              threshold
              thresholdDuration
              thresholdOccurrences
            }}
          }}
        }}
        """

        signal = _signal_input(aggregation_window, aggregation_method, aggregation_delay, aggregation_timer)
        condition_config: dict[str, Any] = {
            "name": name,
            "enabled": True,
            "nrql": {"query": nrql_query},
            "signal": {k: v for k, v in signal.items() if v is not None},
            "terms": [
                {
                    "operator": threshold_operator,
                    "priority": priority,
                    "threshold": threshold,
                    "thresholdDuration": threshold_duration,
                    "thresholdOccurrences": threshold_occurrences,
                }
            ],
        }

        if warning_threshold is not None:
            condition_config["terms"].append(
                {**condition_config["terms"][0], "priority": "WARNING", "threshold": warning_threshold}
            )
        _apply_settings(condition_config, settings)
        if description:
            condition_config["description"] = description
        if is_baseline:
            condition_config["baselineDirection"] = baseline_direction
            if signal_seasonality:
                condition_config["signalSeasonality"] = signal_seasonality

        return await self._base.execute_mutation(
            mutation,
            {"accountId": int(account_id), "policyId": policy_id, "condition": condition_config},
            mutation_name,
            "create NRQL condition",
        )

    async def create_notification_destination(
        self, account_id: str, name: str, destination_type: str, properties: dict[str, Any]
    ) -> dict[str, Any] | ApiError:
        """Create a notification destination"""
        mutation = """
        mutation($accountId: Int!, $destination: AiNotificationsDestinationInput!) {
          aiNotificationsCreateDestination(accountId: $accountId, destination: $destination) {
            destination {
              id
              name
              type
              properties {
                key
                value
              }
            }
            error {
              ... on AiNotificationsResponseError { description type details }
              ... on AiNotificationsSuggestionError { description type details }
              ... on AiNotificationsDataValidationError { details fields { field message } }
              ... on AiNotificationsConstraintsError { constraints { name dependencies } }
            }
          }
        }
        """

        destination_config = {
            "name": name,
            "type": destination_type,
            "properties": [{"key": k, "value": v} for k, v in properties.items()],
        }

        try:
            result = await self._base.execute_graphql(
                mutation, {"accountId": int(account_id), "destination": destination_config}
            )

            create_result = result.get("data", {}).get("aiNotificationsCreateDestination", {})
            error_response = handle_graphql_notification_errors(create_result, "Destination creation")
            if error_response:
                return error_response

            destination: dict[str, Any] = create_result.get("destination") or {}
            return destination

        except API_ERRORS as e:
            return handle_api_error("create notification destination", e)

    async def create_notification_channel(
        self,
        account_id: str,
        name: str,
        destination_id: str,
        channel_type: str,
        product: str = "IINT",
        properties: dict[str, Any] | None = None,
    ) -> dict[str, Any] | ApiError:
        """Create a notification channel"""
        mutation = """
        mutation($accountId: Int!, $channel: AiNotificationsChannelInput!) {
          aiNotificationsCreateChannel(accountId: $accountId, channel: $channel) {
            channel {
              id
              name
              type
              destinationId
              product
              properties {
                key
                value
              }
            }
            error {
              ... on AiNotificationsResponseError { description type details }
              ... on AiNotificationsSuggestionError { description type details }
              ... on AiNotificationsDataValidationError { details fields { field message } }
              ... on AiNotificationsConstraintsError { constraints { name dependencies } }
            }
          }
        }
        """

        channel_config = {
            "name": name,
            "type": channel_type,
            "destinationId": destination_id,
            "product": product,
            "properties": [{"key": k, "value": v} for k, v in (properties or {}).items()],
        }

        try:
            result = await self._base.execute_graphql(
                mutation, {"accountId": int(account_id), "channel": channel_config}
            )

            create_result = result.get("data", {}).get("aiNotificationsCreateChannel", {})
            error_response = handle_graphql_notification_errors(create_result, "Channel creation")
            if error_response:
                return error_response

            channel: dict[str, Any] = create_result.get("channel") or {}
            return channel

        except API_ERRORS as e:
            return handle_api_error("create notification channel", e)

    async def create_workflow(
        self,
        account_id: str,
        name: str,
        channel_ids: list[str],
        enabled: bool = True,
        filter_name: str = "Filter-name",
        filter_predicates: list[dict[str, Any]] | None = None,
        muting_rules_handling: str = "NOTIFY_ALL_ISSUES",
    ) -> dict[str, Any] | ApiError:
        """Create a workflow to connect alerts to notification channels"""
        mutation = """
        mutation($accountId: Int!, $createWorkflowData: AiWorkflowsCreateWorkflowInput!) {
          aiWorkflowsCreateWorkflow(accountId: $accountId, createWorkflowData: $createWorkflowData) {
            workflow {
              id
              name
              enrichments {
                configurations {
                  ... on AiWorkflowsNrqlConfiguration {
                    query
                  }
                }
                id
                name
                type
              }
              destinationConfigurations {
                channelId
                name
                type
              }
              issuesFilter {
                name
                predicates {
                  attribute
                  operator
                  values
                }
                type
              }
            }
            errors {
              description
              type
            }
          }
        }
        """

        workflow_config: dict[str, Any] = {
            "name": name,
            "workflowEnabled": enabled,
            "destinationsEnabled": True,
            "enrichmentsEnabled": True,
            "mutingRulesHandling": muting_rules_handling,
            "destinationConfigurations": [{"channelId": cid} for cid in channel_ids],
            "issuesFilter": {"name": filter_name, "type": "FILTER", "predicates": filter_predicates or []},
        }

        create_result = await self._base.execute_mutation(
            mutation,
            {"accountId": int(account_id), "createWorkflowData": workflow_config},
            "aiWorkflowsCreateWorkflow",
            "create workflow",
        )
        if isinstance(create_result, ApiError):
            return create_result

        workflow: dict[str, Any] = create_result.get("workflow") or {}
        return workflow

    async def get_alert_policies(self, account_id: str) -> PaginatedResult | ApiError:
        """Get list of alert policies with cursor-based pagination"""
        query = """
        query($accountId: Int!, $cursor: String) {
          actor {
            account(id: $accountId) {
              alerts {
                policiesSearch(cursor: $cursor) {
                  policies {
                    id
                    name
                    incidentPreference
                  }
                  nextCursor
                  totalCount
                }
              }
            }
          }
        }
        """

        try:
            return await self._base.paginate_graphql(
                query,
                {"accountId": int(account_id)},
                ["data", "actor", "account", "alerts", "policiesSearch"],
                "policies",
            )
        except API_ERRORS as e:
            return handle_api_error("get alert policies", e)

    async def get_alert_conditions(
        self,
        account_id: str,
        policy_id: str | None = None,
        name: str | None = None,
        query: str | None = None,
        name_like: str | None = None,
    ) -> PaginatedResult | ApiError:
        """Get alert conditions with cursor-based pagination, optionally filtered"""
        query_str = f"""
        query($accountId: Int!, $searchCriteria: AlertsNrqlConditionsSearchCriteriaInput, $cursor: String) {{
          actor {{
            account(id: $accountId) {{
              alerts {{
                nrqlConditionsSearch(searchCriteria: $searchCriteria, cursor: $cursor) {{
                  nrqlConditions {{
                    {NRQL_CONDITION_FIELDS}
                  }}
                  nextCursor
                  totalCount
                }}
              }}
            }}
          }}
        }}
        """

        search_criteria: dict[str, Any] = {}
        if policy_id:
            search_criteria["policyId"] = policy_id
        if name:
            search_criteria["name"] = name
        if name_like:
            search_criteria["nameLike"] = name_like
        if query:
            search_criteria["queryLike"] = query

        try:
            return await self._base.paginate_graphql(
                query_str,
                {"accountId": int(account_id), "searchCriteria": search_criteria},
                ["data", "actor", "account", "alerts", "nrqlConditionsSearch"],
                "nrqlConditions",
            )
        except API_ERRORS as e:
            return handle_api_error("get alert conditions", e)

    async def get_destinations(self, account_id: str) -> PaginatedResult | ApiError:
        """Get notification destinations"""
        query = """
        query($accountId: Int!, $cursor: String) {
          actor {
            account(id: $accountId) {
              aiNotifications {
                destinations(cursor: $cursor) {
                  entities {
                    id
                    name
                    type
                    properties {
                      key
                      value
                    }
                    createdAt
                    updatedAt
                  }
                  nextCursor
                  totalCount
                }
              }
            }
          }
        }
        """

        try:
            return await self._base.paginate_graphql(
                query,
                {"accountId": int(account_id)},
                ["data", "actor", "account", "aiNotifications", "destinations"],
                "entities",
            )
        except API_ERRORS as e:
            return handle_api_error("get destinations", e)

    async def get_notification_channels(self, account_id: str) -> PaginatedResult | ApiError:
        """Get notification channels"""
        query = """
        query($accountId: Int!, $cursor: String) {
          actor {
            account(id: $accountId) {
              aiNotifications {
                channels(cursor: $cursor) {
                  entities {
                    id
                    name
                    type
                    destinationId
                    product
                    properties {
                      key
                      value
                    }
                    createdAt
                    updatedAt
                  }
                  nextCursor
                  totalCount
                }
              }
            }
          }
        }
        """

        try:
            return await self._base.paginate_graphql(
                query,
                {"accountId": int(account_id)},
                ["data", "actor", "account", "aiNotifications", "channels"],
                "entities",
            )
        except API_ERRORS as e:
            return handle_api_error("get notification channels", e)

    async def get_workflows(self, account_id: str, name_like: str | None = None) -> PaginatedResult | ApiError:
        """Get workflows, optionally only those whose name contains name_like"""
        query = """
        query($accountId: Int!, $cursor: String, $filters: AiWorkflowsFilters) {
          actor {
            account(id: $accountId) {
              aiWorkflows {
                workflows(cursor: $cursor, filters: $filters) {
                  entities {
                    id
                    name
                    workflowEnabled
                    mutingRulesHandling
                    destinationsEnabled
                    enrichmentsEnabled
                    destinationConfigurations {
                      channelId
                      name
                      type
                      notificationTriggers
                    }
                    issuesFilter {
                      name
                      type
                      predicates {
                        attribute
                        operator
                        values
                      }
                    }
                    enrichments {
                      id
                      name
                      type
                    }
                    createdAt
                    updatedAt
                  }
                  nextCursor
                  totalCount
                }
              }
            }
          }
        }
        """

        try:
            return await self._base.paginate_graphql(
                query,
                {"accountId": int(account_id), "filters": {"nameLike": name_like} if name_like else None},
                ["data", "actor", "account", "aiWorkflows", "workflows"],
                "entities",
            )
        except API_ERRORS as e:
            return handle_api_error("get workflows", e)

    async def delete_alert_policy(self, account_id: str, policy_id: str) -> dict[str, Any] | ApiError:
        """Delete an alert policy"""
        mutation = """
        mutation($accountId: Int!, $id: ID!) {
          alertsPolicyDelete(accountId: $accountId, id: $id) {
            id
          }
        }
        """

        delete_result = await self._base.execute_mutation(
            mutation, {"accountId": int(account_id), "id": policy_id}, "alertsPolicyDelete", "delete alert policy"
        )
        if isinstance(delete_result, ApiError):
            return delete_result

        return {
            "success": True,
            "id": delete_result.get("id"),
            "message": f"Alert policy '{policy_id}' deleted successfully",
        }

    async def update_alert_policy(
        self,
        account_id: str,
        policy_id: str,
        name: str | None = None,
        incident_preference: str | None = None,
    ) -> dict[str, Any] | ApiError:
        """Update an existing alert policy"""
        mutation = """
        mutation($accountId: Int!, $id: ID!, $policy: AlertsPolicyUpdateInput!) {
          alertsPolicyUpdate(accountId: $accountId, id: $id, policy: $policy) {
            id
            name
            incidentPreference
          }
        }
        """

        policy_input: dict[str, Any] = {}
        if name is not None:
            policy_input["name"] = name
        if incident_preference is not None:
            policy_input["incidentPreference"] = incident_preference

        return await self._base.execute_mutation(
            mutation,
            {"accountId": int(account_id), "id": policy_id, "policy": policy_input},
            "alertsPolicyUpdate",
            "update alert policy",
        )

    async def delete_nrql_condition(self, account_id: str, condition_id: str) -> dict[str, Any] | ApiError:
        """Delete an alert condition"""
        mutation = """
        mutation($accountId: Int!, $id: ID!) {
          alertsConditionDelete(accountId: $accountId, id: $id) {
            id
          }
        }
        """

        delete_result = await self._base.execute_mutation(
            mutation,
            {"accountId": int(account_id), "id": condition_id},
            "alertsConditionDelete",
            "delete alert condition",
        )
        if isinstance(delete_result, ApiError):
            return delete_result

        return {
            "success": True,
            "id": delete_result.get("id"),
            "message": "Alert condition deleted successfully",
        }

    async def get_nrql_condition(self, account_id: str, condition_id: str) -> dict[str, Any] | ApiError:
        """Fetch a single NRQL condition by ID with its full configuration."""
        query_str = f"""
        query($accountId: Int!, $conditionId: ID!) {{
          actor {{
            account(id: $accountId) {{
              alerts {{
                nrqlCondition(id: $conditionId) {{
                  {NRQL_CONDITION_FIELDS}
                }}
              }}
            }}
          }}
        }}
        """
        try:
            result = await self._base.execute_graphql(
                query_str, {"accountId": int(account_id), "conditionId": condition_id}
            )
            condition: dict[str, Any] = extract_nested_data(
                result, ["data", "actor", "account", "alerts", "nrqlCondition"]
            )
            if not condition:
                return ApiError(f"Condition '{condition_id}' not found")
            return condition
        except API_ERRORS as e:
            return handle_api_error("fetch NRQL condition", e)

    async def update_nrql_condition(
        self,
        account_id: str,
        condition_id: str,
        name: str | None = None,
        nrql_query: str | None = None,
        enabled: bool | None = None,
        threshold: float | None = None,
        threshold_operator: str | None = None,
        threshold_duration: int | None = None,
        description: str | None = None,
        priority: str | None = None,
        aggregation_window: int | None = None,
        threshold_occurrences: str | None = None,
        aggregation_method: str | None = None,
        aggregation_delay: int | None = None,
        aggregation_timer: int | None = None,
        baseline_direction: str | None = None,
        signal_seasonality: str | None = None,
        settings: dict[str, Any] | None = None,
    ) -> dict[str, Any] | ApiError:
        """Update an existing NRQL alert condition (fetch-then-merge for partial updates)."""
        current = await self.get_nrql_condition(account_id, condition_id)
        if isinstance(current, ApiError):
            return current
        condition_type = current.get("type")
        if condition_type not in NRQL_UPDATE_MUTATIONS:
            return ApiError(f"Updating {condition_type} NRQL conditions is not supported")
        if condition_type != "BASELINE" and (baseline_direction or signal_seasonality):
            return ApiError("baseline_direction and signal_seasonality only apply to BASELINE conditions")
        mutation_name, input_type = NRQL_UPDATE_MUTATIONS[condition_type]

        mutation = f"""
        mutation($accountId: Int!, $id: ID!, $condition: {input_type}!) {{
          {mutation_name}(accountId: $accountId, id: $id, condition: $condition) {{
            id
            name
            enabled
            nrql {{
              query
            }}
            terms {{
              operator
              priority
              threshold
              thresholdDuration
              thresholdOccurrences
            }}
            signal {{
              aggregationWindow
              aggregationMethod
              aggregationDelay
              aggregationTimer
            }}
          }}
        }}
        """

        condition_config: dict[str, Any] = {}
        if name is not None:
            condition_config["name"] = name
        if nrql_query is not None:
            condition_config["nrql"] = {"query": nrql_query}
        if enabled is not None:
            condition_config["enabled"] = enabled
        if description is not None:
            condition_config["description"] = description
        signal = _signal_input(aggregation_window, aggregation_method, aggregation_delay, aggregation_timer)
        if signal:
            condition_config["signal"] = signal
        _apply_settings(condition_config, settings, current.get("expiration"))
        if baseline_direction:
            condition_config["baselineDirection"] = baseline_direction
        if signal_seasonality:
            condition_config["signalSeasonality"] = signal_seasonality
        term_changes = {
            "threshold": threshold,
            "operator": threshold_operator,
            "thresholdDuration": threshold_duration,
            "thresholdOccurrences": threshold_occurrences,
        }
        if priority is not None or any(v is not None for v in term_changes.values()):
            terms = _merge_term(current.get("terms") or [], priority, term_changes)
            if isinstance(terms, ApiError):
                return terms
            condition_config["terms"] = terms

        return await self._base.execute_mutation(
            mutation,
            {"accountId": int(account_id), "id": condition_id, "condition": condition_config},
            mutation_name,
            "update NRQL condition",
        )

    async def delete_notification_destination(self, account_id: str, destination_id: str) -> dict[str, Any] | ApiError:
        """Delete a notification destination"""
        mutation = """
        mutation($accountId: Int!, $destinationId: ID!) {
          aiNotificationsDeleteDestination(accountId: $accountId, destinationId: $destinationId) {
            ids
            error {
              description
              type
            }
          }
        }
        """

        try:
            result = await self._base.execute_graphql(
                mutation, {"accountId": int(account_id), "destinationId": destination_id}
            )

            delete_result = result.get("data", {}).get("aiNotificationsDeleteDestination", {})
            error = delete_result.get("error")
            if error:
                error_msg = error.get("description", error.get("type", "Unknown error"))
                return ApiError(f"Destination deletion failed: {error_msg}")

            return {
                "success": True,
                "id": destination_id,
                "message": "Notification destination deleted successfully",
            }

        except API_ERRORS as e:
            return handle_api_error("delete notification destination", e)

    async def create_muting_rule(
        self,
        account_id: str,
        name: str,
        description: str | None = None,
        enabled: bool = True,
        condition_operator: str = "AND",
        conditions: list[dict[str, Any]] | None = None,
        schedule: dict[str, Any] | None = None,
        action_on_window_ended: str | None = None,
    ) -> dict[str, Any] | ApiError:
        """Create a muting rule to suppress alert notifications"""
        mutation = """
        mutation($accountId: Int!, $rule: AlertsMutingRuleInput!) {
          alertsMutingRuleCreate(accountId: $accountId, rule: $rule) {
            id
            name
            description
            enabled
            condition {
              operator
              conditions {
                attribute
                operator
                values
              }
            }
            schedule {
              startTime
              endTime
              timeZone
              repeat
              endRepeat
              repeatCount
              weeklyRepeatDays
            }
            actionOnMutingRuleWindowEnded
          }
        }
        """

        rule_input: dict[str, Any] = {
            "name": name,
            "enabled": enabled,
            "condition": {
                "operator": condition_operator,
                "conditions": conditions or [],
            },
        }

        if description:
            rule_input["description"] = description
        if schedule:
            rule_input["schedule"] = schedule
        if action_on_window_ended:
            rule_input["actionOnMutingRuleWindowEnded"] = action_on_window_ended

        return await self._base.execute_mutation(
            mutation, {"accountId": int(account_id), "rule": rule_input}, "alertsMutingRuleCreate", "create muting rule"
        )

    async def get_muting_rules(self, account_id: str) -> PaginatedResult | ApiError:
        """Get all muting rules for the account"""
        query = """
        query($accountId: Int!) {
          actor {
            account(id: $accountId) {
              alerts {
                mutingRules {
                  id
                  name
                  description
                  enabled
                  condition {
                    operator
                    conditions {
                      attribute
                      operator
                      values
                    }
                  }
                  schedule {
                    startTime
                    endTime
                    timeZone
                    repeat
                    endRepeat
                    repeatCount
                    weeklyRepeatDays
                  }
                  actionOnMutingRuleWindowEnded
                  createdAt
                  updatedAt
                }
              }
            }
          }
        }
        """

        try:
            result = await self._base.execute_graphql(query, {"accountId": int(account_id)})
            data = extract_nested_data(result, ["data", "actor", "account", "alerts"])
            rules = data.get("mutingRules", [])
            return PaginatedResult(items=rules, total_count=len(rules))
        except API_ERRORS as e:
            return handle_api_error("get muting rules", e)

    async def update_muting_rule(
        self,
        account_id: str,
        rule_id: str,
        name: str | None = None,
        description: str | None = None,
        enabled: bool | None = None,
        condition_operator: str | None = None,
        conditions: list[dict[str, Any]] | None = None,
        schedule: dict[str, Any] | None = None,
        action_on_window_ended: str | None = None,
    ) -> dict[str, Any] | ApiError:
        """Update an existing muting rule. Only provided fields are sent (the API patches).

        NerdGraph takes the operator and the conditions as one object, so when only one is given
        the other is read from the current rule.
        """
        mutation = """
        mutation($accountId: Int!, $id: ID!, $rule: AlertsMutingRuleUpdateInput!) {
          alertsMutingRuleUpdate(accountId: $accountId, id: $id, rule: $rule) {
            id
            name
            description
            enabled
            condition {
              operator
              conditions {
                attribute
                operator
                values
              }
            }
            schedule {
              startTime
              endTime
              timeZone
              repeat
              endRepeat
              repeatCount
              weeklyRepeatDays
            }
            actionOnMutingRuleWindowEnded
          }
        }
        """

        rule_input: dict[str, Any] = {}
        if name is not None:
            rule_input["name"] = name
        if description is not None:
            rule_input["description"] = description
        if enabled is not None:
            rule_input["enabled"] = enabled
        if (conditions is None) != (condition_operator is None):
            current = await self._get_muting_rule_condition(account_id, rule_id)
            if isinstance(current, ApiError):
                return current
            condition_operator = condition_operator or current.get("operator")
            conditions = conditions if conditions is not None else current.get("conditions") or []
        if conditions is not None:
            rule_input["condition"] = {"operator": condition_operator, "conditions": conditions}
        if schedule is not None:
            rule_input["schedule"] = schedule
        if action_on_window_ended is not None:
            rule_input["actionOnMutingRuleWindowEnded"] = action_on_window_ended

        return await self._base.execute_mutation(
            mutation,
            {"accountId": int(account_id), "id": rule_id, "rule": rule_input},
            "alertsMutingRuleUpdate",
            "update muting rule",
        )

    async def _get_muting_rule_condition(self, account_id: str, rule_id: str) -> dict[str, Any] | ApiError:
        query = """
        query($accountId: Int!, $ruleId: ID!) {
          actor {
            account(id: $accountId) {
              alerts {
                mutingRule(id: $ruleId) {
                  condition { operator conditions { attribute operator values } }
                }
              }
            }
          }
        }
        """
        try:
            result = await self._base.execute_graphql(query, {"accountId": int(account_id), "ruleId": rule_id})
        except API_ERRORS as e:
            return handle_api_error("fetch muting rule", e)
        rule = extract_nested_data(result, ["data", "actor", "account", "alerts", "mutingRule"])
        if not rule:
            return ApiError(f"Muting rule '{rule_id}' not found")
        condition: dict[str, Any] = rule.get("condition") or {}
        return condition

    async def delete_muting_rule(self, account_id: str, rule_id: str) -> dict[str, Any] | ApiError:
        """Delete a muting rule"""
        mutation = """
        mutation($accountId: Int!, $id: ID!) {
          alertsMutingRuleDelete(accountId: $accountId, id: $id) {
            id
          }
        }
        """

        delete_result = await self._base.execute_mutation(
            mutation, {"accountId": int(account_id), "id": rule_id}, "alertsMutingRuleDelete", "delete muting rule"
        )
        if isinstance(delete_result, ApiError):
            return delete_result

        return {
            "success": True,
            "id": delete_result.get("id"),
            "message": f"Muting rule '{rule_id}' deleted successfully",
        }

    async def update_workflow(
        self,
        account_id: str,
        workflow_id: str,
        name: str | None = None,
        enabled: bool | None = None,
        destination_configurations: list[dict[str, Any]] | None = None,
        issues_filter: dict[str, Any] | None = None,
    ) -> dict[str, Any] | ApiError:
        """Update an existing workflow. Only provided fields are sent."""
        mutation = """
        mutation($accountId: Int!, $updateWorkflowData: AiWorkflowsUpdateWorkflowInput!) {
          aiWorkflowsUpdateWorkflow(accountId: $accountId, updateWorkflowData: $updateWorkflowData) {
            workflow {
              id
              name
              destinationConfigurations {
                channelId
                name
                type
              }
              issuesFilter {
                name
                predicates {
                  attribute
                  operator
                  values
                }
                type
              }
            }
            errors {
              description
              type
            }
          }
        }
        """

        update_data: dict[str, Any] = {"id": workflow_id}
        if name is not None:
            update_data["name"] = name
        if enabled is not None:
            update_data["workflowEnabled"] = enabled
        if destination_configurations is not None:
            update_data["destinationConfigurations"] = destination_configurations
        if issues_filter is not None:
            update_data["issuesFilter"] = {"filterInput": issues_filter}

        update_result = await self._base.execute_mutation(
            mutation,
            {"accountId": int(account_id), "updateWorkflowData": update_data},
            "aiWorkflowsUpdateWorkflow",
            "update workflow",
        )
        if isinstance(update_result, ApiError):
            return update_result

        workflow: dict[str, Any] = update_result.get("workflow") or {}
        return workflow

    async def delete_notification_channel(self, account_id: str, channel_id: str) -> dict[str, Any] | ApiError:
        """Delete a notification channel"""
        mutation = """
        mutation($accountId: Int!, $channelId: ID!) {
          aiNotificationsDeleteChannel(accountId: $accountId, channelId: $channelId) {
            ids
            error {
              details
            }
          }
        }
        """

        try:
            result = await self._base.execute_graphql(mutation, {"accountId": int(account_id), "channelId": channel_id})

            delete_result = result.get("data", {}).get("aiNotificationsDeleteChannel", {})
            error = delete_result.get("error")
            if error:
                return ApiError(f"Channel deletion failed: {error.get('details', 'Unknown error')}")

            return {
                "success": True,
                "id": channel_id,
                "message": "Notification channel deleted successfully",
            }

        except API_ERRORS as e:
            return handle_api_error("delete notification channel", e)

    async def delete_workflow(
        self, account_id: str, workflow_id: str, delete_channels: bool = False
    ) -> dict[str, Any] | ApiError:
        """Delete a workflow"""
        mutation = """
        mutation($accountId: Int!, $deleteChannels: Boolean!, $id: ID!) {
          aiWorkflowsDeleteWorkflow(accountId: $accountId, deleteChannels: $deleteChannels, id: $id) {
            id
            errors {
              description
              type
            }
          }
        }
        """

        delete_result = await self._base.execute_mutation(
            mutation,
            {"accountId": int(account_id), "deleteChannels": delete_channels, "id": workflow_id},
            "aiWorkflowsDeleteWorkflow",
            "delete workflow",
        )
        if isinstance(delete_result, ApiError):
            return delete_result

        return {
            "success": True,
            "id": delete_result.get("id"),
            "message": "Workflow deleted successfully",
        }
