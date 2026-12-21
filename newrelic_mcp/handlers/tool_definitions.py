"""
Tool definitions for New Relic MCP Server.

Centralized definition of all available tools and their schemas.
"""

from typing import Any

from mcp.types import Tool

_ACCOUNT_ID_PROPERTY: dict[str, Any] = {"type": "string", "description": "Account ID (optional)"}

_TAGS_ARRAY_SCHEMA: dict[str, Any] = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "key": {"type": "string"},
            "value": {"type": "string"},
        },
        "required": ["key", "value"],
    },
}

_WIDGET_LAYOUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "column": {"type": "integer", "minimum": 1, "maximum": 12},
        "row": {"type": "integer", "minimum": 1},
        "width": {"type": "integer", "minimum": 1, "maximum": 12},
        "height": {"type": "integer", "minimum": 1},
    },
    "required": ["column", "row", "width", "height"],
}

_PERMISSIONS_PROPERTY: dict[str, Any] = {
    "type": "string",
    "enum": ["PUBLIC_READ_WRITE", "PUBLIC_READ_ONLY", "PRIVATE"],
    "description": (
        "Who can see and edit it: PUBLIC_READ_WRITE (everyone in the account can edit), "
        "PUBLIC_READ_ONLY (everyone can view, only the owner can edit), PRIVATE (owner only)"
    ),
}

_WIDGET_LINK_PROPERTIES: dict[str, Any] = {
    "link_url": {"type": "string", "description": "URL the widget title links to (optional)"},
    "linked_entity_guids": {
        "type": "array",
        "items": {"type": "string"},
        "description": (
            "Dashboard GUIDs this widget filters when a facet is clicked (facet linking). Pass [] to clear (optional)"
        ),
    },
}

_RAW_CONFIGURATION_PROPERTY: dict[str, Any] = {
    "type": "object",
    "description": (
        "Advanced chart display configuration sent as rawConfiguration to NerdGraph. "
        "Must include 'nrqlQueries' array with accountIds (array, not scalar). "
        "Supports: yAxisLeft ({min, max, zero}), yAxisRight ({zero, series:[{name}]}), "
        "legend ({enabled}), facet ({showOtherSeries}), platformOptions ({ignoreTimeRange}), "
        "thresholds ({isLabelVisible}), chartStyles ({lineInterpolation: linear/step/smooth}), "
        "markers ({displayedTypes: {deployments, relatedDeployments, criticalViolations, warningViolations}}). "
        "Note: logarithmic scale is NOT supported. "
        "Overrides the typed configuration when provided."
    ),
    "additionalProperties": True,
}

_RAW_CONFIG_DOCS = """Use the optional `raw_configuration` parameter to control advanced chart display settings. When provided,
it is sent as `rawConfiguration` to NerdGraph and takes precedence over the typed configuration.
The `raw_configuration` object should include `nrqlQueries` plus any display options.

**IMPORTANT: `nrqlQueries` uses `accountIds` (array) not `accountId` (scalar):**
`"nrqlQueries": [{"accountIds": [123456], "query": "SELECT ..."}]`
This is auto-populated from widget_query if omitted.

**Fixed Y-Axis Range (left axis):**
`{"yAxisLeft": {"min": 0, "max": 500, "zero": false}}`

**Dual Y-Axis (second axis on right):**
IMPORTANT: dual y-axis requires the COMPLETE rawConfiguration (not just yAxisRight).
NR automatically appends an aggregation suffix to series names: percentile() → " (99%)", average() → no suffix.
The alias in the query should NOT include the suffix — NR adds it. Use the rendered name in series[].name.
Example — query alias is 'My Series', NR renders it as 'My Series (99%)' for percentile():
```json
{
  "nrqlQueries": [{"accountIds": [123456], "query": "SELECT count(*) AS 'Left', percentile(duration, 99) AS 'My Series' FROM ... TIMESERIES"}],
  "chartStyles": {"lineInterpolation": "linear"},
  "facet": {"showOtherSeries": false},
  "legend": {"enabled": true},
  "markers": {"displayedTypes": {"criticalViolations": false, "deployments": true, "relatedDeployments": true, "warningViolations": false}},
  "platformOptions": {"ignoreTimeRange": false},
  "thresholds": {"isLabelVisible": true},
  "yAxisLeft": {"zero": true},
  "yAxisRight": {"zero": true, "series": [{"name": "My Series (99%)"}]}
}
```

**Hide Legend:**
`{"legend": {"enabled": false}}`

**Facet - show/hide Other series:**
`{"facet": {"showOtherSeries": true}}`

**Ignore dashboard time picker:**
`{"platformOptions": {"ignoreTimeRange": true}}`

**Threshold label visibility (shows/hides threshold labels on chart):**
`{"thresholds": {"isLabelVisible": true}}`

**Threshold bands on line/area charts** (a shaded band from `from` to `to`; severity critical, warning or success):
`{"thresholds": {"isLabelVisible": true, "thresholds": [{"name": "Timeout (500 ms)", "from": 490, "to": 520, "severity": "critical"}]}}`

**Threshold colouring on billboards:** `thresholds` colours every value in the widget; `seriesOverrides` colours
only the value whose alias matches `seriesName` (severity as the editor saves it, e.g. `success` or `critical`; `to` is optional):
`{"thresholdsWithSeriesOverrides": {"thresholds": [], "seriesOverrides": [{"seriesName": "Failed calls", "from": 1, "severity": "critical"}]}}`
The older `{"thresholds": [{"alertSeverity": ..., "value": ...}]}` form applies to every value, not one.

**Several queries in one billboard:** list them in `nrqlQueries` (they may mix event types, e.g. Metric, Transaction
and Log); each query's aliased values become tiles in order.

**Chart line style:**
`{"chartStyles": {"lineInterpolation": "linear"}}` (or "step", "smooth")

**Deployment markers:**
`{"markers": {"displayedTypes": {"deployments": true, "relatedDeployments": true, "criticalViolations": false, "warningViolations": false}}}`

**Combined example (fixed range + no legend):**
```json
{
  "nrqlQueries": [{"accountIds": [123456], "query": "SELECT count(*) FROM Log TIMESERIES"}],
  "yAxisLeft": {"min": 0, "max": 1000, "zero": true},
  "legend": {"enabled": false}
}
```
Note: logarithmic scale is not supported by New Relic for line/area charts.

**Choosing `widget_type`:** `bar` draws one horizontal bar per FACET value, or one per selected value when there
is no FACET (e.g. `SELECT ... AS 'Checkout', ... AS 'Search'`), sorted by size. It ignores TIMESERIES (a timeseries query
renders as one bar); for values over time use `stacked-bar` (columns per time bucket) or `line`/`area`.
Other types: `billboard`, `table`, `pie`, `histogram`, `heatmap`, `bullet`, `funnel`, `json`, and `markdown`
(text only: pass `text`, no query)."""


_WORKFLOW_PREDICATE_OPERATORS = [
    "EQUAL",
    "DOES_NOT_EQUAL",
    "EXACTLY_MATCHES",
    "DOES_NOT_EXACTLY_MATCH",
    "CONTAINS",
    "DOES_NOT_CONTAIN",
    "STARTS_WITH",
    "ENDS_WITH",
    "IS",
    "IS_NOT",
    "GREATER_THAN",
    "GREATER_OR_EQUAL",
    "LESS_THAN",
    "LESS_OR_EQUAL",
]

