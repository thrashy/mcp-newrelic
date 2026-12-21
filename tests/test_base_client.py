"""Tests for BaseNewRelicClient."""

from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from newrelic_mcp.client.base_client import BaseNewRelicClient
from newrelic_mcp.config import NewRelicConfig
from newrelic_mcp.types import PaginatedResult


def _make_config(region="US", api_key="NRAK-test", timeout=30) -> NewRelicConfig:
    cfg = NewRelicConfig()
    cfg.api_key = api_key
    cfg.account_id = "1234567"
    cfg.region = region
    cfg.timeout = timeout
    return cfg


class TestInit:
    def test_us_region(self):
        client = BaseNewRelicClient(_make_config(region="US"))
        assert client.base_url == "https://api.newrelic.com"

    def test_eu_region(self):
        client = BaseNewRelicClient(_make_config(region="EU"))
        assert client.base_url == "https://api.eu.newrelic.com"

    def test_headers_include_api_key(self):
        client = BaseNewRelicClient(_make_config(api_key="NRAK-mykey"))
        assert client.headers["Api-Key"] == "NRAK-mykey"

    def test_persistent_http_client_created(self):
        client = BaseNewRelicClient(_make_config())
        assert isinstance(client._http_client, httpx.AsyncClient)


class TestAclose:
    async def test_closes_http_client(self):
        client = BaseNewRelicClient(_make_config())
        # Patch the internal client's aclose
        client._http_client.aclose = AsyncMock()
        await client.aclose()
        client._http_client.aclose.assert_called_once()


class TestExecuteHttpRequest:
    async def test_success(self):
        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.json.return_value = {"data": {"result": "ok"}}
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        result = await client._execute_http_request({"query": "{ actor { user { name } } }"})
        assert result == {"data": {"result": "ok"}}

    async def test_graphql_errors_raise(self):
        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.json.return_value = {"errors": [{"message": "bad query"}]}
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        with pytest.raises(ValueError, match="GraphQL query failed"):
            await client._execute_http_request({"query": "bad"})

    async def test_http_error_propagates(self):
        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_response.text = "Unauthorized"
        mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "401", request=MagicMock(), response=mock_response
        )
        client._http_client.post = AsyncMock(return_value=mock_response)

        with pytest.raises(httpx.HTTPStatusError):
            await client._execute_http_request({"query": "test"})


class TestQueryNrql:
    async def test_uses_graphql_variables(self):
        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.json.return_value = {"data": {"actor": {"account": {"nrql": {"results": []}}}}}
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        await client.query_nrql("1234567", "SELECT count(*) FROM Transaction")

        call_args = client._http_client.post.call_args
        payload = call_args.kwargs.get("json") or call_args[1].get("json")
        assert "variables" in payload
        assert payload["variables"]["accountId"] == 1234567
        assert payload["variables"]["nrqlQuery"] == "SELECT count(*) FROM Transaction"
        assert payload["variables"]["timeout"] == 60
        assert "timeout: $timeout" in payload["query"]
        assert "metadata { messages }" in payload["query"]

    async def test_http_timeout_outlasts_nrdb_timeout(self):
        client = BaseNewRelicClient(_make_config(timeout=30))
        mock_response = MagicMock()
        mock_response.json.return_value = {"data": {"actor": {"account": {"nrql": {"results": []}}}}}
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        await client.query_nrql("1234567", "SELECT count(*) FROM Transaction", timeout=120)

        assert client._http_client.post.call_args.kwargs["timeout"] == 130
        assert client._http_client.post.call_args.kwargs["json"]["variables"]["timeout"] == 120


class TestExecuteGraphql:
    async def test_with_variables(self):
        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.json.return_value = {"data": {"ok": True}}
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        result = await client.execute_graphql("query($id: Int!) { ... }", {"id": 42})

        call_args = client._http_client.post.call_args
        payload = call_args.kwargs.get("json") or call_args[1].get("json")
        assert payload["variables"] == {"id": 42}
        assert result == {"data": {"ok": True}}

    async def test_without_variables(self):
        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.json.return_value = {"data": {"ok": True}}
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        await client.execute_graphql("{ actor { user { name } } }")

        call_args = client._http_client.post.call_args
        payload = call_args.kwargs.get("json") or call_args[1].get("json")
        assert "variables" not in payload


