"""
Tool runner: build ToolExecutionContext and run tools (execute / resume).

Used by activities to run tools from the tools module with store and logger
bound to the current step. Persists ToolResult to the store after execution.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from tools import ToolExecutionContext, get as get_tool
from tools.tool_result import ToolResult

from .store_adapter import StoreAdapter
from .step_logger import StepLoggerAdapter


def build_tool_context(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    step_id: str,
    config: Optional[Dict[str, Any]] = None,
    input_files: Optional[List[str]] = None,
    step_input: Any = None,
) -> ToolExecutionContext:
    """
    Build ToolExecutionContext with StoreAdapter and StepLoggerAdapter for the given step.
    When input_files is not provided, populates it from store.list_step_artifact_files()["input"].
    step_input is the structured input for this step (from activity kwargs); tools use context.get_step_input().
    """
    store = StoreAdapter(workflow_definition_id, workflow_id, run_id, step_id)
    logger = StepLoggerAdapter(store)
    if input_files is None:
        input_files = [f["name"] for f in store.list_step_artifact_files().get("input", [])]
    else:
        input_files = list(input_files)
    return ToolExecutionContext(
        workflow_definition_id=workflow_definition_id,
        workflow_id=workflow_id,
        run_id=run_id,
        step_id=step_id,
        config=config or {},
        input_files=input_files,
        step_input=step_input,
        store=store,
        logger=logger,
    )


def execute_tool(
    tool_name: str,
    context: ToolExecutionContext,
    step_input: Any = None,
) -> ToolResult:
    """
    Get tool by name, run execute(context), persist result to store, return ToolResult.
    If step_input is None, reads from context.store.read_step_io()["input"].
    """
    tool = get_tool(tool_name)
    if not tool:
        return ToolResult(status="failed", message=f"Unknown tool: {tool_name}")
    result = tool.execute(context)
    _persist_result(context, step_input, result)
    return result


def resume_tool(
    tool_name: str,
    context: ToolExecutionContext,
    interaction_input: Dict[str, Any],
    step_input: Any = None,
) -> ToolResult:
    """
    Get tool by name, run resume(context, interaction_input), persist result to store, return ToolResult.
    """
    tool = get_tool(tool_name)
    if not tool:
        return ToolResult(status="failed", message=f"Unknown tool: {tool_name}")
    result = tool.resume(context, interaction_input)
    _persist_result(context, step_input, result)
    return result


def _persist_result(context: ToolExecutionContext, step_input: Any, result: ToolResult) -> None:
    """Write step I/O to store: keep existing input, set output from result."""
    io = context.store.read_step_io()
    if step_input is not None:
        inp = step_input
    elif io and "input" in io:
        inp = io["input"]
    else:
        inp = None
    out = result.output if result.output is not None else (io.get("output") if io else None)
    context.store.write_step_io(inp, out)