_WORKFLOW_PREDICATE_OPERATOR_SCHEMA: dict[str, Any] = {
    "type": "string",
    "description": "Use EXACTLY_MATCHES for id lists such as labels.policyIds; EQUAL is accepted there but never matches",
    "enum": _WORKFLOW_PREDICATE_OPERATORS,
}

_AGGREGATION_SCHEMA: dict[str, Any] = {
    "aggregation_method": {
        "type": "string",
        "description": (
            "EVENT_FLOW (default for steady data) closes a window once data arrives aggregation_delay seconds "
            "past it. EVENT_TIMER (sparse data) closes it aggregation_timer seconds after its last data point."
        ),
        "enum": ["EVENT_FLOW", "EVENT_TIMER"],
    },
    "aggregation_delay": {
        "type": "integer",
        "description": "EVENT_FLOW delay in seconds (default 120)",
        "minimum": 0,
        "maximum": 1200,
    },
    "aggregation_timer": {
        "type": "integer",
        "description": "EVENT_TIMER timer in seconds",
        "minimum": 5,
        "maximum": 1200,
    },
}

_CONDITION_SETTINGS_SCHEMA: dict[str, Any] = {
    "runbook_url": {"type": "string", "description": "Runbook URL shown on incidents"},
    "title_template": {"type": "string", "description": "Handlebars template for incident titles"},
    "violation_time_limit_seconds": {
        "type": "integer",
        "description": "Force-close incidents open this long (300-2592000)",
        "minimum": 300,
        "maximum": 2592000,
    },
    "fill_option": {
        "type": "string",
        "description": "How gaps in the signal are filled (STATIC uses fill_value)",
        "enum": ["NONE", "LAST_VALUE", "STATIC"],
    },
    "fill_value": {"type": "number", "description": "Value for fill_option STATIC"},
    "slide_by": {
        "type": "integer",
        "description": "Sliding window step in seconds; a factor of aggregation_window and smaller than it",
    },
    "evaluation_delay": {
        "type": "integer",
        "description": "Seconds to wait before a new signal starts evaluating (0-7200)",
        "minimum": 0,
        "maximum": 7200,
    },
    "expiration_duration": {
        "type": "integer",
        "description": "Seconds without data before the signal counts as lost (30-172800)",
        "minimum": 30,
        "maximum": 172800,
    },
    "open_violation_on_expiration": {"type": "boolean", "description": "Open an incident when the signal is lost"},
    "close_violations_on_expiration": {
        "type": "boolean",
        "description": "Close open incidents when the signal is lost",
    },
    "ignore_on_expected_termination": {
        "type": "boolean",
        "description": "Do not treat an expected termination (e.g. a host shut down cleanly) as signal loss",
    },
}

_BASELINE_DIRECTION_SCHEMA: dict[str, Any] = {
    "type": "string",
    "description": "BASELINE only: which deviations open an incident",
    "enum": ["LOWER_ONLY", "UPPER_ONLY", "UPPER_AND_LOWER"],
}

_SIGNAL_SEASONALITY_SCHEMA: dict[str, Any] = {
    "type": "string",
    "description": "BASELINE only: seasonality the baseline models (default: New Relic picks)",
    "enum": ["NEW_RELIC_CALCULATION", "HOURLY", "DAILY", "WEEKLY", "NONE"],
}

_MUTING_RULE_CONDITIONS_SCHEMA: dict[str, Any] = {
    "type": "array",
    "description": "Conditions that define which alerts to mute",
    "items": {
        "type": "object",
        "properties": {
            "attribute": {
                "type": "string",
                "description": (
                    "Incident attribute: accountId, conditionId, conditionName, conditionRunbookUrl, conditionType, "
                    "entity.guid, nrqlEventType, nrqlQuery, policyId, policyName, product, targetName or tags.<NAME>"
                ),
            },
            "operator": {
                "type": "string",
                "description": "Comparison operator",
                "enum": [
                    "EQUALS",
                    "NOT_EQUALS",
                    "IN",
                    "NOT_IN",
                    "CONTAINS",
                    "NOT_CONTAINS",
                    "ENDS_WITH",
                    "NOT_ENDS_WITH",
                    "STARTS_WITH",
                    "NOT_STARTS_WITH",
                    "IS_BLANK",
                    "IS_NOT_BLANK",
                    "ANY",
                ],
            },
            "values": {
                "type": "array",
                "description": "Values to match against",
                "items": {"type": "string"},
            },
        },
        "required": ["attribute", "operator", "values"],
    },
}

_MUTING_RULE_ACTION_ON_WINDOW_ENDED_SCHEMA: dict[str, Any] = {
    "type": "string",
    "description": (
        "What happens to issues muted by this rule when its window ends or it is disabled: "
        "CLOSE_ISSUES_ON_INACTIVE closes them so a re-opened issue notifies; DO_NOTHING leaves them unnotified"
    ),
    "enum": ["CLOSE_ISSUES_ON_INACTIVE", "DO_NOTHING"],
}

_MUTING_RULE_SCHEDULE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": "Schedule for recurring muting (optional). startTime/endTime format: ISO 8601 (e.g. 2026-04-01T03:00:00)",
    "properties": {
        "startTime": {"type": "string", "description": "Start time (ISO 8601)"},
        "endTime": {"type": "string", "description": "End time (ISO 8601)"},
        "timeZone": {"type": "string", "description": "Time zone (e.g. America/New_York)"},
        "repeat": {
            "type": "string",
            "description": "Recurrence (DAILY, WEEKLY, MONTHLY)",
            "enum": ["DAILY", "WEEKLY", "MONTHLY"],
        },
        "endRepeat": {
            "type": "string",
            "description": "When to stop repeating (ISO 8601, optional; or use repeatCount)",
        },
        "repeatCount": {"type": "integer", "description": "How many times to repeat (optional; or use endRepeat)"},
        "weeklyRepeatDays": {
            "type": "array",
            "description": "Days for WEEKLY repeat",
            "items": {
                "type": "string",
                "enum": [
                    "MONDAY",
                    "TUESDAY",
                    "WEDNESDAY",
                    "THURSDAY",
                    "FRIDAY",
                    "SATURDAY",
                    "SUNDAY",
                ],
            },
        },
    },
}


def _hours_property(default: int) -> dict[str, Any]:
    return {
        "type": "integer",
        "description": f"Number of hours to look back (default: {default})",
        "default": default,
    }


_SERVICE_LEVEL_EVENT_QUERY_SCHEMA = {
    "type": "object",
    "properties": {
        "from": {"type": "string", "description": "Source event type (e.g. Metric, Transaction, Span)"},
        "where": {"type": "string", "description": "NRQL WHERE clause filtering the events (optional)"},
        "select": {
            "type": "object",
            "description": (
                "Aggregation function (optional, defaults to COUNT). For OTEL distribution metrics "
                "use GET_FIELD (sums actual request counts) or GET_CDF_COUNT with threshold "
                "(counts requests at or below the threshold); COUNT counts data points, not requests."
            ),
            "properties": {
                "attribute": {"type": "string", "description": "Attribute to aggregate"},
                "function": {"type": "string", "enum": ["COUNT", "SUM", "GET_FIELD", "GET_CDF_COUNT"]},
                "threshold": {"type": "number", "description": "Threshold for GET_CDF_COUNT"},
            },
            "required": ["attribute", "function"],
        },
    },
    "required": ["from"],
}

