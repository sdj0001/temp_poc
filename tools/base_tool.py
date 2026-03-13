"""
BaseTool: base class for all executable tools.

Tools define metadata, configuration and input schemas, and implement execute()
and optionally resume() for human-in-the-loop. They do not depend on Temporal;
the engine runs them inside activities.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict

from .tool_context import ToolExecutionContext
from .tool_result import ToolResult


class BaseTool(ABC):
    """
    Base class for every tool. Workflow steps reference tools by name;
    the engine loads the tool from the registry and runs execute() (and resume() when needed).
    """

    name: str = ""
    description: str = ""
    category: str = "tools"  # e.g. "文件", "Excel", "tools" for API/frontend grouping

    def config_schema(self) -> Dict[str, Any]:
        """
        Configuration schema for this tool (used when defining the workflow).
        Return a JSON-serializable dict (e.g. JSON Schema or a simple key/type map).
        """
        return {}

    def input_schema(self) -> Dict[str, Any]:
        """
        Defines required/optional inputs for this tool.
        Return a JSON-serializable dict (e.g. JSON Schema).
        """
        return {}

    @abstractmethod
    def execute(self, context: ToolExecutionContext) -> ToolResult:
        """
        Execute tool logic. Called from a Temporal activity (or other executor).
        May return waiting_interaction to pause for user input; the engine will
        call resume() with the user's response.
        """
        ...

    def resume(self, context: ToolExecutionContext, interaction_input: Dict[str, Any]) -> ToolResult:
        """
        Resume execution after user interaction. Only called when the previous
        execute() (or resume) returned status waiting_interaction.
        Default implementation returns failed (tool does not support resume).
        """
        return ToolResult(
            status="failed",
            message="This tool does not support resume (human-in-the-loop).",
        )

    def metadata(self) -> Dict[str, Any]:
        """
        Metadata suitable for AI agents and discovery: name, description, category,
        input_schema, config_schema. Backend /tools merges this with id=name, category for UI.
        """
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "input_schema": self.input_schema(),
            "config_schema": self.config_schema(),
        }
