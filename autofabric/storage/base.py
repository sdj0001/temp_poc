"""
Abstract storage layer: workflow config/templates and run step I/O.

All storage access goes through this interface. The concrete implementation (local dir, S3, etc.)
can be switched without changing run_store, backend, or activities. Call get_storage() to obtain
the current implementation; use set_storage() in tests or to switch to S3.

Logical layout (implementation-dependent; local example):
  workflow-definitions/<id>/<version>/   -- definition.yaml, steps.yaml, config.json, templates/
  workflow-runs/<def_id>/<workflow_id>/<run_id>/  -- run_metadata.json, steps/<step>/{input,output,logs}, output/
  workflows/{workflow_name}/              -- legacy: run_mapping.json etc.
  runs/{workflow_name}/{run_id}/          -- legacy per-run data
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol


class WorkflowStorage(Protocol):
    """Workflow-scoped storage: config and template files under workflows/{workflow_name}/."""

    def read_workflow_file(self, workflow_name: str, relative_path: str) -> Optional[bytes]:
        """Read a file under workflows/{workflow_name}/{relative_path}. Returns None if missing."""
        ...

    def write_workflow_file(self, workflow_name: str, relative_path: str, content: bytes) -> None:
        """Write a file under workflows/{workflow_name}/{relative_path}."""
        ...

    def list_workflow_files(self, workflow_name: str, prefix: str = "") -> List[str]:
        """List relative paths under workflows/{workflow_name}/, optionally with prefix."""
        ...


class RunStorage(Protocol):
    """Run/step-scoped storage under runs/{workflow_name}/{run_id}/."""

    def get_run_dir(self, workflow_name: str, run_id: str, subdir: str) -> Optional[str]:
        """
        Return path for run-level input or output dir: runs/{workflow_name}/{run_id}/input|output.
        Creates dir if needed. Returns None if subdir not allowed (only 'input', 'output').
        """
        ...

    def write_step_io(
        self,
        workflow_name: str,
        run_id: str,
        step_id: str,
        input_val: Any,
        output_val: Any,
    ) -> None:
        """Persist step input/output. Must not delete; supports rerun of any step."""
        ...

    def read_step_io(
        self, workflow_name: str, run_id: str, step_id: str
    ) -> Optional[Dict[str, Any]]:
        """Read step input/output. Returns None if missing. Dict has 'input' and 'output' keys."""
        ...

    def get_step_artifact_dir(
        self, workflow_name: str, run_id: str, step_id: str, subdir: str
    ) -> Optional[str]:
        """
        Return a path/key for step artifact subdir (e.g. 'input' or 'output').
        For local: absolute path to directory (created if needed).
        """
        ...

    def get_run_upload_dir(self, workflow_name: str, run_id: str, subdir: str) -> Optional[str]:
        """
        Return path for this run's upload area: runs/{workflow_name}/{run_id}/upload/input or upload/work.
        Used for pre-start uploads (e.g. prepare-start flow). Creates dir if needed.
        """
        ...

    def copy_upload_to_run(self, workflow_name: str, run_id: str) -> None:
        """
        Copy this run's upload area into run dirs: upload/input -> run/input, upload/work -> run/output.
        Call after workflow start so the run owns the data.
        """
        ...

    def get_staging_dir(self, workflow_name: str, subdir: str) -> Optional[str]:
        """
        Legacy: staging under workflows/{workflow_name}/staging. Prefer get_run_upload_dir for new runs.
        """
        ...

    def copy_staging_to_run(self, workflow_name: str, run_id: str) -> None:
        """
        Legacy: copy workflows/{workflow_name}/staging into run dirs. Prefer copy_upload_to_run.
        """
        ...

    def list_step_artifact_files(
        self, workflow_name: str, run_id: str, step_id: str
    ) -> Dict[str, List[Dict[str, str]]]:
        """
        List files in step's input/ and output/ dirs. Returns {"input": [{"name": "a.xlsx"}, ...], "output": [...]}.
        """
        ...


class Storage(WorkflowStorage, RunStorage, ABC):
    """Unified storage interface: workflow + run/step. All workflow keys are workflow_name (workflow kind name)."""

    def get_root(self) -> Optional[Path]:
        """Return store root path if applicable (e.g. local filesystem). Used for index file etc."""
        return None

    @abstractmethod
    def read_workflow_file(self, workflow_name: str, relative_path: str) -> Optional[bytes]:
        pass

    @abstractmethod
    def write_workflow_file(self, workflow_name: str, relative_path: str, content: bytes) -> None:
        pass

    @abstractmethod
    def list_workflow_files(self, workflow_name: str, prefix: str = "") -> List[str]:
        pass

    @abstractmethod
    def write_step_io(
        self,
        workflow_name: str,
        run_id: str,
        step_id: str,
        input_val: Any,
        output_val: Any,
    ) -> None:
        pass

    @abstractmethod
    def read_step_io(
        self, workflow_name: str, run_id: str, step_id: str
    ) -> Optional[Dict[str, Any]]:
        pass

    @abstractmethod
    def get_step_artifact_dir(
        self, workflow_name: str, run_id: str, step_id: str, subdir: str
    ) -> Optional[str]:
        pass

    def get_run_upload_dir(self, workflow_name: str, run_id: str, subdir: str) -> Optional[str]:
        return None

    def copy_upload_to_run(self, workflow_name: str, run_id: str) -> None:
        pass

    @abstractmethod
    def get_staging_dir(self, workflow_name: str, subdir: str) -> Optional[str]:
        pass

    @abstractmethod
    def get_run_dir(self, workflow_name: str, run_id: str, subdir: str) -> Optional[str]:
        pass

    @abstractmethod
    def copy_staging_to_run(self, workflow_name: str, run_id: str) -> None:
        pass

    @abstractmethod
    def list_step_artifact_files(
        self, workflow_name: str, run_id: str, step_id: str
    ) -> Dict[str, List[Dict[str, str]]]:
        pass

    # --- Index (workflow_index.json etc.): abstract so S3 can use keys like _index/workflow_index.json ---
    def read_index_file(self, filename: str) -> Optional[bytes]:
        """Read a file from the store index area. Local: root/filename; S3: e.g. _index/filename. Returns None if missing."""
        return None

    def write_index_file(self, filename: str, content: bytes) -> None:
        """Write a file to the store index area. No-op if implementation does not support (e.g. read-only)."""
        pass

    # --- Workflow definitions (workflow-definitions/<id>/<version>/) ---
    def load_workflow_definition(
        self, workflow_definition_id: str, version: str = "v1"
    ) -> Dict[str, Any]:
        """Load definition + steps + config. Returns dict with workflow_definition_id, version, definition, steps, config, templates_dir."""
        return {
            "workflow_definition_id": workflow_definition_id,
            "version": version,
            "definition": {},
            "steps": [],
            "config": {},
            "templates_dir": None,
        }

    def get_step_dir_name_for_activity(
        self, workflow_definition_id: str, activity_id: str, version: str = "v1"
    ) -> Optional[str]:
        """Resolve activity_id to step dir name (e.g. 02_list_excel_files). Returns None if not found."""
        return None

    # --- Workflow runs (workflow-runs/<def_id>/<workflow_id>/<run_id>/) ---
    def create_run_dir(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
        initial_parameters: Optional[Dict[str, Any]] = None,
        workflow_version: str = "v1",
        trigger: str = "manual",
    ) -> Optional[str]:
        """Create run directory structure and metadata. Returns run dir path (or prefix) if supported, else None."""
        return None

    def get_run_metadata(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Read run_metadata.json. Returns None if run or file missing."""
        return None

    def update_run_metadata(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
        updates: Dict[str, Any],
    ) -> None:
        """Merge updates into run_metadata.json. No-op if not supported."""
        pass

    def get_step_metadata(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
        step_dir_name: str,
    ) -> Optional[Dict[str, Any]]:
        """Read step_metadata.json for a step. Returns None if missing."""
        return None

    def update_step_metadata(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
        step_dir_name: str,
        updates: Dict[str, Any],
    ) -> None:
        """Merge updates into step_metadata.json. No-op if not supported."""
        pass

    def get_run_dir_path(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
    ) -> Optional[str]:
        """Return path or prefix for the run directory. Local: absolute path; S3: prefix. None if not supported."""
        return None

    def write_step_io_to_run(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
        step_dir_name: str,
        input_val: Any,
        output_val: Any,
    ) -> None:
        """Write step input/output into workflow-runs step dir (input.json, output.json). No-op if not supported."""
        pass

    def read_step_io_from_run(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
        step_dir_name: str,
    ) -> Optional[Dict[str, Any]]:
        """Read step input/output from workflow-runs step dir. Returns {'input': ..., 'output': ...} or None."""
        return None

    def archive_files_to_step_dir(
        self,
        workflow_name: str,
        run_id: str,
        step_id: str,
        subdir: str,
        file_paths: List[str],
    ) -> None:
        """Copy files into step's input/ or output/ artifact directory for archival.

        Args:
            subdir: "input" or "output"
            file_paths: list of absolute file (or directory) paths to copy
        Skips paths that do not exist. No-op if not supported by implementation.
        """
        pass

    def read_legacy_step_io(
        self, workflow_id: str, run_id: str, activity_id: str
    ) -> Optional[Dict[str, Any]]:
        """Read step I/O from legacy path (e.g. work/_runs/...). Returns None if not found or not supported."""
        return None
