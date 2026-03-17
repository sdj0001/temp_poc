"""
Local directory implementation of the storage layer.
Root is configurable: AUTOFABRIC_STORAGE_ROOT (or AUTOFABRIC_BASE/store) is the store root.

Layout under root (store):
  workflow-definitions/<workflow_definition_id>/<version>/  -- definition.yaml, steps.yaml, config.json, templates/
  workflow-runs/<workflow_definition_id>/<workflow_id>/<run_id>/  -- run_metadata.json, steps/<step>/{input,output,logs}, output/
  workflows/{workflow_name}/        -- legacy: workflow config, run_mapping.json
  runs/{workflow_name}/{run_id}/   -- legacy: per-run data (used when run not in workflow-runs)
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from autofabric.storage.base import Storage


def _storage_root() -> Path:
    """Store root: AUTOFABRIC_STORAGE_ROOT, or AUTOFABRIC_BASE/store, or temporal/store."""
    explicit = os.environ.get("AUTOFABRIC_STORAGE_ROOT")
    if explicit:
        return Path(explicit).resolve()
    base = os.environ.get("AUTOFABRIC_BASE")
    if base:
        return Path(base).resolve() / "store"
    return Path(__file__).resolve().parent.parent.parent / "store"


def _safe_path_component(s: str) -> str:
    """Safe for use as path segment; avoid traversal."""
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in str(s)) or "step"

def _zero_pad_digit(s: str) -> str:
        """若 s 为一位数字（如 '9'），返回两位字符串（如 '09'）；否则返回原字符串。"""
        s = str(s).strip()
        if len(s) == 1 and s.isdigit():
            return f"0{s}"
        return s

class LocalDirStorage(Storage):
    """Storage backed by a local directory. Root is the store root (e.g. .../store)."""

    def __init__(self, root: Optional[Path] = None):
        self._root = (root or _storage_root()).resolve()

    def get_root(self) -> Path:
        return self._root

    def _workflows_dir(self, workflow_name: str) -> Path:
        return self._root / "workflows" / _safe_path_component(workflow_name)

    def _run_dir_legacy(self, workflow_name: str, run_id: str) -> Path:
        return (
            self._root
            / "runs"
            / _safe_path_component(workflow_name)
            / _safe_path_component(run_id)
        )

    def _run_dir(self, workflow_name: str, run_id: str) -> Path:
        """Return run directory; prefer workflow-runs when runs.json maps this run_id."""
        wf_runs = self._root / "workflow-runs" / _safe_path_component(workflow_name)
        runs_index = wf_runs / "runs.json"
        if runs_index.is_file():
            try:
                data = json.loads(runs_index.read_text(encoding="utf-8"))
                wf_business = (data or {}).get(run_id)
                if wf_business:
                    path = wf_runs / _safe_path_component(wf_business) / _safe_path_component(run_id)
                    if path.is_dir():
                        return path
            except (json.JSONDecodeError, OSError):
                pass
        return self._run_dir_legacy(workflow_name, run_id)

    def _resolve_step_dir_name(self, run_dir: Path, step_id: str) -> Optional[str]:
        """Resolve step_id (e.g. list_excel_files) to step dir name (e.g. 02_list_excel_files)."""
        steps_dir = run_dir / "steps"
        if not steps_dir.is_dir():
            return None
        safe = _safe_path_component(step_id)
        if (steps_dir / safe).is_dir():
            return safe
        for d in steps_dir.iterdir():
            if d.is_dir() and (d.name == step_id or d.name.startswith(_zero_pad_digit(step_id) + "_")):
                return d.name
        return None

    def _run_step_dir(self, workflow_name: str, run_id: str, step_id: str) -> Path:
        run_dir = self._run_dir(workflow_name, run_id)
        if (run_dir / "steps").is_dir():
            resolved = self._resolve_step_dir_name(run_dir, step_id)
            print(f"resolved: {resolved}")
            if resolved:
                return run_dir / "steps" / resolved
        return run_dir / _safe_path_component(step_id)

    def read_workflow_file(self, workflow_name: str, relative_path: str) -> Optional[bytes]:
        base = self._workflows_dir(workflow_name)
        path = (base / relative_path).resolve()
        if not path.is_file():
            return None
        try:
            path.relative_to(base)
        except ValueError:
            return None
        try:
            return path.read_bytes()
        except OSError:
            return None

    def write_workflow_file(self, workflow_name: str, relative_path: str, content: bytes) -> None:
        base = self._workflows_dir(workflow_name)
        path = (base / relative_path).resolve()
        try:
            path.relative_to(base)
        except ValueError:
            raise ValueError("relative_path must stay under workflow dir")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def list_workflow_files(self, workflow_name: str, prefix: str = "") -> List[str]:
        base = self._workflows_dir(workflow_name)
        if not base.is_dir():
            return []
        out: List[str] = []
        for p in base.rglob("*"):
            if not p.is_file():
                continue
            try:
                rel = p.relative_to(base)
            except ValueError:
                continue
            rel_str = str(rel).replace("\\", "/")
            if prefix and not rel_str.startswith(prefix):
                continue
            out.append(rel_str)
        return sorted(out)

    @staticmethod
    def _serialize(obj: Any) -> Any:
        if obj is None or isinstance(obj, (str, int, float, bool)):
            return obj
        if isinstance(obj, (list, tuple)):
            return [LocalDirStorage._serialize(x) for x in obj]
        if isinstance(obj, dict):
            return {str(k): LocalDirStorage._serialize(v) for k, v in obj.items()}
        return str(obj)

    def write_step_io(
        self,
        workflow_name: str,
        run_id: str,
        step_id: str,
        input_val: Any,
        output_val: Any,
    ) -> None:
        step_dir = self._run_step_dir(workflow_name, run_id, step_id)
        step_dir.mkdir(parents=True, exist_ok=True)
        (step_dir / "input").mkdir(exist_ok=True)
        (step_dir / "output").mkdir(exist_ok=True)
        input_path = step_dir / "input.json"
        output_path = step_dir / "output.json"
        with open(input_path, "w", encoding="utf-8") as f:
            json.dump(self._serialize(input_val), f, ensure_ascii=False, indent=2, default=str)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(self._serialize(output_val), f, ensure_ascii=False, indent=2, default=str)

    def read_step_io(
        self, workflow_name: str, run_id: str, step_id: str
    ) -> Optional[Dict[str, Any]]:
        step_dir = self._run_step_dir(workflow_name, run_id, step_id)
        input_path = step_dir / "input.json"
        output_path = step_dir / "output.json"
        # Prefer combined read; support legacy single io.json for migration
        io_path = step_dir / "io.json"
        if io_path.is_file():
            try:
                return json.loads(io_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        inp: Any = None
        out: Any = None
        if input_path.is_file():
            try:
                inp = json.load(input_path.open("r", encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        if output_path.is_file():
            try:
                out = json.load(output_path.open("r", encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        if inp is None and out is None:
            return None
        return {"input": inp, "output": out}

    def get_step_artifact_dir(
        self, workflow_name: str, run_id: str, step_id: str, subdir: str
    ) -> Optional[str]:
        """Return absolute path to step's input/ or output/ dir; create if needed."""
        if subdir not in ("input", "output"):
            return None
        step_dir = self._run_step_dir(workflow_name, run_id, step_id)
        artifact_dir = step_dir / subdir
        artifact_dir.mkdir(parents=True, exist_ok=True)
        return str(artifact_dir.resolve())

    def list_step_artifact_files(
        self, workflow_name: str, run_id: str, step_id: str
    ) -> Dict[str, List[Dict[str, str]]]:
        """List file names in step's input/ and output/ dirs (flat, no recursion)."""
        result: Dict[str, List[Dict[str, str]]] = {"input": [], "output": []}
        for subdir in ("input", "output"):
            dir_path = self.get_step_artifact_dir(workflow_name, run_id, step_id, subdir)
            if not dir_path:
                continue
            p = Path(dir_path)
            if not p.is_dir():
                continue
            for item in sorted(p.iterdir()):
                if item.is_file():
                    result[subdir].append({"name": item.name})
        return result

    def archive_files_to_step_dir(
        self,
        workflow_name: str,
        run_id: str,
        step_id: str,
        subdir: str,
        file_paths: List[str],
    ) -> None:
        """Copy files into step's input/ or output/ artifact directory."""
        target_dir_str = self.get_step_artifact_dir(workflow_name, run_id, step_id, subdir)
        print(f"file_paths: {file_paths}")
        print(f"target_dir_str: {target_dir_str}")
        if not target_dir_str:
            return
        target = Path(target_dir_str)
        for fp in file_paths:
            if not fp:
                continue
            src = Path(fp)
            if not src.exists():
                continue
            dest = target / src.name
            try:
                if src.is_dir():
                    if dest.exists():
                        shutil.copytree(src, dest, dirs_exist_ok=True)
                    else:
                        shutil.copytree(src, dest)
                else:
                    shutil.copy2(src, dest)
            except OSError:
                pass

    def get_run_upload_dir(self, workflow_name: str, run_id: str, subdir: str) -> Optional[str]:
        """Create and return this run's upload dir: runs/{workflow_name}/{run_id}/upload/input or upload/work."""
        if subdir not in ("input", "work"):
            return None
        d = self._run_dir(workflow_name, run_id) / "upload" / subdir
        d.mkdir(parents=True, exist_ok=True)
        return str(d.resolve())

    def copy_upload_to_run(self, workflow_name: str, run_id: str) -> None:
        """Copy runs/{workflow_name}/{run_id}/upload/input -> run/input, upload/work -> run/output."""
        upload_input = self.get_run_upload_dir(workflow_name, run_id, "input")
        upload_work = self.get_run_upload_dir(workflow_name, run_id, "work")
        run_input = self.get_run_dir(workflow_name, run_id, "input")
        run_output = self.get_run_dir(workflow_name, run_id, "output")
        if not run_input or not run_output:
            return
        for src_dir, dst_dir in [(upload_input, run_input), (upload_work, run_output)]:
            if not src_dir or not dst_dir:
                continue
            src = Path(src_dir)
            dst = Path(dst_dir)
            if src.is_dir():
                for item in src.iterdir():
                    dest = dst / item.name
                    if item.is_dir():
                        shutil.copytree(item, dest, dirs_exist_ok=True)
                    else:
                        shutil.copy2(item, dest)

    def get_staging_dir(self, workflow_name: str, subdir: str) -> Optional[str]:
        """Legacy: workflow-level staging under workflows/{workflow_name}/staging/."""
        if subdir not in ("input", "work"):
            return None
        base = self._workflows_dir(workflow_name)
        staging = base / "staging" / subdir
        staging.mkdir(parents=True, exist_ok=True)
        return str(staging.resolve())

    def get_run_dir(self, workflow_name: str, run_id: str, subdir: str) -> Optional[str]:
        """Create and return run-level input or output dir. Uses workflow-runs path when available."""
        if subdir not in ("input", "output"):
            return None
        run_dir = self._run_dir(workflow_name, run_id)
        d = run_dir / subdir
        d.mkdir(parents=True, exist_ok=True)
        return str(d.resolve())

    def copy_staging_to_run(self, workflow_name: str, run_id: str) -> None:
        """Legacy: copy workflows/{workflow_name}/staging into run dirs."""
        staging_input = self.get_staging_dir(workflow_name, "input")
        staging_work = self.get_staging_dir(workflow_name, "work")
        run_input = self.get_run_dir(workflow_name, run_id, "input")
        run_output = self.get_run_dir(workflow_name, run_id, "output")
        if not run_input or not run_output:
            return
        src_in = Path(staging_input) if staging_input else Path()
        src_work = Path(staging_work) if staging_work else Path()
        dst_in = Path(run_input)
        dst_out = Path(run_output)
        if src_in.is_dir():
            for item in src_in.iterdir():
                dest = dst_in / item.name
                if item.is_dir():
                    shutil.copytree(item, dest, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dest)
        if src_work.is_dir():
            for item in src_work.iterdir():
                dest = dst_out / item.name
                if item.is_dir():
                    shutil.copytree(item, dest, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dest)

    def copy_staging_to_first_step_input(
        self, workflow_name: str, run_id: str, first_step_id: str = "list_excel_files"
    ) -> Optional[str]:
        """Copy run's upload/input to first step input dir; return that dir path. If no upload, return step input dir."""
        upload_input = self.get_run_upload_dir(workflow_name, run_id, "input")
        step_input_dir = self.get_step_artifact_dir(workflow_name, run_id, first_step_id, "input")
        if not step_input_dir:
            return None
        if upload_input:
            src = Path(upload_input)
            dst = Path(step_input_dir)
            if src.is_dir():
                for item in src.iterdir():
                    dest = dst / item.name
                    if item.is_dir():
                        shutil.copytree(item, dest, dirs_exist_ok=True)
                    else:
                        shutil.copy2(item, dest)
        return step_input_dir

    # --- Storage interface: index, workflow definitions, run metadata (delegate to store package) ---
    def _index_path(self, filename: str) -> Optional[Path]:
        """Resolve index file path; reject path traversal. Returns None if invalid."""
        if not filename or ".." in filename or "/" in filename or "\\" in filename:
            return None
        path = (self._root / filename).resolve()
        try:
            path.relative_to(self._root)
        except ValueError:
            return None
        return path

    def read_index_file(self, filename: str) -> Optional[bytes]:
        path = self._index_path(filename)
        if not path or not path.is_file():
            return None
        try:
            return path.read_bytes()
        except OSError:
            return None

    def write_index_file(self, filename: str, content: bytes) -> None:
        path = self._index_path(filename)
        if not path:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def load_workflow_definition(
        self, workflow_definition_id: str, version: str = "v1"
    ) -> Dict[str, Any]:
        from autofabric.store.definitions import load_workflow_definition as load_def
        return load_def(workflow_definition_id, version, root=self._root)

    def get_step_dir_name_for_activity(
        self, workflow_definition_id: str, activity_id: str, version: str = "v1"
    ) -> Optional[str]:
        from autofabric.store.definitions import get_step_dir_name_for_activity as get_step_dir
        return get_step_dir(workflow_definition_id, activity_id, version=version, root=self._root)

    def create_run_dir(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
        initial_parameters: Optional[Dict[str, Any]] = None,
        workflow_version: str = "v1",
        trigger: str = "manual",
    ) -> Optional[str]:
        from autofabric.store.runs import create_run_dir as create_run
        return create_run(
            workflow_definition_id,
            workflow_id,
            run_id,
            initial_parameters=initial_parameters,
            workflow_version=workflow_version,
            trigger=trigger,
            root=self._root,
        )

    def get_run_metadata(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
    ) -> Optional[Dict[str, Any]]:
        from autofabric.store.runs import get_run_metadata as get_meta
        return get_meta(workflow_definition_id, workflow_id, run_id, root=self._root)

    def update_run_metadata(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
        updates: Dict[str, Any],
    ) -> None:
        from autofabric.store.runs import update_run_metadata as update_meta
        update_meta(workflow_definition_id, workflow_id, run_id, updates, root=self._root)

    def get_step_metadata(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
        step_dir_name: str,
    ) -> Optional[Dict[str, Any]]:
        from autofabric.store.runs import get_step_metadata as get_meta
        return get_meta(workflow_definition_id, workflow_id, run_id, step_dir_name, root=self._root)

    def update_step_metadata(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
        step_dir_name: str,
        updates: Dict[str, Any],
    ) -> None:
        from autofabric.store.runs import update_step_metadata as update_meta
        update_meta(workflow_definition_id, workflow_id, run_id, step_dir_name, updates, root=self._root)

    def get_run_dir_path(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
    ) -> Optional[str]:
        from autofabric.store.runs import get_run_dir_path as get_path
        return get_path(workflow_definition_id, workflow_id, run_id, root=self._root)

    def write_step_io_to_run(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
        step_dir_name: str,
        input_val: Any,
        output_val: Any,
    ) -> None:
        from autofabric.store.runs import write_step_io_to_run as write_io
        write_io(workflow_definition_id, workflow_id, run_id, step_dir_name, input_val, output_val, root=self._root)

    def read_step_io_from_run(
        self,
        workflow_definition_id: str,
        workflow_id: str,
        run_id: str,
        step_dir_name: str,
    ) -> Optional[Dict[str, Any]]:
        run_dir_path = self.get_run_dir_path(workflow_definition_id, workflow_id, run_id)
        if not run_dir_path:
            return None
        step_dir = Path(run_dir_path) / "steps" / _safe_path_component(step_dir_name)
        inp_path = step_dir / "input.json"
        out_path = step_dir / "output.json"
        if not inp_path.is_file() and not out_path.is_file():
            return None
        try:
            inp = json.loads(inp_path.read_text(encoding="utf-8")) if inp_path.is_file() else None
            out = json.loads(out_path.read_text(encoding="utf-8")) if out_path.is_file() else None
        except (json.JSONDecodeError, OSError):
            return None
        return {"input": inp, "output": out}

    def read_legacy_step_io(
        self, workflow_id: str, run_id: str, activity_id: str
    ) -> Optional[Dict[str, Any]]:
        legacy_subdir = "work/_runs"
        safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(activity_id)) or "step"
        base = os.environ.get("AUTOFABRIC_BASE")
        if not base:
            base = str(Path(__file__).resolve().parent.parent.parent)
        path = Path(base).resolve() / legacy_subdir / workflow_id / run_id / f"{safe_id}.json"
        if not path.is_file():
            return None
        try:
            return json.load(path.open("r", encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