_SERVICE_LEVEL_EVENTS_SCHEMA = {
    "type": "object",
    "description": "SLI event queries. Provide validEvents plus either goodEvents or badEvents.",
    "properties": {
        "validEvents": _SERVICE_LEVEL_EVENT_QUERY_SCHEMA,
        "goodEvents": _SERVICE_LEVEL_EVENT_QUERY_SCHEMA,
        "badEvents": _SERVICE_LEVEL_EVENT_QUERY_SCHEMA,
    },
    "required": ["validEvents"],
}

_SERVICE_LEVEL_OBJECTIVES_SCHEMA = {
    "type": "array",
    "description": "SLO objectives, e.g. [{target: 99.9, timeWindow: {rolling: {count: 28, unit: DAY}}}]",
    "items": {
        "type": "object",
        "properties": {
            "target": {"type": "number", "description": "Target percentage (e.g. 99.9)"},
            "timeWindow": {
                "type": "object",
                "properties": {
                    "rolling": {
                        "type": "object",
                        "properties": {
                            "count": {"type": "integer", "description": "Window length (1, 7, or 28)"},
                            "unit": {"type": "string", "enum": ["DAY"]},
                        },
                        "required": ["count", "unit"],
                    },
                },
                "required": ["rolling"],
            },
        },
        "required": ["target", "timeWindow"],
    },
}


def get_monitoring_tools() -> list[Tool]:
    """Get monitoring and performance tools"""
    return [
        Tool(
            name="query_nrql",
            description=(
                "Execute a NRQL query against New Relic. "
                "Common event types: Transaction, TransactionError, Span, Log, Metric, "
                "SyntheticCheck, PageView, MobileSession; SHOW EVENT TYPES lists the rest, and "
                "SELECT keyset() FROM X lists an event type's attributes. "
                "Attribute names and aliases containing an NRQL keyword need backticks (`url.full`, `jvm.memory.limit`). "
                "Tips: Use SINCE X hours/days ago for time ranges (e.g. SINCE 3 hours ago). "
                "For high-volume apps, use shorter time windows (1-3 hours) to avoid query timeouts. "
                "Use TIMESERIES for trend data over time (max 366 buckets). Use FACET for grouping results. "
                "Prefer uniqueCount() over uniques() for high-cardinality attributes. "
                "Use LIMIT to cap result rows (default is 10 for FACET queries). "
                "Time range formats: SINCE 1 hour ago, SINCE '2024-01-15 00:00:00', SINCE timestamp."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "NRQL query to execute"},
                    "timeout": {
                        "type": "integer",
                        "description": "Seconds NRDB may run the query before failing with a timeout (default 60)",
                        "default": 60,
                        "minimum": 5,
                        "maximum": 120,
                    },
                    "account_id": {
                        "type": "string",
                        "description": "New Relic account ID (optional, uses default if not provided)",
                    },
                },
                "required": ["query"],
            },
        ),
        Tool(
            name="nerdgraph_query",
            description=(
                "Run any NerdGraph (New Relic GraphQL) document and return its data. Use it only when no other tool "
                "covers the need, e.g. editing synthetic monitors, compound alert conditions or drop rules. Explore "
                'the schema with introspection: { __type(name: "RootMutationType") { fields { name } } }. '
                "Mutations change live New Relic configuration and may be disabled."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "GraphQL query or mutation document"},
                    "variables": {"type": "object", "description": "GraphQL variables (optional)"},
                },
                "required": ["query"],
            },
        ),
        Tool(
            name="get_app_performance",
            description=(
                "Get performance metrics for a specific application. Reads OpenTelemetry HTTP server metrics "
                "(unsampled) when the name is an OTel service.name, otherwise APM transactions."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "app_name": {"type": "string", "description": "APM appName or OpenTelemetry service.name"},
                    "hours": _hours_property(1),
                },
                "required": ["app_name"],
            },
        ),
        Tool(
            name="get_app_errors",
            description=(
                "Get error metrics for a specific application. Reads OpenTelemetry HTTP server metrics "
                "(unsampled) when the name is an OTel service.name, otherwise APM transactions."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "app_name": {"type": "string", "description": "APM appName or OpenTelemetry service.name"},
                    "hours": _hours_property(1),
                },
                "required": ["app_name"],
            },
        ),
        Tool(
            name="get_incidents",
            description=(
                "List alert incidents (NrAiIncident) opened or closed in the window, one row per incident, most "
                "recent first (up to 50), with condition, policy, muted state and close cause"
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "app_name": {
                        "type": "string",
                        "description": (
                            "Entity name to scope incidents to (optional, gets all incidents if not provided)"
                        ),
                    },
                    "hours": _hours_property(24),
                },
            },
        ),
        Tool(
            name="get_infrastructure_hosts",
            description="Get infrastructure hosts and their metrics",
            input_schema={
                "type": "object",
                "properties": {"hours": _hours_property(1)},
            },
        ),
        Tool(
            name="get_alert_violations",
            description=(
                "List incidents that are still open, among those opened or updated in the window "
                "(the open subset of get_incidents)"
            ),
            input_schema={
                "type": "object",
                "properties": {"hours": _hours_property(24)},
            },
        ),
        Tool(
            name="get_alert_notifications",
            description=(
                "List workflow notification attempts (NrAiNotification): which issue notified which destination, "
                "through which workflow, and whether delivery succeeded. Use failed_only to find delivery failures."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "hours": _hours_property(24),
                    "workflow_name": {"type": "string", "description": "Exact workflow name (optional)"},
                    "failed_only": {
                        "type": "boolean",
                        "description": "Only attempts whose status is not SUCCESS (optional)",
                        "default": False,
                    },
                },
            },
        ),
        Tool(
            name="get_deployments",
            description="List deployment markers and change tracking events, most recent first (up to 50)",
            input_schema={
                "type": "object",
                "properties": {
                    "app_name": {
                        "type": "string",
                        "description": "Name of the application (optional, gets all deployments if not provided)",
                    },
                    "hours": {
                        "type": "integer",
                        "description": "Number of hours to look back (default: 168 = 1 week)",
                        "default": 168,
                    },
                },
            },
        ),
        Tool(
            name="create_deployment",
            description=(
                "Record a deployment of an entity in New Relic change tracking, so it shows as a marker on charts. "
                "It cannot be deleted afterwards. Use entity_search to find the entity GUID."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "entity_guid": {"type": "string", "description": "GUID of the entity that was deployed"},
                    "version": {"type": "string", "description": "Deployed version, e.g. v1.2.3"},
                    "deployment_type": {
                        "type": "string",
                        "enum": ["BASIC", "BLUE_GREEN", "CANARY", "ROLLING", "SHADOW"],
                        "default": "BASIC",
                    },
                    "commit": {"type": "string", "description": "Commit SHA (optional)"},
                    "changelog": {"type": "string", "description": "Changelog text or URL (optional)"},
                    "deep_link": {"type": "string", "description": "URL of the system that deployed it (optional)"},
                    "description": {"type": "string", "description": "What was deployed (optional)"},
                    "user": {"type": "string", "description": "Who or what deployed it (optional)"},
                    "group_id": {"type": "string", "description": "Groups related changes across entities (optional)"},
                },
                "required": ["entity_guid", "version"],
            },
        ),
    ]