class TestDecodeEntityGuid:
    def test_decodes_key_transaction_guid(self):
        # Synthetic GUID: 9999999|EXT|KEY_TRANSACTION|1234567890123456789
        guid = "OTk5OTk5OXxFWFR8S0VZX1RSQU5TQUNUSU9OfDEyMzQ1Njc4OTAxMjM0NTY3ODk="
        result = BaseNewRelicClient.decode_entity_guid(guid)
        assert result.account_id == 9999999
        assert result.domain == "EXT"
        assert result.entity_type == "KEY_TRANSACTION"
        assert result.domain_id == "1234567890123456789"

    def test_decodes_apm_application_guid(self):
        # Manually construct: 12345|APM|APPLICATION|67890
        import base64

        guid = base64.b64encode(b"12345|APM|APPLICATION|67890").decode()
        result = BaseNewRelicClient.decode_entity_guid(guid)
        assert result.account_id == 12345
        assert result.domain == "APM"
        assert result.entity_type == "APPLICATION"
        assert result.domain_id == "67890"

    def test_invalid_base64_raises(self):
        with pytest.raises(ValueError, match="not valid base64"):
            BaseNewRelicClient.decode_entity_guid("not-valid-!!!-base64")

    def test_too_few_parts_raises(self):
        import base64

        guid = base64.b64encode(b"12345|APM").decode()
        with pytest.raises(ValueError, match="expected at least 4 parts"):
            BaseNewRelicClient.decode_entity_guid(guid)

    def test_invalid_account_id_raises(self):
        import base64

        guid = base64.b64encode(b"notanint|APM|APPLICATION|67890").decode()
        with pytest.raises(ValueError, match="Invalid account ID"):
            BaseNewRelicClient.decode_entity_guid(guid)


class TestGetEntity:
    async def test_returns_entity(self):
        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "data": {
                "actor": {
                    "entity": {
                        "guid": "abc123",
                        "name": "My App",
                        "domain": "APM",
                        "type": "APPLICATION",
                    }
                }
            }
        }
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        result = await client.get_entity("abc123")
        assert result["name"] == "My App"
        assert result["domain"] == "APM"
        query = client._http_client.post.call_args.kwargs["json"]["query"]
        for field in ["goldenMetrics", "recentAlertViolations", "relatedEntities"]:
            assert field in query

    async def test_entity_not_found_returns_api_error(self):
        from newrelic_mcp.types import ApiError

        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.json.return_value = {"data": {"actor": {"entity": None}}}
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        result = await client.get_entity("nonexistent")
        assert isinstance(result, ApiError)
        assert "not found" in result.message


class TestExecuteHttpRequestErrorHints:
    async def test_nrql_timeout_includes_hint(self):
        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "errors": [
                {
                    "message": "query timed out",
                    "extensions": {"errorClass": "TIMEOUT", "errorCode": "NRDB:1109"},
                }
            ]
        }
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        with pytest.raises(ValueError, match="Raise `timeout`"):
            await client._execute_http_request({"query": "test"})

    async def test_nrql_server_error_suggests_retry_not_syntax(self):
        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "errors": [
                {
                    "message": "An error occurred resolving this field",
                    "extensions": {"errorClass": "SERVER_ERROR", "errorCode": "NRDB:1107005"},
                }
            ]
        }
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        with pytest.raises(ValueError, match="Retry, or use a shorter time range"):
            await client._execute_http_request({"query": "test"})

    async def test_nrql_syntax_error_includes_hint(self):
        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "errors": [
                {
                    "message": "NRQL Syntax Error: Error at line 1 position 16",
                    "extensions": {"errorClass": "INVALID_INPUT", "errorCode": "NRDB:1102004"},
                }
            ]
        }
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        with pytest.raises(ValueError, match="Invalid NRQL"):
            await client._execute_http_request({"query": "test"})

    @pytest.mark.parametrize(
        "message,hint",
        [
            ("NRQL Syntax Error: Error at line 1 position 150, unexpected 'full'", "`url.full`"),
            ("TIMESERIES supports a maximum of 366 buckets. Query has 1700.", "TIMESERIES MAX"),
        ],
    )
    async def test_common_nrql_mistakes_get_a_specific_hint(self, message, hint):
        client = BaseNewRelicClient(_make_config())
        response = MagicMock()
        response.json.return_value = {
            "errors": [
                {
                    "message": message,
                    "path": ["actor", "account", "nrql"],
                    "locations": [{"line": 5, "column": 25}],
                    "extensions": {"errorClass": "INVALID_INPUT", "errorCode": "NRDB:1102004"},
                }
            ]
        }
        client._http_client.post = AsyncMock(return_value=response)
        with pytest.raises(ValueError) as raised:
            await client._execute_http_request({"query": "test"})
        text = str(raised.value)
        assert message in text and hint in text and "NRDB:1102004" in text
        assert "locations" not in text

    async def test_non_nrql_error_gets_no_nrql_hint(self):
        client = BaseNewRelicClient(_make_config())
        response = MagicMock()
        response.json.return_value = {
            "errors": [
                {
                    "message": "No entities found for the entity search query.",
                    "path": ["changeTrackingCreateEvent"],
                    "extensions": {"errorClass": "INVALID_INPUT", "classification": "DataFetchingException"},
                }
            ]
        }
        client._http_client.post = AsyncMock(return_value=response)
        with pytest.raises(ValueError, match="No entities found") as raised:
            await client._execute_http_request({"query": "mutation { a }"})
        assert "Hint" not in str(raised.value)

    async def test_unknown_error_code_no_hint(self):
        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "errors": [{"message": "something else", "extensions": {"errorCode": "UNKNOWN:999"}}]
        }
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        with pytest.raises(ValueError, match="GraphQL query failed"):
            await client._execute_http_request({"query": "test"})


