"""Shared per-item formatters for alert policies and conditions.

Used by both the tool handlers and the MCP resource handlers.
"""

from datetime import UTC, datetime
from typing import Any


def format_epoch_ms(value: Any) -> str:
    """Render a New Relic epoch-milliseconds timestamp as UTC; pass anything else through."""
    try:
        millis = float(value)
    except (TypeError, ValueError):
        return str(value) if value not in (None, "") else "Unknown"
    return datetime.fromtimestamp(millis / 1000, tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def format_number(value: Any) -> str:
    """Render NRQL floats that hold whole numbers (IDs, seconds) without a trailing .0."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value) if value not in (None, "") else "?"


def format_alert_policy(policy: dict[str, Any]) -> str:
    """Format a single alert policy as a markdown list item."""
    name = policy.get("name", "Unknown")
    policy_id = policy.get("id", "Unknown")
    incident_preference = policy.get("incidentPreference", "Unknown")
    return f"- **{name}**\n  ID: {policy_id}\n  Incident Preference: {incident_preference}\n\n"


def format_alert_condition(condition: dict[str, Any]) -> str:
    """Format a single NRQL alert condition as a markdown list item."""
    nrql = condition.get("nrql", {})
    query = nrql.get("query", "") if isinstance(nrql, dict) else ""
    condition_type = condition.get("type") or "Unknown"
    is_baseline = condition_type == "BASELINE"

    lines = [
        f"- **{condition.get('name', 'Unknown')}**",
        f"  ID: {condition.get('id', 'Unknown')}",
        f"  Policy: {condition.get('policyName', 'Unknown')}",
        f"  Enabled: {condition.get('enabled', 'Unknown')}",
        f"  Type: {condition_type}",
    ]
    if is_baseline:
        lines.append(
            f"  Baseline: {condition.get('baselineDirection') or 'Unknown'}, "
            f"seasonality {condition.get('signalSeasonality') or 'Unknown'}"
        )
    if condition.get("description"):
        lines.append(f"  Description: {condition['description']}")
    if query:
        lines.append(f"  NRQL: `{query}`")

    unit = " standard deviations" if is_baseline else ""
    for term in condition.get("terms", []):
        priority = term.get("priority", "").capitalize()
        operator = term.get("operator", "").lower()
        threshold = term.get("threshold")
        duration = term.get("thresholdDuration")
        occurrences = (term.get("thresholdOccurrences") or "").lower().replace("_", " ")
        if threshold is not None:
            suffix = f" ({occurrences})" if occurrences else ""
            lines.append(f"  {priority}: {operator} {threshold}{unit} for {duration}s{suffix}")

    signal = _format_signal(condition.get("signal") or {})
    if signal:
        lines.append(f"  Signal: {signal}")
    expiration = _format_expiration(condition.get("expiration") or {})
    if expiration:
        lines.append(f"  Loss of signal: {expiration}")
    if condition.get("violationTimeLimitSeconds"):
        lines.append(f"  Incidents force-close after: {condition['violationTimeLimitSeconds']}s")
    if condition.get("runbookUrl"):
        lines.append(f"  Runbook: {condition['runbookUrl']}")
    if condition.get("titleTemplate"):
        lines.append(f"  Title template: {condition['titleTemplate']}")

    lines.append("")
    return "\n".join(lines) + "\n"


def _format_signal(signal: dict[str, Any]) -> str:
    parts = []
    if signal.get("aggregationWindow") is not None:
        parts.append(f"{signal['aggregationWindow']}s window")
    if signal.get("slideBy"):
        parts.append(f"sliding by {signal['slideBy']}s")
    if signal.get("aggregationMethod"):
        parts.append(signal["aggregationMethod"].lower().replace("_", " "))
    if signal.get("aggregationDelay") is not None:
        parts.append(f"{signal['aggregationDelay']}s delay")
    if signal.get("aggregationTimer") is not None:
        parts.append(f"{signal['aggregationTimer']}s timer")
    if signal.get("evaluationOffset") is not None:
        parts.append(f"evaluation offset {signal['evaluationOffset']} windows")
    if signal.get("evaluationDelay"):
        parts.append(f"{signal['evaluationDelay']}s evaluation delay")
    fill = signal.get("fillOption")
    if fill and fill != "NONE":
        parts.append(
            f"gaps filled with {signal.get('fillValue')}" if fill == "STATIC" else "gaps filled with last value"
        )
    return ", ".join(parts)


def _format_expiration(expiration: dict[str, Any]) -> str:
    if not expiration.get("expirationDuration"):
        return ""
    actions = [
        label
        for key, label in [
            ("openViolationOnExpiration", "opens an incident"),
            ("closeViolationsOnExpiration", "closes open incidents"),
            ("ignoreOnExpectedTermination", "ignored on expected termination"),
        ]
        if expiration.get(key)
    ]
    return f"after {expiration['expirationDuration']}s" + (f" ({', '.join(actions)})" if actions else "")


def format_workflow(workflow: dict[str, Any]) -> str:
    """Format a single workflow with its enabled state, issues filter and destinations."""
    lines = [
        f"- **{workflow.get('name', 'Unknown')}**",
        f"  ID: {workflow.get('id', 'Unknown')}",
        f"  Enabled: {workflow.get('workflowEnabled', 'Unknown')}",
    ]
    if workflow.get("mutingRulesHandling"):
        lines.append(f"  Muted issues: {workflow['mutingRulesHandling']}")
    if workflow.get("destinationsEnabled") is False:
        lines.append("  Destinations disabled")
    if workflow.get("enrichmentsEnabled") is False:
        lines.append("  Enrichments disabled")

    predicates = (workflow.get("issuesFilter") or {}).get("predicates") or []
    if predicates:
        rendered = "; ".join(f"{p.get('attribute')} {p.get('operator')} {p.get('values')}" for p in predicates)
        lines.append(f"  Filter: {rendered}")

    destinations = workflow.get("destinationConfigurations") or []
    if destinations:
        rendered = ", ".join(
            f"{d.get('name', 'Unknown')} ({d.get('type', 'Unknown')}"
            + (f", on {'/'.join(d['notificationTriggers'])}" if d.get("notificationTriggers") else "")
            + ")"
            for d in destinations
        )
        lines.append(f"  Destinations: {rendered}")

    lines.append("")
    return "\n".join(lines) + "\n"
