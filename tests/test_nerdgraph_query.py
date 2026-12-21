"""Tests for the raw NerdGraph tool and its gating."""

import pytest

from newrelic_mcp.handlers.tool_handlers import ToolHandlers, exposed_tools
from newrelic_mcp.utils.graphql_helpers import is_mutation

READ = "{ actor { user { name } } }"
WRITE = 'mutation { dashboardDelete(guid: "x") { status } }'


def _handlers(mock_client, config, *, writes=False, destructive=False):
    config.enable_nerdgraph = True
    config.enable_writes = writes
    config.enable_destructive = destructive
    return ToolHandlers(mock_client, config)


def _tool(config):
    return {tool.name: tool for tool in exposed_tools(config)}.get("nerdgraph_query")


@pytest.mark.parametrize(
    "document",
    [
        WRITE,
        "# read only\nmutation { a }",
        "# read only\rmutation { a }",
        "\ufeffmutation { a }",
        "fragment F on X { y } mutation { a }",
        "query A { a } mutation B { b }",
        '{ a(x: """ } """) } mutation { b }',
        ", ,mutation{ a }",
    ],
)
def test_is_mutation_catches_hidden_mutations(document):
    assert is_mutation(document)


@pytest.mark.parametrize("document", [READ, "{ __schema { mutationType { name } } }", "query($a: Int) { a(b: $a) }"])
def test_is_mutation_allows_reads(document):
    assert not is_mutation(document)


async def test_hidden_and_blocked_by_default(mock_client, config):
    config.enable_writes = config.enable_destructive = True
    assert _tool(config) is None
    result = await ToolHandlers(mock_client, config).handle_tool_call("nerdgraph_query", {"query": READ})
    assert "NEW_RELIC_MCP_ENABLE_NERDGRAPH" in result.content[0].text
    mock_client.base.execute_graphql.assert_not_called()


async def test_read_returns_data_with_secrets_redacted(mock_client, config):
    mock_client.base.execute_graphql.return_value = {"data": {"actor": {"key": "NRAK-SECRETVALUE", "name": "é"}}}
    result = await _handlers(mock_client, config).handle_tool_call(
        "nerdgraph_query", {"query": READ, "variables": {"a": 1}}
    )
    mock_client.base.execute_graphql.assert_awaited_once_with(READ, {"a": 1})
    assert result.content[0].text == '{"actor":{"key":"NRAK-[REDACTED]","name":"é"}}'


@pytest.mark.parametrize(
    "writes,destructive,allowed", [(False, False, False), (True, False, False), (True, True, True)]
)
async def test_mutations_need_both_write_settings(mock_client, config, writes, destructive, allowed):
    mock_client.base.execute_graphql.return_value = {"data": {"dashboardDelete": {"status": "SUCCESS"}}}
    handlers = _handlers(mock_client, config, writes=writes, destructive=destructive)
    result = await handlers.handle_tool_call("nerdgraph_query", {"query": WRITE})
    assert result.is_error is not allowed
    assert mock_client.base.execute_graphql.await_count == int(allowed)
    annotations = _tool(config).annotations
    assert annotations.read_only_hint is not allowed
    assert annotations.destructive_hint is allowed