def _http_response(status_code: int, *, headers: dict[str, str] | None = None, json: dict | None = None):
    return httpx.Response(
        status_code,
        headers=headers,
        json=json if json is not None else {"data": {"ok": True}},
        request=httpx.Request("POST", "https://api.newrelic.com/graphql"),
    )


class TestRetry:
    @pytest.fixture
    def recorded_sleeps(self, monkeypatch):
        sleeps: list[float] = []

        async def fake_sleep(seconds: float) -> None:
            sleeps.append(seconds)

        monkeypatch.setattr("newrelic_mcp.client.base_client.asyncio.sleep", fake_sleep)
        return sleeps

    async def test_429_then_success_retries(self, recorded_sleeps):
        client = BaseNewRelicClient(_make_config())
        client._http_client.post = AsyncMock(side_effect=[_http_response(429), _http_response(200)])

        result = await client._execute_http_request({"query": "test"})

        assert result == {"data": {"ok": True}}
        assert client._http_client.post.call_count == 2
        assert recorded_sleeps == [0.5]

    async def test_retry_after_header_honored(self, recorded_sleeps):
        client = BaseNewRelicClient(_make_config())
        client._http_client.post = AsyncMock(
            side_effect=[_http_response(429, headers={"Retry-After": "3"}), _http_response(200)]
        )

        await client._execute_http_request({"query": "test"})

        assert recorded_sleeps == [3.0]

    async def test_retry_after_capped_at_ten_seconds(self, recorded_sleeps):
        client = BaseNewRelicClient(_make_config())
        client._http_client.post = AsyncMock(
            side_effect=[_http_response(503, headers={"Retry-After": "120"}), _http_response(200)]
        )

        await client._execute_http_request({"query": "test"})

        assert recorded_sleeps == [10.0]

    async def test_exhaustion_raises(self, recorded_sleeps):
        client = BaseNewRelicClient(_make_config())
        client._http_client.post = AsyncMock(side_effect=[_http_response(429)] * 3)

        with pytest.raises(httpx.HTTPStatusError):
            await client._execute_http_request({"query": "test"})

        assert client._http_client.post.call_count == 3
        assert recorded_sleeps == [0.5, 1.0]

    async def test_502_retried(self, recorded_sleeps):
        client = BaseNewRelicClient(_make_config())
        client._http_client.post = AsyncMock(side_effect=[_http_response(502), _http_response(200)])

        result = await client._execute_http_request({"query": "test"})

        assert result == {"data": {"ok": True}}
        assert recorded_sleeps == [0.5]

    @pytest.mark.parametrize("status", [502, 503, 504])
    async def test_mutation_gateway_error_not_retried(self, recorded_sleeps, status):
        client = BaseNewRelicClient(_make_config())
        client._http_client.post = AsyncMock(side_effect=[_http_response(status), _http_response(200)])

        with pytest.raises(httpx.HTTPStatusError):
            await client._execute_http_request({"query": "\n  mutation { alertsPolicyCreate { id } }"})

        assert client._http_client.post.call_count == 1
        assert recorded_sleeps == []

    async def test_mutation_rate_limit_retried(self, recorded_sleeps):
        client = BaseNewRelicClient(_make_config())
        client._http_client.post = AsyncMock(side_effect=[_http_response(429), _http_response(200)])

        await client._execute_http_request({"query": "mutation { alertsPolicyCreate { id } }"})

        assert client._http_client.post.call_count == 2
        assert recorded_sleeps == [0.5]

    async def test_non_retryable_status_not_retried(self, recorded_sleeps):
        client = BaseNewRelicClient(_make_config())
        client._http_client.post = AsyncMock(return_value=_http_response(401))

        with pytest.raises(httpx.HTTPStatusError):
            await client._execute_http_request({"query": "test"})

        assert client._http_client.post.call_count == 1
        assert recorded_sleeps == []


