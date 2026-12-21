"""
New Relic Entities API client.

Handles entity search, tagging, service levels, and synthetic monitors.
"""

import logging
from typing import Any

from ..types import ApiError, PaginatedResult
from ..utils.error_handling import API_ERRORS, handle_api_error
from ..utils.graphql_helpers import escape_nrql_string, extract_nrql_results
from .base_client import BaseNewRelicClient

logger = logging.getLogger(__name__)

SYNTHETIC_CHECK_LIMIT = 50


def _sli_compliance(row: dict[str, Any]) -> float | None:
    """Percent of valid events that were good, from an SLI defined by good events or by bad events."""
    valid = row.get("valid") or 0
    if valid <= 0:
        return None
    # ponytail: an SLI with no good or bad samples in the window is read as bad-based (100%); a good-based SLI
    # with zero good events looks the same. Read the SLI's events definition if that ambiguity matters.
    good = row["good"] if row.get("goodSamples") else valid - (row.get("bad") or 0)
    return round(min(good / valid * 100, 100.0), 2)


class EntitiesClient:
    """Client for New Relic entity, tagging, service level, and synthetics APIs"""

    def __init__(self, base: BaseNewRelicClient):
        self._base = base

    async def _execute_tag_mutation(
        self, mutation: str, variables: dict[str, Any], mutation_key: str, operation: str
    ) -> dict[str, Any] | ApiError:
        """Execute a tagging mutation, mapping the payload to a simple success marker."""
        result = await self._base.execute_mutation(mutation, variables, mutation_key, operation)
        if isinstance(result, ApiError):
            return result
        return {"success": True}

    async def entity_search(
        self,
        account_id: str,
        name: str | None = None,
        entity_type: str | None = None,
        domain: str | None = None,
        tags: list[dict[str, str]] | None = None,
        limit: int = 25,
        minimal_output: bool = False,
    ) -> PaginatedResult | ApiError:
        """Search for entities using NerdGraph entitySearch with cursor-based pagination.

        Args:
            account_id: Scope the search to this New Relic account.
            name: Partial name match (LIKE).
            entity_type: Entity type filter (APPLICATION, HOST, MONITOR, etc.).
            domain: Domain filter (APM, INFRA, SYNTH, BROWSER, MOBILE, EXT).
            tags: Tag filters as [{"key": ..., "value": ...}].
            limit: Maximum entities to return (default 25, max 200).
            minimal_output: If True, omit tags and extra metadata from results.
        """
        parts = [f"accountId = {int(account_id)}"]
        if name:
            parts.append(f"name LIKE '%{escape_nrql_string(name)}%'")
        if entity_type:
            parts.append(f"type = '{escape_nrql_string(entity_type.upper())}'")
        if domain:
            parts.append(f"domain = '{escape_nrql_string(domain.upper())}'")
        if tags:
            for tag in tags:
                parts.append(f"tags.`{escape_nrql_string(tag['key'])}` = '{escape_nrql_string(tag['value'])}'")
        if len(parts) == 1:
            parts.append("domain IN ('APM', 'EXT', 'INFRA', 'SYNTH', 'BROWSER')")

        query_string = " AND ".join(parts)

        # Use a lighter fields fragment when minimal_output is requested
        if minimal_output:
            entity_fragment = """
                      guid
                      name
                      entityType
                      domain
                      type
                      alertSeverity
                      reporting
            """
        else:
            entity_fragment = """
                      guid
                      name
                      entityType
                      domain
                      type
                      alertSeverity
                      reporting
                      tags {
                        key
                        values
                      }
                      ... on ApmApplicationEntityOutline {
                        language
                        applicationId
                      }
                      ... on SyntheticMonitorEntityOutline {
                        monitorType
                        monitorId
                        period
                      }
                      ... on InfrastructureHostEntityOutline {
                        hostSummary {
                          cpuUtilizationPercent
                          memoryUsedPercent
                        }
                      }
            """

        effective_limit = min(limit, 200)

        try:
            return await self._base.entity_search_paginated(query_string, entity_fragment, limit=effective_limit)
        except API_ERRORS as e:
            return handle_api_error("entity search", e)

    async def get_entity_tags(self, guid: str) -> dict[str, Any] | ApiError:
        """Get all tags for an entity by GUID"""
        query = """
        query($guid: EntityGuid!) {
          actor {
            entity(guid: $guid) {
              name
              entityType
              tags {
                key
                values
              }
            }
          }
        }
        """

        try:
            result = await self._base.execute_graphql(query, {"guid": guid})
            entity: dict[str, Any] = result.get("data", {}).get("actor", {}).get("entity", {})
            return entity
        except API_ERRORS as e:
            return handle_api_error("get entity tags", e)

    async def add_tags_to_entity(self, guid: str, tags: list[dict[str, str]]) -> dict[str, Any] | ApiError:
        """Add tags to an entity"""
        mutation = """
        mutation($guid: EntityGuid!, $tags: [TaggingTagInput!]!) {
          taggingAddTagsToEntity(guid: $guid, tags: $tags) {
            errors { message type }
          }
        }
        """
        tags_input = [{"key": t["key"], "values": [t["value"]]} for t in tags]
        return await self._execute_tag_mutation(
            mutation, {"guid": guid, "tags": tags_input}, "taggingAddTagsToEntity", "add tags to entity"
        )

    async def delete_tags_from_entity(self, guid: str, tag_keys: list[str]) -> dict[str, Any] | ApiError:
        """Delete tag keys from an entity"""
        mutation = """
        mutation($guid: EntityGuid!, $tagKeys: [String!]!) {
          taggingDeleteTagFromEntity(guid: $guid, tagKeys: $tagKeys) {
            errors { message type }
          }
        }
        """
        return await self._execute_tag_mutation(
            mutation, {"guid": guid, "tagKeys": tag_keys}, "taggingDeleteTagFromEntity", "delete tags from entity"
        )

    async def replace_tags_on_entity(self, guid: str, tags: list[dict[str, str]]) -> dict[str, Any] | ApiError:
        """Replace all tags on an entity (overwrites existing tags)"""
        mutation = """
        mutation($guid: EntityGuid!, $tags: [TaggingTagInput!]!) {
          taggingReplaceTagsOnEntity(guid: $guid, tags: $tags) {
            errors { message type }
          }
        }
        """
        tags_input = [{"key": t["key"], "values": [t["value"]]} for t in tags]
        return await self._execute_tag_mutation(
            mutation, {"guid": guid, "tags": tags_input}, "taggingReplaceTagsOnEntity", "replace tags on entity"
        )

    async def delete_tag_values(self, guid: str, tag_values: list[dict[str, str]]) -> dict[str, Any] | ApiError:
        """Delete specific tag values from an entity (keeps the key if other values remain)"""
        mutation = """
        mutation($guid: EntityGuid!, $tagValues: [TaggingTagValueInput!]!) {
          taggingDeleteTagValuesFromEntity(guid: $guid, tagValues: $tagValues) {
            errors { message type }
          }
        }
        """
        tag_values_input = [{"key": t["key"], "value": t["value"]} for t in tag_values]
        return await self._execute_tag_mutation(
            mutation,
            {"guid": guid, "tagValues": tag_values_input},
            "taggingDeleteTagValuesFromEntity",
            "delete tag values",
        )

    async def list_service_levels(self, account_id: str) -> list[dict[str, Any]] | ApiError:
        """List service level indicators (SLIs) for the account"""
        entity_fragment = """
                  guid
                  name
                  entityType
                  alertSeverity
                  reporting
                  tags {
                    key
                    values
                  }
        """

        search_query = f"accountId = {int(account_id)} AND domain = 'EXT' AND type = 'SERVICE_LEVEL'"

        try:
            result = await self._base.entity_search_paginated(search_query, entity_fragment)
            all_entities = result.items

            # Enrich with SLI compliance data from NRQL
            if all_entities:
                nrql_result = await self._base.query_nrql(
                    account_id,
                    "SELECT sum(newrelic.sli.valid) AS valid, sum(newrelic.sli.good) AS good, "
                    "sum(newrelic.sli.bad) AS bad, count(newrelic.sli.good) AS goodSamples "
                    "FROM Metric WHERE sli.guid IS NOT NULL FACET sli.guid SINCE 1 hour ago LIMIT MAX",
                )
                sli_by_guid = {r.get("sli.guid"): r for r in extract_nrql_results(nrql_result)}
                enriched = [
                    {**e, "sliCompliance": _sli_compliance(sli_by_guid.get(e.get("guid")) or {})} for e in all_entities
                ]
                all_entities = enriched

            return all_entities
        except API_ERRORS as e:
            return handle_api_error("list service levels", e)

    _SLI_INDICATOR_FIELDS = """
                  id
                  guid
                  name
                  description
                  createdAt
                  updatedAt
                  objectives { target timeWindow { rolling { count unit } } }
                  events {
                    validEvents { from where select { attribute function threshold } }
                    goodEvents { from where select { attribute function threshold } }
                    badEvents { from where select { attribute function threshold } }
                  }
    """

    async def get_service_level(self, guid: str, _resolve_associated: bool = True) -> list[dict[str, Any]] | ApiError:
        """Get full SLI definitions (events, objectives) for an entity.

        Accepts either the GUID of the entity the SLIs are attached to, or the
        GUID of a SERVICE_LEVEL entity itself (resolved via its
        nr.associatedEntityGuid tag).
        """
        query = f"""
        query($guid: EntityGuid!) {{
          actor {{
            entity(guid: $guid) {{
              guid
              name
              tags {{ key values }}
              serviceLevel {{
                indicators {{
                  {self._SLI_INDICATOR_FIELDS}
                }}
              }}
            }}
          }}
        }}
        """
        try:
            result = await self._base.execute_graphql(query, {"guid": guid})
            entity = result.get("data", {}).get("actor", {}).get("entity") or {}
            indicators = (entity.get("serviceLevel") or {}).get("indicators") or []
            if not indicators and _resolve_associated:
                tags = {t["key"]: t["values"] for t in entity.get("tags", [])}
                associated = tags.get("nr.associatedEntityGuid")
                if associated and associated[0] != guid:
                    return await self.get_service_level(associated[0], _resolve_associated=False)
            return indicators
        except API_ERRORS as e:
            return handle_api_error("get service level", e)

    async def create_service_level(
        self, entity_guid: str, account_id: str, indicator: dict[str, Any]
    ) -> dict[str, Any] | ApiError:
        """Create a service level indicator on an entity.

        The NerdGraph create input requires accountId inside events; it is
        injected here so callers pass the same indicator shape as for updates.
        """
        mutation = f"""
        mutation($entityGuid: EntityGuid!, $indicator: ServiceLevelIndicatorCreateInput!) {{
          serviceLevelCreate(entityGuid: $entityGuid, indicator: $indicator) {{
            {self._SLI_INDICATOR_FIELDS}
          }}
        }}
        """
        indicator = {**indicator, "events": {**indicator["events"], "accountId": int(account_id)}}
        return await self._base.execute_mutation(
            mutation,
            {"entityGuid": entity_guid, "indicator": indicator},
            "serviceLevelCreate",
            "create service level",
        )

    async def update_service_level(self, guid: str, indicator: dict[str, Any]) -> dict[str, Any] | ApiError:
        """Update a service level indicator (events, objectives, name, description).

        The NerdGraph update input rejects accountId inside events; it is
        stripped here so callers pass the same indicator shape as for creates.
        """
        mutation = f"""
        mutation($guid: EntityGuid!, $indicator: ServiceLevelIndicatorUpdateInput!) {{
          serviceLevelUpdate(guid: $guid, indicator: $indicator) {{
            {self._SLI_INDICATOR_FIELDS}
          }}
        }}
        """
        if "events" in indicator:
            events = {k: v for k, v in indicator["events"].items() if k != "accountId"}
            indicator = {**indicator, "events": events}
        return await self._base.execute_mutation(
            mutation, {"guid": guid, "indicator": indicator}, "serviceLevelUpdate", "update service level"
        )

    async def delete_service_level(self, guid: str) -> dict[str, Any] | ApiError:
        """Delete a service level indicator by its SERVICE_LEVEL entity GUID.

        Requires the events-to-metrics delete capability on the account.
        """
        mutation = """
        mutation($guid: EntityGuid!) {
          serviceLevelDelete(guid: $guid) { id name }
        }
        """
        return await self._base.execute_mutation(mutation, {"guid": guid}, "serviceLevelDelete", "delete service level")

    async def list_synthetic_monitors(self, account_id: str) -> list[dict[str, Any]] | ApiError:
        """List synthetic monitors via entity search with cursor-based pagination"""
        entity_fragment = """
                  guid
                  name
                  alertSeverity
                  reporting
                  ... on SyntheticMonitorEntityOutline {
                    monitorType
                    monitorId
                    period
                    monitorSummary {
                      status
                      successRate
                      locationsFailing
                      locationsRunning
                    }
                  }
                  tags {
                    key
                    values
                  }
        """

        search_query = f"domain = 'SYNTH' AND type = 'MONITOR' AND accountId = {int(account_id)}"
        try:
            result = await self._base.entity_search_paginated(search_query, entity_fragment)
            return result.items
        except API_ERRORS as e:
            return handle_api_error("list synthetic monitors", e)

    async def get_synthetic_results(
        self, account_id: str, monitor_guid: str, hours: int = 24
    ) -> dict[str, Any] | ApiError:
        """Get recent results for a synthetic monitor"""
        entity_query = """
        query($guid: EntityGuid!) {
          actor {
            entity(guid: $guid) {
              name
              ... on SyntheticMonitorEntity {
                monitorId
                monitorType
                period
                monitorSummary {
                  status
                  successRate
                  locationsFailing
                  locationsRunning
                }
              }
            }
          }
        }
        """

        try:
            entity_result = await self._base.execute_graphql(entity_query, {"guid": monitor_guid})
            entity = entity_result.get("data", {}).get("actor", {}).get("entity", {})
            monitor_id = entity.get("monitorId")

            results: dict[str, Any] = {"entity": entity, "results": [], "truncated": False}

            if monitor_id:
                nrql_query = (
                    f"SELECT result, duration, locationLabel, error "
                    f"FROM SyntheticCheck "
                    f"WHERE monitorId = '{escape_nrql_string(monitor_id)}' "
                    f"SINCE {hours} hours ago "
                    f"ORDER BY timestamp DESC LIMIT {SYNTHETIC_CHECK_LIMIT + 1}"
                )
                nrql_result = await self._base.query_nrql(account_id, nrql_query)
                checks = PaginatedResult.capped(extract_nrql_results(nrql_result), SYNTHETIC_CHECK_LIMIT)
                results.update(results=checks.items, truncated=checks.truncated)

            return results
        except API_ERRORS as e:
            return handle_api_error("get synthetic results", e)
