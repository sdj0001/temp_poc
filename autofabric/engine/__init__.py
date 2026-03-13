"""
Engine layer: adapts store and tools for use by Temporal activities.

Integration (store + tools + engine):
- Store: autofabric.storage (get_storage()) and autofabric.store.runs (workflow-runs layout).
- Tools: temporal/tools (BaseTool, ToolRegistry, StoreInterface). No Temporal dependency.
- Engine: StoreAdapter implements tools.StoreInterface → storage.read_step_io_from_run,
  write_step_io_to_run, get_run_dir_path + steps/<step_id>/{input,output,logs}.
  StepLoggerAdapter implements tools.LoggerInterface → store.append_step_log.
  Activities execute_tool_activity / resume_tool_activity call build_tool_context + execute_tool
  / resume_tool and persist ToolResult to the store.
- Backend: reads step input/output via existing run_store and storage; reads step logs via
  GET .../steps/{step_id}/logs and .../logs/{name}; tool meta from GET /tools (merged
  autofabric.tools + tools.ToolRegistry.list_metadata()).
"""
from __future__ import annotations

from .store_adapter import StoreAdapter
from .step_logger import StepLoggerAdapter
from .tool_runner import build_tool_context, execute_tool, resume_tool

__all__ = [
    "StoreAdapter",
    "StepLoggerAdapter",
    "build_tool_context",
    "execute_tool",
    "resume_tool",
]