class TestTimeout:
    async def test_timeout_raises_actionable_value_error(self):
        client = BaseNewRelicClient(_make_config(timeout=15))
        client._http_client.post = AsyncMock(side_effect=httpx.ReadTimeout("timed out"))

        with pytest.raises(ValueError, match="timed out after 15s.*NEW_RELIC_TIMEOUT"):
            await client._execute_http_request({"query": "test"})


class TestPaginateGraphql:
    @staticmethod
    def _page(cursor: str | None) -> dict:
        return {"data": {"page": {"entities": [{"name": "x"}], "nextCursor": cursor}}}

    async def test_page_cap_marks_result_truncated(self):
        client = BaseNewRelicClient(_make_config())
        client.execute_graphql = AsyncMock(return_value=self._page("more"))
        result = await client.paginate_graphql("q", {}, ["data", "page"], "entities", max_pages=2)
        assert len(result.items) == 2
        assert result.truncated is True

    async def test_only_dropped_items_mark_result_truncated(self):
        client = BaseNewRelicClient(_make_config())
        client.execute_graphql = AsyncMock(side_effect=[self._page("more"), self._page(None)])
        assert (await client.paginate_graphql("q", {}, ["data", "page"], "entities")).truncated is False
        client.execute_graphql = AsyncMock(return_value=self._page("more"))
        limited = await client.paginate_graphql("q", {}, ["data", "page"], "entities", limit=1)
        assert limited.truncated is True
        client.execute_graphql = AsyncMock(return_value=self._page(None))
        exact = await client.paginate_graphql("q", {}, ["data", "page"], "entities", limit=1)
        assert exact.truncated is False

    async def test_single_page(self):
        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "data": {
                "actor": {
                    "entitySearch": {
                        "results": {
                            "entities": [{"name": "App1"}, {"name": "App2"}],
                            "nextCursor": None,
                            "totalCount": 2,
                        }
                    }
                }
            }
        }
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        result = await client.paginate_graphql(
            "query($cursor: String) { ... }",
            {},
            ["data", "actor", "entitySearch", "results"],
            "entities",
        )

        assert isinstance(result, PaginatedResult)
        assert len(result.items) == 2
        assert result.total_count == 2

    async def test_multiple_pages(self):
        client = BaseNewRelicClient(_make_config())
        page1 = MagicMock()
        page1.json.return_value = {
            "data": {
                "actor": {
                    "entitySearch": {
                        "results": {
                            "entities": [{"name": "App1"}],
                            "nextCursor": "cursor1",
                            "totalCount": 2,
                        }
                    }
                }
            }
        }
        page1.raise_for_status = MagicMock()

        page2 = MagicMock()
        page2.json.return_value = {
            "data": {
                "actor": {
                    "entitySearch": {
                        "results": {
                            "entities": [{"name": "App2"}],
                            "nextCursor": None,
                            "totalCount": 2,
                        }
                    }
                }
            }
        }
        page2.raise_for_status = MagicMock()

        client._http_client.post = AsyncMock(side_effect=[page1, page2])

        result = await client.paginate_graphql(
            "query($cursor: String) { ... }",
            {},
            ["data", "actor", "entitySearch", "results"],
            "entities",
        )

        assert len(result.items) == 2
        assert result.items[0]["name"] == "App1"
        assert result.items[1]["name"] == "App2"

    async def test_limit_truncates(self):
        client = BaseNewRelicClient(_make_config())
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "data": {
                "actor": {
                    "entitySearch": {
                        "results": {
                            "entities": [{"name": f"App{i}"} for i in range(10)],
                            "nextCursor": None,
                            "totalCount": 10,
                        }
                    }
                }
            }
        }
        mock_response.raise_for_status = MagicMock()
        client._http_client.post = AsyncMock(return_value=mock_response)

        result = await client.paginate_graphql(
            "query($cursor: String) { ... }",
            {},
            ["data", "actor", "entitySearch", "results"],
            "entities",
            limit=3,
        )

        assert len(result.items) == 3