def get_dashboard_tools() -> list[Tool]:
    """Get dashboard management tools"""
    return [
        Tool(
            name="get_dashboards",
            description="Get New Relic dashboards (max 200 due to API limits). Use search parameter to find specific dashboards efficiently.",
            input_schema={
                "type": "object",
                "properties": {
                    "search": {
                        "type": "string",
                        "description": "Search term to filter dashboards by name (case-insensitive). Recommended for large accounts.",
                    },
                    "guid": {"type": "string", "description": "Specific dashboard GUID to retrieve"},
                    "limit": {
                        "type": "integer",
                        "description": "Number of dashboards to retrieve (default: 200, API max: 200)",
                        "default": 200,
                        "maximum": 200,
                    },
                },
            },
        ),
        Tool(
            name="create_dashboard",
            description="Create a new New Relic dashboard",
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the dashboard"},
                    "description": {"type": "string", "description": "Description of the dashboard (optional)"},
                    "permissions": {**_PERMISSIONS_PROPERTY, "default": "PUBLIC_READ_WRITE"},
                },
                "required": ["name"],
            },
        ),
        Tool(
            name="update_dashboard",
            description=(
                "Change a dashboard's name, description, permissions and/or template variables by GUID. "
                "Pages, widgets and anything not passed are preserved, and existing variables are kept unless "
                "`variables` is given. Widgets reference a variable as `{{name}}` in NRQL, e.g. "
                "`WHERE appName = {{app}}`."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "guid": {"type": "string", "description": "GUID of the dashboard to update"},
                    "name": {"type": "string", "description": "New dashboard name (optional)"},
                    "description": {"type": "string", "description": "New dashboard description (optional)"},
                    "permissions": _PERMISSIONS_PROPERTY,
                    "variables": {
                        "type": "array",
                        "description": (
                            "Replaces ALL template variables (pass [] to remove them). Each item is a NerdGraph "
                            "DashboardVariableInput. Dropdown of fixed values: "
                            '{"name": "app", "title": "Environment", "type": "ENUM", "replacementStrategy": "STRING", '
                            '"items": [{"title": "prod", "value": "my-app_prod"}], '
                            '"defaultValues": [{"value": {"string": "my-app_prod"}}]}. '
                            'Values from a query: "type": "NRQL", "nrqlQuery": {"accountIds": [123], '
                            '"query": "SELECT uniques(appName) FROM Transaction"}. Free text: "type": "STRING". '
                            "replacementStrategy STRING quotes the value, IDENTIFIER backtick-quotes it, NUMBER "
                            "inserts it bare."
                        ),
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "title": {"type": "string"},
                                "type": {"type": "string", "enum": ["ENUM", "NRQL", "STRING"]},
                                "isMultiSelection": {"type": "boolean"},
                                "replacementStrategy": {
                                    "type": "string",
                                    "enum": ["DEFAULT", "IDENTIFIER", "NUMBER", "STRING"],
                                },
                                "items": {"type": "array", "items": {"type": "object"}},
                                "defaultValues": {"type": "array", "items": {"type": "object"}},
                                "nrqlQuery": {"type": "object"},
                                "options": {"type": "object"},
                            },
                            "required": ["name", "type"],
                        },
                    },
                },
                "required": ["guid"],
            },
        ),
        Tool(
            name="add_widget_to_dashboard",
            description=f"""Add a widget to an existing dashboard (requires dashboard GUID and widget configuration).

{_RAW_CONFIG_DOCS}

**Placement (`layout`):** dashboards use a 12-column grid (column is 1-based; height 1 ≈ one billboard row, charts are usually 3).
Without `layout`, New Relic auto-places the widget full-size at the bottom — fine for one-offs, wrong for designed
dashboards. Compact KPI billboard: `{{"column": 1, "row": 1, "width": 2, "height": 2}}`; chart in a 3-across row:
`{{"column": 5, "row": 4, "width": 4, "height": 3}}`.""",
            input_schema={
                "type": "object",
                "properties": {
                    "dashboard_guid": {"type": "string", "description": "GUID of the dashboard to add widget to"},
                    "page_guid": {
                        "type": "string",
                        "description": "Page to add the widget to (optional; defaults to the first page)",
                    },
                    "widget_title": {"type": "string", "description": "Title for the widget"},
                    "widget_query": {
                        "type": "string",
                        "description": "NRQL query for the widget (required for every type except markdown)",
                    },
                    "widget_type": {
                        "type": "string",
                        "description": (
                            "Visualization: line, area, stacked-bar, bar, billboard, table, pie, histogram, heatmap, "
                            "bullet, funnel, json, or markdown. See 'Choosing widget_type' above."
                        ),
                        "default": "line",
                    },
                    "text": {
                        "type": "string",
                        "description": "Markdown body for a markdown widget (headings, lists, links, tables)",
                    },
                    **_WIDGET_LINK_PROPERTIES,
                    "raw_configuration": _RAW_CONFIGURATION_PROPERTY,
                    "layout": {
                        **_WIDGET_LAYOUT_SCHEMA,
                        "description": (
                            "Widget placement on the dashboard's 12-column grid. "
                            "Omit to let New Relic auto-place (full-size, bottom of page)."
                        ),
                    },
                },
                "required": ["dashboard_guid", "widget_title"],
            },
        ),
        Tool(
            name="get_dashboard_widgets",
            description=(
                "Get all widgets from a dashboard with their IDs, page GUIDs, types, layouts, links, queries and "
                "rawConfiguration, plus the dashboard's permissions and variables"
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "dashboard_guid": {"type": "string", "description": "Dashboard GUID to get widgets from"}
                },
                "required": ["dashboard_guid"],
            },
        ),
        Tool(
            name="update_widget",
            description="""Update an existing widget on a dashboard.

Use the optional `raw_configuration` parameter to control advanced chart display settings. When provided,
it is sent as `rawConfiguration` to NerdGraph and takes precedence over the typed configuration.
See the add_widget_to_dashboard description for the full rawConfiguration reference.

Update-specific notes:
- Every omitted field keeps its current value: title, layout, visualization and rawConfiguration.
- `widget_query` alone swaps the widget's queries and keeps its other display settings (thresholds, axes).
- `raw_configuration` replaces the whole rawConfiguration, so include every setting you want to keep.""",
            input_schema={
                "type": "object",
                "properties": {
                    "page_guid": {"type": "string", "description": "Page GUID where the widget is located"},
                    "widget_id": {"type": "string", "description": "Widget ID to update"},
                    "widget_title": {"type": "string", "description": "New title for the widget"},
                    "widget_query": {"type": "string", "description": "New NRQL query for the widget"},
                    "widget_type": {
                        "type": "string",
                        "description": (
                            "New widget type (line, area, stacked-bar, bar, billboard, table, markdown, etc.). "
                            "Omit to keep the widget's current visualization."
                        ),
                    },
                    "text": {"type": "string", "description": "New markdown body (markdown widgets)"},
                    **_WIDGET_LINK_PROPERTIES,
                    "raw_configuration": _RAW_CONFIGURATION_PROPERTY,
                    "layout": {
                        **_WIDGET_LAYOUT_SCHEMA,
                        "description": (
                            "New widget placement on the dashboard's 12-column grid. "
                            "Omit to keep the widget's current position and size."
                        ),
                    },
                },
                "required": ["page_guid", "widget_id"],
            },
        ),
        Tool(
            name="delete_widget",
            description="Delete a widget from a dashboard",
            input_schema={
                "type": "object",
                "properties": {
                    "page_guid": {"type": "string", "description": "Page GUID where the widget is located"},
                    "widget_id": {"type": "string", "description": "Widget ID to delete"},
                },
                "required": ["page_guid", "widget_id"],
            },
        ),
        Tool(
            name="delete_dashboard",
            description="Delete a dashboard by GUID",
            input_schema={
                "type": "object",
                "properties": {
                    "dashboard_guid": {"type": "string", "description": "GUID of the dashboard to delete"},
                },
                "required": ["dashboard_guid"],
            },
        ),
        Tool(
            name="undelete_dashboard",
            description="Restore a dashboard deleted with delete_dashboard, by its GUID",
            input_schema={
                "type": "object",
                "properties": {
                    "dashboard_guid": {"type": "string", "description": "GUID of the deleted dashboard"},
                },
                "required": ["dashboard_guid"],
            },
        ),
        Tool(
            name="add_dashboard_page",
            description=(
                "Append an empty page (tab) to a dashboard and return its page GUID; pass that GUID as "
                "`page_guid` to add_widget_to_dashboard to put widgets on it."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "dashboard_guid": {"type": "string", "description": "GUID of the dashboard"},
                    "name": {"type": "string", "description": "Name of the new page"},
                    "description": {"type": "string", "description": "Page description (optional)"},
                },
                "required": ["dashboard_guid", "name"],
            },
        ),
        Tool(
            name="export_dashboard",
            description=(
                "Export a dashboard's full definition (name, description, permissions, variables, every page and "
                "widget with layout and rawConfiguration) as NerdGraph DashboardInput JSON. Use it as a backup "
                "before risky edits, or edit it and pass it to replace_dashboard."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "dashboard_guid": {"type": "string", "description": "GUID of the dashboard to export"},
                },
                "required": ["dashboard_guid"],
            },
        ),
        Tool(
            name="replace_dashboard",
            description=(
                "Replace a dashboard's whole definition with DashboardInput JSON, typically an edited "
                "export_dashboard result. Anything not in the JSON is removed: pages, widgets and variables. "
                "Keep page `guid` and widget `id` values to update in place instead of recreating."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "dashboard_guid": {"type": "string", "description": "GUID of the dashboard to replace"},
                    "dashboard": {
                        "type": "object",
                        "description": "DashboardInput: name, permissions, pages[] (with widgets[]), optional "
                        "description and variables[]",
                    },
                },
                "required": ["dashboard_guid", "dashboard"],
            },
        ),
        Tool(
            name="create_dashboard_snapshot_url",
            description=(
                "Create a PUBLIC static image (PNG or PDF) of one dashboard page and return its URL. Anyone with "
                "the link can view it without logging in, so only snapshot data that is fine to share. Takes the "
                "page GUID from get_dashboard_widgets, not the dashboard GUID."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "page_guid": {"type": "string", "description": "GUID of the dashboard page"},
                    "format": {"type": "string", "enum": ["PNG", "PDF"], "default": "PNG"},
                    "variables": {
                        "type": "object",
                        "description": 'Template variable values to render with, e.g. {"env": ["my-app_prod"]}',
                        "additionalProperties": {"type": "array", "items": {"type": "string"}},
                    },
                },
                "required": ["page_guid"],
            },
        ),
    ]


