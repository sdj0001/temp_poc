"""
Tools module: executable capabilities for workflow steps.

Tools are independent of Temporal. The workflow engine loads tools from the registry
and runs them inside activities. Tools support normal execution, human-in-the-loop
interaction, resumable execution, and configuration-driven behavior.

Usage:
    tool = ToolRegistry.get("zip_extract")
    result = tool.execute(context)
    if result.is_waiting_interaction():
        # engine pauses; after user input:
        result = tool.resume(context, interaction_input)

Who obtains input / output / log / meta for the UI (Engine responsibility):
    The Engine (or backend API) obtains these; the tools module only defines the
    contracts (StoreInterface, ToolResult, ToolRegistry). Do not add a "get step
    artifacts" API in tools; the Engine has the store and step identity.

    - Step input:   Engine reads from Store (read_step_io()["input"],
                    list_step_artifact_files()["input"]).
    - Step output:  Engine reads from Store (read_step_io()["output"],
                    list_step_artifact_files()["output"]). Engine also persists
                    ToolResult.output / output_files into the store after execution.
    - Step log:     Engine reads from Store (list_step_log_files(),
                    read_step_log_file(name)). Engine must route context.logger
                    to store.append_step_log() during tool execution.
    - Tool meta:    Engine obtains from ToolRegistry (get(step.tool).metadata() or
                    list_metadata()). Used to show tool name, description,
                    input_schema, config_schema in the UI.
"""
from __future__ import annotations

from .base_tool import BaseTool
from .builtins import ApprovalTool, FileUploadTool, ZipExtractTool
from .workflow_tools import (
    CopyDirectoryTool,
    ExcelToPdfTool,
    ListExcelFilesTool,
    ReadExcelCellTool,
    RenameFilesByNameTool,
    ZipFilesTool,
)
from .interaction_schema import (
    TYPE_APPROVAL,
    TYPE_FILE_UPLOAD,
    TYPE_FORM,
    ToolInteractionSchema,
)
from .tool_context import LoggerInterface, StoreInterface, ToolExecutionContext
from .tool_registry import (
    ToolRegistry,
    get,
    list_metadata,
    list_tools,
    register,
)
from .tool_result import (
    STATUS_FAILED,
    STATUS_SUCCESS,
    STATUS_WAITING_INTERACTION,
    ToolResult,
)


def _register_builtins() -> None:
    """Register built-in tools so they are available by name."""
    register(FileUploadTool())
    register(ZipExtractTool())
    register(ApprovalTool())


def _register_workflow_tools() -> None:
    """Register workflow tools (fund-package and similar). Step-specific behavior via params in workflow definition."""
    register(CopyDirectoryTool())
    register(ListExcelFilesTool())
    register(ReadExcelCellTool())
    register(RenameFilesByNameTool())
    register(ExcelToPdfTool())
    register(ZipFilesTool())


_register_builtins()
_register_workflow_tools()


__all__ = [
    "BaseTool",
    "ToolExecutionContext",
    "ToolResult",
    "ToolRegistry",
    "ToolInteractionSchema",
    "StoreInterface",
    "LoggerInterface",
    "FileUploadTool",
    "ZipExtractTool",
    "ApprovalTool",
    "CopyDirectoryTool",
    "ListExcelFilesTool",
    "ReadExcelCellTool",
    "RenameFilesByNameTool",
    "ExcelToPdfTool",
    "ZipFilesTool",
    "register",
    "get",
    "list_tools",
    "list_metadata",
    "STATUS_SUCCESS",
    "STATUS_FAILED",
    "STATUS_WAITING_INTERACTION",
    "TYPE_APPROVAL",
    "TYPE_FORM",
    "TYPE_FILE_UPLOAD",
]
