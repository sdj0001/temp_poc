"""
ToolResult: standard return type for all tools.

Tools must not return raw values; they return a ToolResult so the engine can
handle success, failure, and waiting_interaction uniformly.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class ToolResult:
    """
    Result of executing or resuming a tool.

    status:
        - "success": step completed successfully.
        - "failed": step failed; message may contain error details.
        - "waiting_interaction": step is paused; engine shows UI from interaction_schema
          and will call tool.resume(context, interaction_input) when the user submits.

    **Step artifacts for UI**: The Engine (not the tools module) obtains input / output
    / log from the Store and tool meta from ToolRegistry. The tool only returns output
    and output_files here; the engine persists them to the store so the UI can read
    everything from the store/API.
    """

    status: str  # "success" | "failed" | "waiting_interaction"
    message: Optional[str] = None
    output_files: List[str] = field(default_factory=list)
    interaction_schema: Optional[Dict[str, Any]] = None
    output: Optional[Dict[str, Any]] = None  # optional structured output for downstream steps

    def is_success(self) -> bool:
        return self.status == "success"

    def is_failed(self) -> bool:
        return self.status == "failed"

    def is_waiting_interaction(self) -> bool:
        return self.status == "waiting_interaction"

    def to_dict(self) -> Dict[str, Any]:
        """JSON-serializable representation for logging and engine use."""
        d: Dict[str, Any] = {"status": self.status}
        if self.message is not None:
            d["message"] = self.message
        if self.output_files:
            d["output_files"] = list(self.output_files)
        if self.interaction_schema is not None:
            d["interaction_schema"] = self.interaction_schema
        if self.output is not None:
            d["output"] = self.output
        return d


# Status constants for convenience
STATUS_SUCCESS = "success"
STATUS_FAILED = "failed"
STATUS_WAITING_INTERACTION = "waiting_interaction"
