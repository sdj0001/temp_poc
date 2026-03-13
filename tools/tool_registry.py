"""
ToolRegistry: register tools and retrieve them by name.

Workflows and the engine use the registry to get a tool by name (e.g. step.tool = "zip_extract").
Also supports listing all tools and exposing metadata for AI agents.

**Tool meta for UI**: The Engine obtains tool metadata (name, description, input_schema,
config_schema) from the registry, e.g. ToolRegistry.get(step.tool).metadata() or
list_metadata(), and serves it to the frontend. No separate "get meta" API in tools.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .base_tool import BaseTool


class ToolRegistry:
    """
    Central registry of tools. Register tools by instance; retrieve by name.
    Thread-safe for typical single-worker usage; for concurrent registration use external locking.
    """

    _tools: Dict[str, BaseTool] = {}

    @classmethod
    def register(cls, tool: BaseTool) -> None:
        """Register a tool instance. Overwrites any existing tool with the same name."""
        name = (tool.name or "").strip()
        if not name:
            raise ValueError("Tool must have a non-empty name")
        cls._tools[name] = tool

    @classmethod
    def get(cls, tool_name: str) -> Optional[BaseTool]:
        """Return the tool registered under tool_name, or None if not found."""
        return cls._tools.get((tool_name or "").strip())

    @classmethod
    def list_tools(cls) -> List[str]:
        """Return sorted list of registered tool names."""
        return sorted(cls._tools.keys())

    @classmethod
    def list_metadata(cls) -> List[Dict[str, Any]]:
        """
        Return metadata for all registered tools (name, description, input_schema, config_schema).
        Suitable for AI agent tool discovery.
        """
        return [cls._tools[name].metadata() for name in cls.list_tools()]

    @classmethod
    def clear(cls) -> None:
        """Remove all registered tools. Intended for tests."""
        cls._tools.clear()


# Convenience: module-level register/get/list that delegate to the class
def register(tool: BaseTool) -> None:
    """Register a tool."""
    ToolRegistry.register(tool)


def get(tool_name: str) -> Optional[BaseTool]:
    """Get a tool by name."""
    return ToolRegistry.get(tool_name)


def list_tools() -> List[str]:
    """List all registered tool names."""
    return ToolRegistry.list_tools()


def list_metadata() -> List[Dict[str, Any]]:
    """List metadata for all tools (for AI agents)."""
    return ToolRegistry.list_metadata()
