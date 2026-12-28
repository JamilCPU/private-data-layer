import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from mcp.types import Tool, ToolAnnotations

from pdl_gateway.config import ConfigError, _check_scope
from pdl_gateway.proxy import _expose, _ToolCache


def test_only_nutrition_append():
    _check_scope("nutrition:write")
    with pytest.raises(ConfigError):
        _check_scope("bank:write")

    def tool(name):
        return Tool(
            name=name,
            inputSchema={},
            annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False),
        )

    save = tool("save_entry")
    for name, scope, expected in [
        ("nutritionlog", "nutrition:write", (save,)),
        ("bank", "bank:read", ()),
        ("nutritionlog", "nutrition:read", ()),
        ("bank", "nutrition:write", ()),
    ]:
        backend = SimpleNamespace(
            name=name, scope=scope, list_tools=AsyncMock(return_value=[save, tool("delete")])
        )
        assert asyncio.run(_ToolCache(10, lambda: 0).tools_for(backend)) == expected
    assert _expose("nutritionlog", save).annotations.readOnlyHint is False
