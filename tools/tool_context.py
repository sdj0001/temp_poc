"""
ToolExecutionContext and StoreInterface: runtime context for tools with storage and logging abstraction.

Tools receive a ToolExecutionContext from the engine. They use context.store and context.logger
only; they do not touch Temporal or workflow state. The engine builds the context and adapts
the real storage implementation to StoreInterface.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Union


class StoreInterface(Protocol):
    """
    Storage abstraction for tools. The engine implements this by delegating to the
    store module (local or S3). Tools use it to read/write step inputs, outputs,
    and logs without knowing where data lives.

    **Who reads step artifacts**: The Engine (or backend) obtains input / output / log
    for the UI by calling these methods with the current step's identity (engine
    binds workflow_id, run_id, step_id when creating the store adapter). The tools
    module does not provide a separate "get step artifacts" API.
    """

    def read_step_io(self) -> Optional[Dict[str, Any]]:
        """
        Read step input/output for the current step.
        Returns {"input": ..., "output": ...} or None if not yet written.
        """
        ...

    def write_step_io(self, input_val: Any, output_val: Any) -> None:
        """Persist step input and output (e.g. input.json / output.json)."""
        ...

    def get_step_artifact_dir(self, subdir: str) -> Optional[str]:
        """
        Return path (or key) for the step's artifact subdir: "input" or "output".
        For local storage this is an absolute path; for S3 it may be a prefix.
        Creates the dir if needed. Returns None if subdir not allowed.
        """
        ...

    def list_step_artifact_files(self) -> Dict[str, List[Dict[str, str]]]:
        """
        List files in the step's input/ and output/ dirs.
        Returns {"input": [{"name": "a.xlsx"}, ...], "output": [...]}.
        """
        ...

    def write_step_input_file(self, filename: str, content: Union[bytes, str]) -> None:
        """Write a file into the step's input directory (e.g. uploaded files)."""
        ...

    def read_step_input_file(self, filename: str) -> Optional[bytes]:
        """Read a file from the step's input directory. Returns None if missing."""
        ...

    def write_step_output_file(self, filename: str, content: Union[bytes, str]) -> None:
        """Write a file into the step's output directory."""
        ...

    def read_step_output_file(self, filename: str) -> Optional[bytes]:
        """Read a file from the step's output directory. Returns None if missing."""
        ...

    def list_step_log_files(self) -> List[Dict[str, str]]:
        """
        List log files for the current step (e.g. steps/<step_id>/logs/).
        Returns [{"name": "run.log"}, ...]. UI uses this to show step logs.
        """
        ...

    def read_step_log_file(self, filename: str) -> Optional[bytes]:
        """Read a log file from the step's logs directory. Returns None if missing."""
        ...

    def append_step_log(self, line: str, filename: str = "run.log") -> None:
        """Append a line to a step log file. Engine uses this from context.logger handler."""
        ...


class LoggerInterface(Protocol):
    """Minimal logger interface so tools can log without depending on a specific logging implementation."""

    def debug(self, msg: str, *args: Any, **kwargs: Any) -> None:
        ...

    def info(self, msg: str, *args: Any, **kwargs: Any) -> None:
        ...

    def warning(self, msg: str, *args: Any, **kwargs: Any) -> None:
        ...

    def error(self, msg: str, *args: Any, **kwargs: Any) -> None:
        ...


@dataclass
class ToolExecutionContext:
    """
    Runtime context passed to tool.execute() and tool.resume().
    Provides workflow/run/step identifiers, tool config, input files, store, and logger.
    step_input: optional structured input for this step (set by engine from activity kwargs);
    if None, tools may read from store.read_step_io()["input"].
    """

    workflow_definition_id: str
    workflow_id: str
    run_id: str
    step_id: str  # step dir name or logical step id

    config: Dict[str, Any] = field(default_factory=dict)
    input_files: List[str] = field(default_factory=list)  # names of files in step input dir
    step_input: Optional[Any] = None  # structured input for this step (e.g. directory, file_rows)

    store: StoreInterface = field(default_factory=lambda: _NoopStore())
    logger: LoggerInterface = field(default_factory=lambda: _NoopLogger())

    def get_step_input(self) -> Any:
        """Step input: from context if set, else from store.read_step_io()['input']."""
        if self.step_input is not None:
            return self.step_input
        io = self.store.read_step_io()
        return (io or {}).get("input") if io else None

    def with_step_id(self, step_id: str) -> "ToolExecutionContext":
        """Return a new context with a different step_id (e.g. for chained steps)."""
        return ToolExecutionContext(
            workflow_definition_id=self.workflow_definition_id,
            workflow_id=self.workflow_id,
            run_id=self.run_id,
            step_id=step_id,
            config=dict(self.config),
            input_files=list(self.input_files),
            step_input=self.step_input,
            store=self.store,
            logger=self.logger,
        )


class _NoopStore:
    """Placeholder store when engine does not inject one; all methods no-op or return empty/None."""

    def read_step_io(self) -> Optional[Dict[str, Any]]:
        return None

    def write_step_io(self, input_val: Any, output_val: Any) -> None:
        pass

    def get_step_artifact_dir(self, subdir: str) -> Optional[str]:
        return None

    def list_step_artifact_files(self) -> Dict[str, List[Dict[str, str]]]:
        return {"input": [], "output": []}

    def write_step_input_file(self, filename: str, content: Union[bytes, str]) -> None:
        pass

    def read_step_input_file(self, filename: str) -> Optional[bytes]:
        return None

    def write_step_output_file(self, filename: str, content: Union[bytes, str]) -> None:
        pass

    def read_step_output_file(self, filename: str) -> Optional[bytes]:
        return None

    def list_step_log_files(self) -> List[Dict[str, str]]:
        return []

    def read_step_log_file(self, filename: str) -> Optional[bytes]:
        return None

    def append_step_log(self, line: str, filename: str = "run.log") -> None:
        pass


class _NoopLogger:
    def debug(self, msg: str, *args: Any, **kwargs: Any) -> None:
        pass

    def info(self, msg: str, *args: Any, **kwargs: Any) -> None:
        pass

    def warning(self, msg: str, *args: Any, **kwargs: Any) -> None:
        pass

    def error(self, msg: str, *args: Any, **kwargs: Any) -> None:
        pass