def get_alert_tools() -> list[Tool]:
    """Get alert management tools"""
    return [
        Tool(
            name="create_alert_policy",
            description="Create a new alert policy",
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the alert policy"},
                    "incident_preference": {
                        "type": "string",
                        "description": "How incidents are created (PER_POLICY, PER_CONDITION, PER_CONDITION_AND_TARGET)",
                        "default": "PER_POLICY",
                        "enum": ["PER_POLICY", "PER_CONDITION", "PER_CONDITION_AND_TARGET"],
                    },
                },
                "required": ["name"],
            },
        ),
        Tool(
            name="create_nrql_condition",
            description="Create a NRQL alert condition: a STATIC threshold or a BASELINE anomaly condition",
            input_schema={
                "type": "object",
                "properties": {
                    "policy_id": {"type": "string", "description": "Alert policy ID to attach the condition to"},
                    "name": {"type": "string", "description": "Name of the alert condition"},
                    "description": {"type": "string", "description": "Description of the alert condition (optional)"},
                    "nrql_query": {"type": "string", "description": "NRQL query for the condition"},
                    "condition_type": {
                        "type": "string",
                        "description": (
                            "STATIC compares against a fixed threshold. BASELINE (anomaly) compares against a "
                            "learned baseline: threshold is standard deviations (1-1000), threshold_operator must be "
                            "ABOVE, threshold_duration is 120-86400 and baseline_direction is required."
                        ),
                        "default": "STATIC",
                        "enum": ["STATIC", "BASELINE"],
                    },
                    "baseline_direction": _BASELINE_DIRECTION_SCHEMA,
                    "signal_seasonality": _SIGNAL_SEASONALITY_SCHEMA,
                    "threshold": {
                        "type": "number",
                        "description": "Alert threshold value (BASELINE: standard deviations from the baseline)",
                    },
                    "threshold_operator": {
                        "type": "string",
                        "description": "How the query result is compared with the threshold",
                        "default": "ABOVE",
                        "enum": ["ABOVE", "ABOVE_OR_EQUALS", "BELOW", "BELOW_OR_EQUALS", "EQUALS", "NOT_EQUALS"],
                    },
                    "threshold_duration": {
                        "type": "integer",
                        "description": (
                            "Seconds the threshold must be breached, a multiple of aggregation_window "
                            "(STATIC 60-86400, BASELINE 120-86400)"
                        ),
                        "default": 300,
                        "minimum": 60,
                        "maximum": 86400,
                    },
                    "threshold_occurrences": {
                        "type": "string",
                        "description": (
                            "How often the threshold must be breached within threshold_duration. "
                            "ALL = breached for the entire window (sustained, filters transient blips); "
                            "AT_LEAST_ONCE = breached in any single aggregation window (fires on momentary spikes)."
                        ),
                        "default": "AT_LEAST_ONCE",
                        "enum": ["ALL", "AT_LEAST_ONCE"],
                    },
                    "priority": {
                        "type": "string",
                        "description": "Alert priority — NerdGraph accepts only CRITICAL or WARNING",
                        "default": "CRITICAL",
                        "enum": ["CRITICAL", "WARNING"],
                    },
                    "aggregation_window": {
                        "type": "integer",
                        "description": "Aggregation window in seconds (30 s to 6 h)",
                        "default": 60,
                        "minimum": 30,
                        "maximum": 21600,
                    },
                    **_AGGREGATION_SCHEMA,
                    "warning_threshold": {
                        "type": "number",
                        "description": (
                            "Adds a WARNING term with this threshold and the same operator, duration and occurrences"
                        ),
                    },
                    **_CONDITION_SETTINGS_SCHEMA,
                },
                "required": ["policy_id", "name", "nrql_query", "threshold"],
            },
        ),
        Tool(
            name="create_notification_destination",
            description="Create a notification destination (email, webhook, Slack, etc.)",
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the destination"},
                    "type": {
                        "type": "string",
                        "description": "Type of destination (EMAIL, WEBHOOK, SLACK, etc.)",
                        "enum": [
                            "EMAIL",
                            "EVENT_BRIDGE",
                            "JIRA",
                            "MICROSOFT_TEAMS",
                            "MOBILE_PUSH",
                            "PAGERDUTY_ACCOUNT_INTEGRATION",
                            "PAGERDUTY_SERVICE_INTEGRATION",
                            "SERVICE_NOW",
                            "SERVICE_NOW_APP",
                            "SLACK",
                            "SLACK_COLLABORATION",
                            "SLACK_LEGACY",
                            "WEBHOOK",
                            "WORKFLOW_AUTOMATION",
                        ],
                    },
                    "properties": {
                        "type": "object",
                        "description": "Destination-specific properties (e.g., email address, webhook URL)",
                        "additionalProperties": {"type": "string"},
                    },
                },
                "required": ["name", "type", "properties"],
            },
        ),
        Tool(
            name="create_notification_channel",
            description="Create a notification channel linked to a destination",
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the notification channel"},
                    "destination_id": {"type": "string", "description": "ID of the destination to link to"},
                    "product": {
                        "type": "string",
                        "description": "Product type (IINT for Applied Intelligence)",
                        "default": "IINT",
                    },
                    "type": {
                        "type": "string",
                        "description": "Channel type (EMAIL, WEBHOOK, SLACK, etc.)",
                        "enum": [
                            "EMAIL",
                            "EVENT_BRIDGE",
                            "JIRA_CLASSIC",
                            "JIRA_NEXTGEN",
                            "MICROSOFT_TEAMS",
                            "MOBILE_PUSH",
                            "PAGERDUTY_ACCOUNT_INTEGRATION",
                            "PAGERDUTY_SERVICE_INTEGRATION",
                            "SERVICENOW_EVENTS",
                            "SERVICENOW_INCIDENTS",
                            "SERVICE_NOW_APP",
                            "SLACK",
                            "SLACK_COLLABORATION",
                            "SLACK_LEGACY",
                            "WEBHOOK",
                            "WORKFLOW_AUTOMATION",
                        ],
                    },
                    "properties": {
                        "type": "object",
                        "description": "Channel-specific properties",
                        "additionalProperties": {"type": "string"},
                    },
                },
                "required": ["name", "destination_id", "type"],
            },
        ),
        Tool(
            name="create_workflow",
            description="Create a workflow to connect alert policies to notification channels",
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the workflow"},
                    "channel_ids": {
                        "type": "array",
                        "description": "List of notification channel IDs to send alerts to",
                        "items": {"type": "string"},
                    },
                    "filter_name": {
                        "type": "string",
                        "description": "Name for the issues filter (optional)",
                        "default": "Filter-name",
                    },
                    "filter_predicates": {
                        "type": "array",
                        "description": "Filter predicates to determine which alerts trigger this workflow",
                        "items": {
                            "type": "object",
                            "properties": {
                                "attribute": {"type": "string"},
                                "operator": _WORKFLOW_PREDICATE_OPERATOR_SCHEMA,
                                "values": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["attribute", "operator", "values"],
                        },
                    },
                    "enabled": {"type": "boolean", "description": "Whether the workflow is enabled", "default": True},
                    "muting_rules_handling": {
                        "type": "string",
                        "description": "Which issues notify when muting rules match them",
                        "default": "NOTIFY_ALL_ISSUES",
                        "enum": [
                            "NOTIFY_ALL_ISSUES",
                            "DONT_NOTIFY_FULLY_MUTED_ISSUES",
                            "DONT_NOTIFY_FULLY_OR_PARTIALLY_MUTED_ISSUES",
                        ],
                    },
                },
                "required": ["name", "channel_ids"],
            },
        ),
        Tool(
            name="update_alert_policy",
            description="Update an existing alert policy (name and/or incident preference)",
            input_schema={
                "type": "object",
                "properties": {
                    "policy_id": {"type": "string", "description": "ID of the alert policy to update"},
                    "name": {"type": "string", "description": "New name for the policy (optional)"},
                    "incident_preference": {
                        "type": "string",
                        "description": "New incident preference (optional)",
                        "enum": ["PER_POLICY", "PER_CONDITION", "PER_CONDITION_AND_TARGET"],
                    },
                },
                "required": ["policy_id"],
            },
        ),
        Tool(
            name="delete_alert_policy",
            description="Delete an alert policy by ID",
            input_schema={
                "type": "object",
                "properties": {
                    "policy_id": {"type": "string", "description": "ID of the alert policy to delete"},
                },
                "required": ["policy_id"],
            },
        ),
        Tool(
            name="update_nrql_condition",
            description=(
                "Update an existing NRQL alert condition; omitted fields keep their values. Threshold fields "
                "change the term for `priority` (default: the CRITICAL term, or the only term) and keep every "
                "other term. Passing a priority the condition has no term for adds one, which needs threshold."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "condition_id": {"type": "string", "description": "ID of the condition to update"},
                    "name": {"type": "string", "description": "New name (optional)"},
                    "description": {"type": "string", "description": "New description (optional)"},
                    "nrql_query": {"type": "string", "description": "New NRQL query (optional)"},
                    "enabled": {"type": "boolean", "description": "Enable or disable the condition (optional)"},
                    "threshold": {"type": "number", "description": "New threshold value (optional)"},
                    "threshold_operator": {
                        "type": "string",
                        "description": "New threshold operator (optional)",
                        "enum": ["ABOVE", "ABOVE_OR_EQUALS", "BELOW", "BELOW_OR_EQUALS", "EQUALS", "NOT_EQUALS"],
                    },
                    "threshold_duration": {
                        "type": "integer",
                        "description": "New threshold duration in seconds, a multiple of aggregation_window (optional)",
                        "minimum": 60,
                        "maximum": 86400,
                    },
                    "threshold_occurrences": {
                        "type": "string",
                        "description": (
                            "New threshold occurrences (optional). ALL = breached for the entire "
                            "threshold_duration (sustained, filters transient blips); AT_LEAST_ONCE = "
                            "breached in any single aggregation window (fires on momentary spikes)."
                        ),
                        "enum": ["ALL", "AT_LEAST_ONCE"],
                    },
                    "priority": {
                        "type": "string",
                        "description": "Which term the threshold fields change or add (CRITICAL or WARNING)",
                        "enum": ["CRITICAL", "WARNING"],
                    },
                    "aggregation_window": {
                        "type": "integer",
                        "description": "New aggregation window in seconds (30 s to 6 h, optional)",
                        "minimum": 30,
                        "maximum": 21600,
                    },
                    **_AGGREGATION_SCHEMA,
                    "baseline_direction": _BASELINE_DIRECTION_SCHEMA,
                    "signal_seasonality": _SIGNAL_SEASONALITY_SCHEMA,
                    **_CONDITION_SETTINGS_SCHEMA,
                },
                "required": ["condition_id"],
            },
        ),
        Tool(
            name="delete_nrql_condition",
            description="Delete a NRQL alert condition by ID",
            input_schema={
                "type": "object",
                "properties": {
                    "condition_id": {"type": "string", "description": "ID of the condition to delete"},
                },
                "required": ["condition_id"],
            },
        ),
        Tool(
            name="delete_notification_destination",
            description="Delete a notification destination by ID",
            input_schema={
                "type": "object",
                "properties": {
                    "destination_id": {"type": "string", "description": "ID of the destination to delete"},
                },
                "required": ["destination_id"],
            },
        ),
        Tool(
            name="delete_notification_channel",
            description="Delete a notification channel by ID",
            input_schema={
                "type": "object",
                "properties": {
                    "channel_id": {"type": "string", "description": "ID of the notification channel to delete"},
                },
                "required": ["channel_id"],
            },
        ),
        Tool(
            name="update_workflow",
            description=(
                "Update an existing workflow. Only the provided fields are changed. "
                "Use destination_configurations to replace the notification channels and "
                "issues_filter to replace the filter."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "workflow_id": {"type": "string", "description": "ID of the workflow to update"},
                    "name": {"type": "string", "description": "New name (optional)"},
                    "enabled": {"type": "boolean", "description": "Enable or disable the workflow (optional)"},
                    "destination_configurations": {
                        "type": "array",
                        "description": "New destination configurations as [{channelId}] (optional, replaces existing)",
                        "items": {
                            "type": "object",
                            "properties": {
                                "channelId": {"type": "string", "description": "Notification channel ID"},
                            },
                            "required": ["channelId"],
                        },
                    },
                    "issues_filter": {
                        "type": "object",
                        "description": "New issues filter as {name, type, predicates} (optional, replaces existing)",
                        "properties": {
                            "name": {"type": "string"},
                            "type": {"type": "string", "enum": ["FILTER", "VIEW"]},
                            "predicates": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "attribute": {"type": "string"},
                                        "operator": _WORKFLOW_PREDICATE_OPERATOR_SCHEMA,
                                        "values": {"type": "array", "items": {"type": "string"}},
                                    },
                                    "required": ["attribute", "operator", "values"],
                                },
                            },
                        },
                    },
                },
                "required": ["workflow_id"],
            },
        ),
        Tool(
            name="delete_workflow",
            description="Delete a workflow by ID",
            input_schema={
                "type": "object",
                "properties": {
                    "workflow_id": {"type": "string", "description": "ID of the workflow to delete"},
                    "delete_channels": {
                        "type": "boolean",
                        "description": "Also delete associated notification channels (default: false)",
                        "default": False,
                    },
                },
                "required": ["workflow_id"],
            },
        ),
        Tool(
            name="create_muting_rule",
            description=(
                "Create a muting rule to suppress alert notifications during scheduled windows. "
                "Use conditions to match specific policies, condition names, or entity attributes. "
                "Use schedule for recurring windows (DAILY, WEEKLY). "
                "Condition attributes: policyId, policyName, conditionId, conditionName, entity.guid, targetName, tags.<NAME>."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the muting rule"},
                    "description": {"type": "string", "description": "Description of the muting rule (optional)"},
                    "enabled": {
                        "type": "boolean",
                        "description": "Whether the rule is enabled (default: true)",
                        "default": True,
                    },
                    "condition_operator": {
                        "type": "string",
                        "description": "Logical operator for combining conditions (AND, OR)",
                        "default": "AND",
                        "enum": ["AND", "OR"],
                    },
                    "conditions": _MUTING_RULE_CONDITIONS_SCHEMA,
                    "schedule": _MUTING_RULE_SCHEDULE_SCHEMA,
                    "action_on_window_ended": _MUTING_RULE_ACTION_ON_WINDOW_ENDED_SCHEMA,
                },
                "required": ["name", "conditions"],
            },
        ),
        Tool(
            name="update_muting_rule",
            description=(
                "Update an existing muting rule. Only the provided fields are changed; "
                "condition and schedule shapes match create_muting_rule."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "rule_id": {"type": "string", "description": "ID of the muting rule to update"},
                    "name": {"type": "string", "description": "New name (optional)"},
                    "description": {"type": "string", "description": "New description (optional)"},
                    "enabled": {"type": "boolean", "description": "Enable or disable the rule (optional)"},
                    "condition_operator": {
                        "type": "string",
                        "description": "Logical operator for combining conditions (optional)",
                        "enum": ["AND", "OR"],
                    },
                    "conditions": {
                        **_MUTING_RULE_CONDITIONS_SCHEMA,
                        "description": "New conditions defining which alerts to mute (optional, replaces existing)",
                    },
                    "schedule": _MUTING_RULE_SCHEDULE_SCHEMA,
                    "action_on_window_ended": _MUTING_RULE_ACTION_ON_WINDOW_ENDED_SCHEMA,
                },
                "required": ["rule_id"],
            },
        ),
        Tool(
            name="list_muting_rules",
            description="List all muting rules in the account with their conditions and schedules",
            input_schema={"type": "object", "properties": {}},
        ),
        Tool(
            name="delete_muting_rule",
            description="Delete a muting rule by ID",
            input_schema={
                "type": "object",
                "properties": {
                    "rule_id": {"type": "string", "description": "ID of the muting rule to delete"},
                },
                "required": ["rule_id"],
            },
        ),
        Tool(
            name="list_alert_policies",
            description="List all alert policies in the account",
            input_schema={"type": "object", "properties": {}},
        ),
        Tool(
            name="list_alert_conditions",
            description="List alert conditions with optional filters by policy, name, or NRQL query",
            input_schema={
                "type": "object",
                "properties": {
                    "policy_id": {
                        "type": "string",
                        "description": "Policy ID to filter conditions (optional)",
                    },
                    "name": {
                        "type": "string",
                        "description": "Exact condition name to search for (optional)",
                    },
                    "name_like": {
                        "type": "string",
                        "description": "Conditions whose name contains this text (optional)",
                    },
                    "query": {
                        "type": "string",
                        "description": "Search conditions by NRQL query content (partial match, optional)",
                    },
                },
            },
        ),
        Tool(
            name="get_alert_condition",
            description=(
                "Get one NRQL alert condition by ID with its full configuration: type, terms, signal, "
                "loss-of-signal, baseline settings, runbook and title template"
            ),
            input_schema={
                "type": "object",
                "properties": {"condition_id": {"type": "string", "description": "ID of the condition"}},
                "required": ["condition_id"],
            },
        ),
        Tool(
            name="list_notification_destinations",
            description="List all notification destinations",
            input_schema={"type": "object", "properties": {}},
        ),
        Tool(
            name="list_notification_channels",
            description="List all notification channels",
            input_schema={"type": "object", "properties": {}},
        ),
        Tool(
            name="list_workflows",
            description="List alert workflows with their enabled state, issues filter and destinations",
            input_schema={
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Only workflows whose name contains this text, matched by NerdGraph nameLike (optional)",
                    },
                },
            },
        ),
    ]


