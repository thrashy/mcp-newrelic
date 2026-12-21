# New Relic MCP Server

[![CI](https://github.com/thrashy/mcp-newrelic/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/thrashy/mcp-newrelic/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![mypy](https://img.shields.io/badge/type--checked-mypy-blue.svg)](https://mypy-lang.org/)

A comprehensive Model Context Protocol (MCP) server for New Relic monitoring, observability, and management operations.

## Features

### Core Monitoring & Observability
- **NRQL Query Execution**: Run custom New Relic Query Language queries, returned as compact JSON rows
- **Raw NerdGraph** (opt-in): Run any NerdGraph query or mutation that has no dedicated tool
- **Application Performance**: Real-time performance metrics (response time, throughput)
- **Error Monitoring**: Error rates, counts, and detailed error analysis
- **Infrastructure Monitoring**: Host metrics, CPU, memory, disk usage
- **Incident Management**: Recent incidents, violations, and alert status

### Dashboard Management
- **Dashboard Operations**: Create, read, update, and delete dashboards
- **Widget Management**: Add, update, and remove dashboard widgets with rawConfiguration support for dual y-axis, fixed y-axis ranges, legend control, and chart styles
- **Search & Discovery**: Find dashboards by name or GUID
- **Visualization Support**: Line charts, bar charts, pie charts, tables, billboards

### Entity Management
- **Entity Search**: Find any New Relic entity (APM apps, hosts, synthetic monitors, browsers) by name, type, domain, or tags
- **Entity Tagging**: Add, update, and delete tags on any entity
- **Service Levels**: List all SLIs/SLOs with compliance data and objectives
- **Synthetic Monitors**: List monitors with status, success rate, and location health; query recent check results

### Alert & Notification System
- **Alert Policies**: Create and manage alert policies with configurable incident preferences
- **NRQL Conditions**: Set up custom alert conditions with thresholds and triggers
- **Notification Destinations**: Configure email, Slack, webhook, PagerDuty integrations
- **Notification Channels**: Link destinations to specific notification preferences
- **Workflows**: Connect alert policies to notification channels with filtering

### Deployment Tracking
- **Deployment Markers**: List deployments and record new ones through change tracking
- **Release Correlation**: Correlate performance changes with deployments

## Installation

### Prerequisites
- **Python 3.11+** (recommended: use `uv` for fast dependency management)
- **New Relic User API Key** (not Ingest key)
- **New Relic Account ID**

### Quick Start
```bash
# Clone the repository
git clone <repository-url>
cd mcp-newrelic

# Install dependencies (using uv - recommended)
uv sync

# Or using pip
pip install -e .

# Configure your credentials (see Configuration section below)
```

## Setup

### Getting Your Credentials

1. **API Key**: Go to [New Relic API Keys](https://one.newrelic.com/api-keys) → Create User API Key
2. **Account ID**: Found in your New Relic URL: `https://one.newrelic.com/accounts/{ACCOUNT_ID}/...`
3. **Region**: Use "EU" if your account is on `one.eu.newrelic.com`, otherwise "US"

### MCP Client Integration

Add the server to your MCP client config. **You do not need to start the server manually** — your MCP client launches it automatically.

```json
{
  "mcpServers": {
    "newrelic": {
      "command": "uv",
      "args": ["run", "python", "/path/to/mcp-newrelic/server.py"],
      "env": {
        "NEW_RELIC_API_KEY": "your-api-key",
        "NEW_RELIC_ACCOUNT_ID": "your-account-id"
      }
    }
  }
}
```

Where this config lives depends on your client (e.g., `~/.claude.json` for Claude Code, `claude_desktop_config.json` for Claude Desktop, `.cursor/mcp.json` for Cursor, etc.). Replace `/path/to/mcp-newrelic/server.py` with the actual path to your clone.

Alternatively, use the `newrelic-mcp` console script instead of pointing at `server.py`:

```json
{
  "mcpServers": {
    "newrelic": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/mcp-newrelic", "newrelic-mcp"],
      "env": {
        "NEW_RELIC_API_KEY": "your-api-key",
        "NEW_RELIC_ACCOUNT_ID": "your-account-id"
      }
    }
  }
}
```

### Advanced Configuration

If you need to run the server manually (e.g., for development or debugging), it supports flexible configuration with clear precedence (highest to lowest):

#### 1. Command Line Arguments (Highest Priority)
```bash
uv run python server.py \
  --api-key "NRAK-your-api-key" \
  --account-id "your-account-id" \
  --region "US"
```

#### 2. JSON Configuration File
```bash
# Copy and edit the example config
cp newrelic-config.json.example config/newrelic-config.json

# Run with config file
uv run python server.py --config config/newrelic-config.json
```

Example `newrelic-config.json`:
```json
{
  "api_key": "NRAK-your-api-key",
  "account_id": "your-account-id",
  "region": "US",
  "timeout": 30
}
```

#### 3. Environment Variables (Lowest Priority)
```bash
export NEW_RELIC_API_KEY="NRAK-your-api-key"
export NEW_RELIC_ACCOUNT_ID="your-account-id"
export NEW_RELIC_REGION="US"  # US or EU
export NEW_RELIC_TIMEOUT="30"
```

### Keeping your API key out of config files

The `env` blocks above store your key in plaintext wherever your MCP client keeps its config
(`~/.claude.json`, `claude_desktop_config.json`, etc.). To keep it in an OS secret store instead,
have the client resolve it at launch:

```json
{
  "mcpServers": {
    "newrelic": {
      "command": "sh",
      "args": ["-c", "NEW_RELIC_API_KEY=$(security find-generic-password -w -s NEW_RELIC_API_KEY -a $USER) exec uv run --directory /path/to/mcp-newrelic newrelic-mcp"],
      "env": {
        "NEW_RELIC_ACCOUNT_ID": "your-account-id"
      }
    }
  }
}
```

Store the key once with:

```bash
security add-generic-password -s NEW_RELIC_API_KEY -a "$USER" -w "NRAK-your-api-key"
```

Substitute your platform's secret store for `security`: `secret-tool lookup key newrelic` (Linux),
`pass show newrelic/api-key`, `op read op://vault/newrelic/key` (1Password), or
`vault kv get -field=api_key secret/newrelic`. The command substitution happens inside `sh`, so the
key reaches the server's environment without ever appearing in its argv (and therefore not in `ps`).

On Windows, `sh` isn't available — use a PowerShell wrapper instead. This also doesn't apply to the
Docker setup below: the image has no secret-store client installed.

### Safety Controls

The server is **read-only by default**. Write tools (create/update/delete) are blocked unless you
opt in, and destructive tools (update/delete/replace, plus muting-rule creation) require a second
opt-in on top of writes. Calls are also pinned to the configured account unless overrides are enabled.
Arguments are checked against each tool's schema, and unknown or malformed ones are rejected by name.
Tools these settings block are left out of the tool list, and every listed tool carries MCP
`readOnlyHint`/`destructiveHint` annotations.

| Variable | CLI flag | Effect |
| --- | --- | --- |
| `NEW_RELIC_MCP_ENABLE_WRITES` | `--enable-writes` | Allow create/update/delete tools |
| `NEW_RELIC_MCP_ENABLE_DESTRUCTIVE` | `--enable-destructive` | Allow destructive tools (also needs writes) |
| `NEW_RELIC_MCP_ENABLE_NERDGRAPH` | `--enable-nerdgraph` | Allow `nerdgraph_query`; its mutations also need writes and destructive |
| `NEW_RELIC_MCP_ALLOW_ACCOUNT_OVERRIDE` | `--allow-account-override` | Allow a call's `account_id` to differ from the configured account |
| `NEW_RELIC_MCP_ALLOWED_TOOLS` | `--allowed-tools` | Comma-separated allowlist; only these tools are exposed |
| `NEW_RELIC_MCP_DISABLED_TOOLS` | `--disabled-tools` | Comma-separated denylist |

`nerdgraph_query` can name any account the API key can reach, and with writes and destructive enabled it can do
anything the key can, including what a tool on the denylist does. Leave it off unless you need it.

Enable writes only for trusted MCP clients. Booleans accept `true/false/1/0/yes/no/on/off`.

## Available Tools

### NRQL & Monitoring
- **`query_nrql`**: Execute custom NRQL queries, with an NRDB `timeout` of 5-120 s (default 60). Returns one compact JSON object per row
- **`nerdgraph_query`**: Run any NerdGraph document with optional variables. Off by default, see Safety Controls
- **`get_app_performance`**: Application performance metrics (avg/p95 response time, throughput). Takes an APM `appName` or an OpenTelemetry `service.name`; OTel services are read from the unsampled `http.server.request.duration` metric
- **`get_app_errors`**: Error metrics, counts, and error analysis. OTel services count 5xx or `error.type` requests
- **`get_incidents`**: One row per incident opened or closed in the window, with condition, policy, muted state and close cause
- **`get_infrastructure_hosts`**: Infrastructure host metrics (CPU, memory, disk)
- **`get_alert_violations`**: The incidents from that window that are still open
- **`get_alert_notifications`**: Workflow notification attempts and delivery failures (NrAiNotification)
- **`get_deployments`**: Deployment markers and change tracking events, saying when more than 50 exist
- **`create_deployment`**: Record a deployment on an entity through change tracking

### Dashboard Management
- **`get_dashboards`**: List and search dashboards with filtering
- **`get_dashboard_widgets`**: Retrieve all widgets from a dashboard with their page GUIDs, types, layouts, links and queries, plus the dashboard's permissions and variables
- **`create_dashboard`**: Create new dashboards for monitoring, optionally `PUBLIC_READ_ONLY` or `PRIVATE`
- **`update_dashboard`**: Rename a dashboard, update its description, and/or replace its template variables (dropdowns referenced as `{{name}}` in widget NRQL); pages, widgets and existing variables are preserved
- **`export_dashboard`**: Full dashboard definition (permissions, variables, every page and widget with layout and rawConfiguration) as DashboardInput JSON; use as a backup or edit and pass to `replace_dashboard`
- **`replace_dashboard`**: Replace the whole dashboard with DashboardInput JSON (destructive; anything not in the JSON is removed)
- **`add_dashboard_page`**: Append an empty page and return its GUID for `add_widget_to_dashboard`'s `page_guid`
- **`undelete_dashboard`**: Restore a dashboard removed with `delete_dashboard`
- **`create_dashboard_snapshot_url`**: Public PNG/PDF snapshot link of one page, optionally rendered with template variable values (anyone with the link can view it)
- **`delete_dashboard`**: Delete a dashboard by GUID
- **`add_widget_to_dashboard`**: Add NRQL chart widgets (any visualization, including `stacked-bar`) or markdown text widgets, to any page, with optional title links and facet-linked dashboards
- **`update_widget`**: Update existing dashboard widgets; every field you omit keeps its current value
- **`delete_widget`**: Remove widgets from dashboards

### Entity Management
- **`entity_search`**: Search for any entity by name, type (APPLICATION, HOST, MONITOR, KEY_TRANSACTION), or domain (APM, INFRA, SYNTH, BROWSER, EXT). With no filters it searches APM, EXT (OpenTelemetry services), INFRA, SYNTH and BROWSER. Supports `limit` (default 25, max 200) and `minimal_output` to reduce response size.
- **`get_entity`**: Look up a single entity by GUID with full details (name, type, account, tags, permalink, type-specific metadata)
- **`decode_entity_guid`**: Decode a base64-encoded entity GUID to reveal account ID, domain, entity type, and domain ID without an API call
- **`get_entity_tags`**: Get all tags for an entity by GUID
- **`add_tags_to_entity`**: Add or update key-value tags on an entity
- **`replace_tags_on_entity`**: Replace all tags on an entity (overwrites existing)
- **`delete_tags_from_entity`**: Remove tag keys from an entity
- **`delete_tag_values`**: Delete specific tag key-value pairs from an entity
- **`list_service_levels`**: List all SLIs/SLOs with compliance data and objectives
- **`get_service_level`**: Get full SLI definitions (event queries, objectives, time windows) for an entity
- **`create_service_level`**: Create a Service Level Indicator on an entity
- **`update_service_level`**: Update an SLI's name, description, event queries, or objectives
- **`delete_service_level`**: Delete an SLI by its SERVICE_LEVEL entity GUID
- **`list_synthetic_monitors`**: List all synthetic monitors with status, success rate, and location health
- **`get_synthetic_results`**: Get recent pass/fail check results per location for a specific monitor

### Alert & Notification Management
- **`create_alert_policy`**: Create alert policies with incident preferences
- **`update_alert_policy`**: Update an existing alert policy
- **`delete_alert_policy`**: Delete an alert policy by ID
- **`create_nrql_condition`**: Create NRQL-based alert conditions (event flow aggregation with a 120s delay by default; event timer optional)
- **`update_nrql_condition`**: Update an existing NRQL alert condition, including switching its aggregation method
- **`delete_nrql_condition`**: Delete a NRQL alert condition by ID
- **`create_notification_destination`**: Set up notification endpoints (email, Slack, webhook, PagerDuty)
- **`delete_notification_destination`**: Delete a notification destination by ID
- **`create_notification_channel`**: Create notification channels
- **`delete_notification_channel`**: Delete a notification channel by ID
- **`create_workflow`**: Connect alerts to notifications with filtering
- **`update_workflow`**: Update a workflow's name, enabled state, channels, or issues filter
- **`delete_workflow`**: Delete a workflow by ID
- **`create_muting_rule`**: Create a muting rule to suppress alert notifications during scheduled windows
- **`list_muting_rules`**: List all muting rules with their conditions and schedules
- **`update_muting_rule`**: Update a muting rule's name, conditions, schedule, or enabled state
- **`delete_muting_rule`**: Delete a muting rule by ID
- **`list_alert_policies`**: List all alert policies
- **`list_alert_conditions`**: List alert conditions with optional filters by policy, exact name, name substring, or NRQL query, showing type, terms, signal, loss-of-signal and baseline settings
- **`get_alert_condition`**: Get one NRQL alert condition by ID with its full configuration
- **`list_notification_destinations`**: List all notification destinations
- **`list_notification_channels`**: List all notification channels
- **`list_workflows`**: List alert workflows with their enabled state, issues filter and destinations, optionally filtered by name

## MCP Resources

Access structured data through these MCP resources:

- **`newrelic://applications`**: Complete list of monitored APM applications and OpenTelemetry services
- **`newrelic://incidents/recent`**: Recent incidents and alert summary
- **`newrelic://dashboards`**: Dashboard metadata (name, GUID, created date, URL)
- **`newrelic://alerts/policies`**: Alert policies and configurations
- **`newrelic://alerts/conditions`**: Alert conditions across all policies
- **`newrelic://alerts/workflows`**: Workflow configurations and notifications

## Architecture

### Design
- **Strategy Pattern**: Tool handlers using pluggable strategy implementations
- **Composition**: `NewRelicClient` composes specialized sub-clients (`monitoring`, `alerts`, `dashboards`, `entities`) instead of using multiple inheritance
- **Configuration**: Hierarchical config (CLI > file > env vars) with validation
- **Error Handling**: Typed `ApiError` dataclass for consistent error propagation
- **Pagination**: Cursor-based pagination for NerdGraph queries (entity search, dashboards, alert policies, conditions, notification destinations/channels, workflows, service levels, synthetic monitors)
- **Resilience**: Bounded retry with backoff on HTTP 429/502/503/504, honoring `Retry-After`

### Key Components
- **`NewRelicClient`**: Unified client composing all specialized sub-clients
- **`AlertsClient`**: Alert policies, conditions, and notification management
- **`DashboardsClient`**: Dashboard and widget operations
- **`EntitiesClient`**: Entity search, tagging, service levels, and synthetic monitors
- **`MonitoringClient`**: NRQL queries and performance monitoring
- **`ToolHandlers`**: Strategy-based dispatcher for MCP tool calls
- **`ResourceHandlers`**: MCP resource operations and data formatting

## Docker Support

### Build
```bash
docker build -t newrelic-mcp-server .
```

### MCP Client Integration (Recommended)
The server speaks MCP over stdio, so your MCP client should launch the container itself with
`docker run -i --rm` (interactive stdin, removed on exit):

```json
{
  "mcpServers": {
    "newrelic": {
      "command": "docker",
      "args": [
        "run", "-i", "--rm",
        "-e", "NEW_RELIC_API_KEY",
        "-e", "NEW_RELIC_ACCOUNT_ID",
        "newrelic-mcp-server"
      ],
      "env": {
        "NEW_RELIC_API_KEY": "your-api-key",
        "NEW_RELIC_ACCOUNT_ID": "your-account-id"
      }
    }
  }
}
```

A `docker-compose.yml` is included, but compose keeps an idle long-running container —
since MCP clients spawn the server on demand, prefer the `docker run -i --rm` client
config above. Compose is mainly useful for keeping a pre-built image and env wiring
around during development.

### Image Details
The Dockerfile is a single-stage build on `python:3.11-slim` that:
- installs locked dependencies with `uv sync --frozen` (dependency layer cached separately from source)
- copies the application source and installs the project
- runs as a non-root `mcp` user
- starts the stdio server via `uv run python server.py` (no ports exposed — communication is over stdin/stdout)

## Development

### Development Setup
```bash
# Install development dependencies
uv sync --dev

# Install pre-commit hooks
uv run pre-commit install

# Run quality checks
uv run ruff check .          # Linting
uv run ruff format .         # Formatting  
uv run mypy newrelic_mcp/    # Type checking
uv run pylint newrelic_mcp/  # Additional analysis
```

### Code Quality
This project maintains high code quality with:
- **Ruff**: Fast linting and formatting
- **MyPy**: Static type checking
- **Pylint**: Additional code analysis
- **Pre-commit hooks**: Automated quality checks
- **Comprehensive type annotations**: Full type coverage

### Testing
```bash
# Run all tests
uv run pytest tests/

# Run with verbose output
uv run pytest tests/ -v
```

For detailed development information, see [**DEVELOPMENT.md**](DEVELOPMENT.md).

## Example Usage

### Complete Alert Setup Workflow
```python
# 1. Create alert policy
create_alert_policy(name="High CPU Usage Policy")

# 2. Create NRQL condition  
create_nrql_condition(
    policy_id="policy-id-from-step-1",
    name="High CPU Alert",
    nrql_query="SELECT average(cpuPercent) FROM SystemSample",
    threshold=80
)

# 3. Create notification destination
create_notification_destination(
    name="Team Email",
    type="EMAIL", 
    properties={"email": "alerts@company.com"}
)

# 4. Create notification channel
create_notification_channel(
    name="CPU Alert Channel",
    destination_id="destination-id-from-step-3",
    type="EMAIL"
)

# 5. Create workflow
create_workflow(
    name="CPU Alert Workflow",
    channel_ids=["channel-id-from-step-4"]
)
```

## Requirements

- **Python**: 3.11 or higher
- **New Relic API Key**: User API key (starts with `NRAK-` or `NRAA-`)
- **New Relic Account**: Valid account with appropriate permissions
- **Dependencies**: Managed automatically with `uv` or `pip`

## License

This project is licensed under the **MIT License**. See the LICENSE file for details.

## Contributing

Contributions are welcome! Please:

1. Read [DEVELOPMENT.md](DEVELOPMENT.md) for setup instructions
2. Follow the established code style and quality standards
3. Add tests for new functionality
4. Update documentation as needed

## Support

- **Documentation**: Check [DEVELOPMENT.md](DEVELOPMENT.md) for detailed guides
- **Issues**: Report bugs and feature requests via GitHub Issues
- **New Relic API**: [Official New Relic API Documentation](https://docs.newrelic.com/docs/apis/)
- **MCP Protocol**: [Model Context Protocol Specification](https://modelcontextprotocol.io/)