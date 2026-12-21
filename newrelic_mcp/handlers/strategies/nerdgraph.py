"""Raw NerdGraph tool handler"""

import json
from typing import Any

from mcp.types import TextContent

from ...types import ToolError
from ...utils.graphql_helpers import is_mutation
from ...utils.redaction import redact_secrets
from .base import ToolHandlerStrategy


class NerdGraphQueryHandler(ToolHandlerStrategy):
    """Handler for running any NerdGraph document"""

    requires_account_id = False

    async def handle(self, arguments: dict[str, Any], _account_id: str) -> list[TextContent]:
        document = arguments["query"]
        if is_mutation(document) and not self.config.mutations_enabled:
            raise ToolError(
                "NerdGraph mutations are disabled. They need both NEW_RELIC_MCP_ENABLE_WRITES=true and "
                "NEW_RELIC_MCP_ENABLE_DESTRUCTIVE=true. Documents containing the word 'mutation' count as mutations."
            )
        result = await self.client.base.execute_graphql(document, arguments.get("variables"))
        text = json.dumps(result.get("data"), separators=(",", ":"), ensure_ascii=False)
        return self._create_success_response(redact_secrets(text))