def get_entity_tools() -> list[Tool]:
    """Get entity search, tagging, service level, and synthetic monitor tools"""
    return [
        Tool(
            name="entity_search",
            description=(
                "Search for New Relic entities (APM apps, hosts, synthetic monitors, browsers, etc.) "
                "by name, type, domain, or tags. Returns GUIDs, alert severity, and metadata. "
                "Use domain values: APM, INFRA, SYNTH, BROWSER, MOBILE, EXT. "
                "Use type values: APPLICATION, HOST, MONITOR, KEY_TRANSACTION, etc. "
                "Use minimal_output=true to reduce response size (omits tags and type-specific fields). "
                "Use limit to cap results (default 25, max 200)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Entity name to search for (partial match)"},
                    "entity_type": {
                        "type": "string",
                        "description": "Entity type filter (e.g. APPLICATION, HOST, MONITOR, KEY_TRANSACTION)",
                    },
                    "domain": {
                        "type": "string",
                        "description": "Domain filter: APM, INFRA, SYNTH, BROWSER, MOBILE, EXT",
                    },
                    "tags": {**_TAGS_ARRAY_SCHEMA, "description": "Tag filters as [{key, value}] pairs"},
                    "limit": {
                        "type": "integer",
                        "description": "Maximum entities to return (default 25, max 200)",
                        "default": 25,
                        "maximum": 200,
                    },
                    "minimal_output": {
                        "type": "boolean",
                        "description": "If true, return only name, GUID, domain, type, and alertSeverity (omit tags and type-specific fields) to reduce response size",
                        "default": False,
                    },
                },
            },
        ),
        Tool(
            name="decode_entity_guid",
            description=(
                "Decode a New Relic entity GUID (base64-encoded) to reveal its components: "
                "account ID, domain (APM, EXT, INFRA, etc.), entity type (APPLICATION, KEY_TRANSACTION, HOST, etc.), "
                "and domain ID. Useful for understanding what an entity GUID refers to without making an API call."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "guid": {"type": "string", "description": "The NR entity GUID to decode"},
                },
                "required": ["guid"],
            },
        ),
        Tool(
            name="get_entity",
            description=(
                "Look up a single New Relic entity by its GUID. Returns full details including "
                "name, type, domain, alert severity, account info, tags, permalink, and type-specific "
                "metadata (language for APM apps, monitor type for synthetics, host metrics for infra). "
                "Use entity_search to find GUIDs, or decode_entity_guid to inspect a GUID without an API call."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "guid": {"type": "string", "description": "Entity GUID to look up"},
                },
                "required": ["guid"],
            },
        ),
        Tool(
            name="get_entity_tags",
            description="Get all tags for a New Relic entity by its GUID. Use entity_search to find GUIDs.",
            input_schema={
                "type": "object",
                "properties": {
                    "guid": {"type": "string", "description": "Entity GUID"},
                },
                "required": ["guid"],
            },
        ),
        Tool(
            name="add_tags_to_entity",
            description="Add or update tags on a New Relic entity. Tags are key-value pairs.",
            input_schema={
                "type": "object",
                "properties": {
                    "guid": {"type": "string", "description": "Entity GUID"},
                    "tags": {**_TAGS_ARRAY_SCHEMA, "description": "Tags to add as [{key, value}] pairs"},
                },
                "required": ["guid", "tags"],
            },
        ),
        Tool(
            name="replace_tags_on_entity",
            description="Replace ALL tags on a New Relic entity (overwrites existing tags). Use add_tags_to_entity to append instead.",
            input_schema={
                "type": "object",
                "properties": {
                    "guid": {"type": "string", "description": "Entity GUID"},
                    "tags": {
                        **_TAGS_ARRAY_SCHEMA,
                        "description": "Tags to set as [{key, value}] pairs (replaces all existing tags)",
                    },
                },
                "required": ["guid", "tags"],
            },
        ),
        Tool(
            name="delete_tags_from_entity",
            description="Delete tag keys (and all their values) from a New Relic entity.",
            input_schema={
                "type": "object",
                "properties": {
                    "guid": {"type": "string", "description": "Entity GUID"},
                    "tag_keys": {
                        "type": "array",
                        "description": "Tag keys to delete",
                        "items": {"type": "string"},
                    },
                },
                "required": ["guid", "tag_keys"],
            },
        ),
        Tool(
            name="delete_tag_values",
            description="Delete specific tag key-value pairs from an entity (keeps the key if other values remain).",
            input_schema={
                "type": "object",
                "properties": {
                    "guid": {"type": "string", "description": "Entity GUID"},
                    "tag_values": {
                        **_TAGS_ARRAY_SCHEMA,
                        "description": "Tag key-value pairs to delete as [{key, value}]",
                    },
                },
                "required": ["guid", "tag_values"],
            },
        ),
        Tool(
            name="list_service_levels",
            description=(
                "List Service Level Indicators (SLIs/SLOs) for the account with last-hour compliance, "
                "indicator and target. Filter with name; use get_service_level for the full definition."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "account_id": _ACCOUNT_ID_PROPERTY,
                    "name": {
                        "type": "string",
                        "description": "Only SLIs whose name contains this text (case-insensitive)",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum SLIs to return (default 50)",
                        "default": 50,
                        "minimum": 1,
                        "maximum": 500,
                    },
                },
            },
        ),
        Tool(
            name="get_service_level",
            description=(
                "Get the full definitions (valid/good/bad event queries, SLI functions, "
                "objectives, time windows) of the Service Level Indicators attached to an entity. "
                "Accepts the GUID of the instrumented entity or of a SERVICE_LEVEL entity itself."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "guid": {"type": "string", "description": "Entity GUID"},
                },
                "required": ["guid"],
            },
        ),
        Tool(
            name="create_service_level",
            description=(
                "Create a Service Level Indicator on an entity. "
                "For SLIs over OTEL distribution metrics (FROM Metric), never use function COUNT "
                "(it counts pre-aggregated data points, not requests): use GET_FIELD for "
                "availability and GET_CDF_COUNT with a threshold for latency."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "entity_guid": {"type": "string", "description": "GUID of the entity to attach the SLI to"},
                    "name": {"type": "string", "description": "SLI name"},
                    "description": {"type": "string", "description": "SLI description (optional)"},
                    "events": _SERVICE_LEVEL_EVENTS_SCHEMA,
                    "objectives": _SERVICE_LEVEL_OBJECTIVES_SCHEMA,
                    "account_id": _ACCOUNT_ID_PROPERTY,
                },
                "required": ["entity_guid", "name", "events", "objectives"],
            },
        ),
        Tool(
            name="update_service_level",
            description=(
                "Update a Service Level Indicator (name, description, event queries, objectives) "
                "by its SERVICE_LEVEL entity GUID. Note: changing the SLI function on an existing "
                "SLI may not reset the engine's computation pipeline; if numbers stay wrong after "
                "an update, delete and recreate the SLI."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "guid": {"type": "string", "description": "SERVICE_LEVEL entity GUID"},
                    "name": {"type": "string", "description": "New SLI name (optional)"},
                    "description": {"type": "string", "description": "New SLI description (optional)"},
                    "events": _SERVICE_LEVEL_EVENTS_SCHEMA,
                    "objectives": _SERVICE_LEVEL_OBJECTIVES_SCHEMA,
                },
                "required": ["guid"],
            },
        ),
        Tool(
            name="delete_service_level",
            description=(
                "Delete a Service Level Indicator by its SERVICE_LEVEL entity GUID. "
                "Requires the events-to-metrics delete capability on the account."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "guid": {"type": "string", "description": "SERVICE_LEVEL entity GUID"},
                },
                "required": ["guid"],
            },
        ),
        Tool(
            name="list_synthetic_monitors",
            description=(
                "List all synthetic monitors with their current status, success rate, "
                "monitor type (simple, scripted browser, API test, etc.), check period, "
                "and location health."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "account_id": _ACCOUNT_ID_PROPERTY,
                },
            },
        ),
        Tool(
            name="get_synthetic_results",
            description=(
                "Get recent check results for a specific synthetic monitor. "
                "Shows pass/fail per location, duration, and error messages. "
                "Use list_synthetic_monitors to find monitor GUIDs."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "monitor_guid": {"type": "string", "description": "Synthetic monitor entity GUID"},
                    "hours": {
                        "type": "integer",
                        "description": "Hours to look back (default: 24)",
                        "default": 24,
                    },
                    "account_id": _ACCOUNT_ID_PROPERTY,
                },
                "required": ["monitor_guid"],
            },
        ),
    ]


def get_all_tools() -> list[Tool]:
    """Get all available tools"""
    return get_monitoring_tools() + get_dashboard_tools() + get_alert_tools() + get_entity_tools()
