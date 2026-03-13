"""
StoreAdapter: implements tools.StoreInterface by delegating to autofabric storage.

The engine creates one adapter per step execution, bound to (workflow_definition_id,
workflow_id, run_id, step_id). Tools use context.store without knowing whether
storage is local or S3; the adapter calls get_storage() and the workflow-runs layout.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from autofabric.storage import get_storage


class StoreAdapter:
    """
    Implements tools.StoreInterface by delegating to autofabric storage.
    Bound to a single step: (workflow_definition_id, workflow_id, run_id, step_id).
    """

    def __init__(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
        step_id: str,
    ):
        self._workflow_definition_id = workflow_definition_id
        self._workflow_id = workflow_id
        self._run_id = run_id
        self._step_id = step_id

    def _storage(self):
        return get_storage()

    def _step_dir(self, subdir: Optional[str] = None) -> Optional[Path]:
        """Return Path to steps/<step_id> or steps/<step_id>/<subdir>. None if run dir not available."""
        run_dir = self._storage().get_run_dir_path(
            self._workflow_definition_id,
            self._workflow_id,
            self._run_id,
        )
        if not run_dir:
            return None
        base = Path(run_dir) / "steps" / self._step_id
        return base / subdir if subdir else base

    def read_step_io(self) -> Optional[Dict[str, Any]]:
        return self._storage().read_step_io_from_run(
            self._workflow_definition_id,
            self._workflow_id,
            self._run_id,
            self._step_id,
        )

    def write_step_io(self, input_val: Any, output_val: Any) -> None:
        self._storage().write_step_io_to_run(
            self._workflow_definition_id,
            self._workflow_id,
            self._run_id,
            self._step_id,
            input_val,
            output_val,
        )

    def get_step_artifact_dir(self, subdir: str) -> Optional[str]:
        if subdir not in ("input", "output"):
            return None
        step_dir = self._step_dir(subdir)
        if not step_dir:
            return None
        step_dir.mkdir(parents=True, exist_ok=True)
        return str(step_dir.resolve())

    def list_step_artifact_files(self) -> Dict[str, List[Dict[str, str]]]:
        result: Dict[str, List[Dict[str, str]]] = {"input": [], "output": []}
        for subdir in ("input", "output"):
            step_dir = self._step_dir(subdir)
            if not step_dir or not step_dir.is_dir():
                continue
            for p in sorted(step_dir.iterdir()):
                if p.is_file():
                    result[subdir].append({"name": p.name})
        return result

    def write_step_input_file(self, filename: str, content: Union[bytes, str]) -> None:
        if not filename or "/" in filename or "\\" in filename or filename in (".", ".."):
            return
        step_dir = self._step_dir("input")
        if not step_dir:
            return
        step_dir.mkdir(parents=True, exist_ok=True)
        path = (step_dir / filename).resolve()
        try:
            path.relative_to(step_dir.resolve())
        except ValueError:
            return
        if isinstance(content, str):
            content = content.encode("utf-8")
        path.write_bytes(content)

    def read_step_input_file(self, filename: str) -> Optional[bytes]:
        if not filename or "/" in filename or "\\" in filename:
            return None
        step_dir = self._step_dir("input")
        if not step_dir:
            return None
        path = (step_dir / filename).resolve()
        try:
            path.relative_to(step_dir.resolve())
        except ValueError:
            return None
        if not path.is_file():
            return None
        return path.read_bytes()

    def write_step_output_file(self, filename: str, content: Union[bytes, str]) -> None:
        if not filename or "/" in filename or "\\" in filename or filename in (".", ".."):
            return
        step_dir = self._step_dir("output")
        if not step_dir:
            return
        step_dir.mkdir(parents=True, exist_ok=True)
        path = (step_dir / filename).resolve()
        try:
            path.relative_to(step_dir.resolve())
        except ValueError:
            return
        if isinstance(content, str):
            content = content.encode("utf-8")
        path.write_bytes(content)

    def _logs_dir(self) -> Optional[Path]:
        return self._step_dir("logs")

    def read_step_output_file(self, filename: str) -> Optional[bytes]:
        if not filename or "/" in filename or "\\" in filename:
            return None
        step_dir = self._step_dir("output")
        if not step_dir:
            return None
        path = (step_dir / filename).resolve()
        try:
            path.relative_to(step_dir.resolve())
        except ValueError:
            return None
        if not path.is_file():
            return None
        return path.read_bytes()

    def list_step_log_files(self) -> List[Dict[str, str]]:
        logs_dir = self._logs_dir()
        if not logs_dir or not logs_dir.is_dir():
            return []
        return [{"name": p.name} for p in sorted(logs_dir.iterdir()) if p.is_file()]

    def read_step_log_file(self, filename: str) -> Optional[bytes]:
        if not filename or "/" in filename or "\\" in filename:
            return None
        logs_dir = self._logs_dir()
        if not logs_dir:
            return None
        path = (logs_dir / filename).resolve()
        try:
            path.relative_to(logs_dir.resolve())
        except ValueError:
            return None
        if not path.is_file():
            return None
        return path.read_bytes()

    def append_step_log(self, line: str, filename: str = "run.log") -> None:
        if not filename or "/" in filename or "\\" in filename or filename in (".", ".."):
            return
        logs_dir = self._logs_dir()
        if not logs_dir:
            return
        logs_dir.mkdir(parents=True, exist_ok=True)
        path = (logs_dir / filename).resolve()
        try:
            path.relative_to(logs_dir.resolve())
        except ValueError:
            return
        with path.open("a", encoding="utf-8") as f:
            f.write(line if line.endswith("\n") else line + "\n")
