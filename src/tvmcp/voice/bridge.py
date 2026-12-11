"""Expose the MCP server's tools to a Pipecat LLM, in-process (no subprocess, no network hop).

The voice agent therefore uses exactly the same tools, validation, volume cap and allowlists as
Claude Desktop / Claude Code do.
"""
from __future__ import annotations

import json
from typing import Any, Iterable

from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema
from pipecat.services.llm_service import FunctionCallParams

# A local text-only LLM cannot look at an image, so the screenshot tool stays off by default.
DEFAULT_EXCLUDE = frozenset({"tv_screenshot"})


def _simplify(schema: Any) -> Any:
    """Make a pydantic JSON schema friendlier to small models: drop titles/defaults, collapse `X | None`."""
    if isinstance(schema, list):
        return [_simplify(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    if "anyOf" in schema:
        non_null = [s for s in schema["anyOf"] if s.get("type") != "null"]
        if len(non_null) == 1:
            rest = {k: v for k, v in schema.items() if k != "anyOf"}
            return _simplify({**non_null[0], **rest})
    return {k: _simplify(v) for k, v in schema.items() if k not in ("title", "default")}


def to_function_schema(tool: Any) -> FunctionSchema:
    spec = tool.input_schema or {}
    return FunctionSchema(
        name=tool.name,
        description=(tool.description or "").strip(),
        properties={k: _simplify(v) for k, v in spec.get("properties", {}).items()},
        required=list(spec.get("required", [])),
    )


def result_text(result: Any) -> str:
    parts = [c.text for c in result.content if getattr(c, "type", "") == "text"]
    return "\n".join(parts) or json.dumps({"ok": not getattr(result, "is_error", False)})


def make_handler(server: Any, name: str):
    async def handler(params: FunctionCallParams) -> None:
        try:
            res = await server.call_tool(name, dict(params.arguments or {}))
            text = result_text(res)
        except Exception as e:  # bad arguments from the model: tell it, so it can retry or apologise
            text = json.dumps({"ok": False, "error": str(e)[:300]})
        await params.result_callback(text)

    return handler


async def register_tools(server: Any, llm: Any, exclude: Iterable[str] = DEFAULT_EXCLUDE) -> ToolsSchema:
    skip = set(exclude)
    tools = [t for t in await server.list_tools() if t.name not in skip]
    for t in tools:
        llm.register_function(t.name, make_handler(server, t.name))
    return ToolsSchema(standard_tools=[to_function_schema(t) for t in tools])
