"""
Workflow run storage: create run dirs, run_metadata.json, step dirs with step_metadata.json,
chain step output -> next input, and resume_from_step.
"""
from __future__ import annotations

import json
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from autofabric.store.definitions import _store_root, _safe_path_component, load_workflow_definition


def _run_dir_path(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    root: Optional[Path] = None,
) -> Path:
    base = root or _store_root()
    return (
        base
        / "workflow-runs"
        / _safe_path_component(workflow_definition_id)
        / _safe_path_component(workflow_id)
        / _safe_path_component(run_id)
    )


def get_run_dir_path(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    root: Optional[Path] = None,
) -> str:
    """Return absolute path to the run directory (does not create it)."""
    return str(_run_dir_path(workflow_definition_id, workflow_id, run_id, root).resolve())


def get_step_dir_path(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    step_dir_name: str,
    root: Optional[Path] = None,
) -> str:
    """Return absolute path to a step directory under steps/ (e.g. 01_step_name)."""
    run = _run_dir_path(workflow_definition_id, workflow_id, run_id, root)
    return str((run / "steps" / _safe_path_component(step_dir_name)).resolve())


# --- Run metadata ---

RUN_METADATA_FILE = "run_metadata.json"


def _default_run_metadata(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    workflow_version: str = "v1",
    trigger: str = "manual",
) -> Dict[str, Any]:
    now = datetime.utcnow().isoformat() + "Z"
    return {
        "workflow_definition_id": workflow_definition_id,
        "workflow_version": workflow_version,
        "workflow_id": workflow_id,
        "run_id": run_id,
        "status": "pending",
        "current_step": "",
        "start_time": now,
        "end_time": None,
        "trigger": trigger,
    }


def get_run_metadata(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    root: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Read run_metadata.json for a run. Returns None if run dir or file missing."""
    path = _run_dir_path(workflow_definition_id, workflow_id, run_id, root) / RUN_METADATA_FILE
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def update_run_metadata(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    updates: Dict[str, Any],
    root: Optional[Path] = None,
) -> None:
    """Update run_metadata.json with given keys (merge)."""
    run_dir = _run_dir_path(workflow_definition_id, workflow_id, run_id, root)
    path = run_dir / RUN_METADATA_FILE
    data: Dict[str, Any] = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    data.update(updates)
    run_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


# --- Step metadata ---

STEP_METADATA_FILE = "step_metadata.json"


def _default_step_metadata(step_name: str) -> Dict[str, Any]:
    return {
        "step_name": step_name,
        "status": "pending",
        "start_time": None,
        "end_time": None,
        "retry_count": 0,
    }


def get_step_metadata(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    step_dir_name: str,
    root: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Read step_metadata.json for a step."""
    step_dir = _run_dir_path(workflow_definition_id, workflow_id, run_id, root) / "steps" / _safe_path_component(step_dir_name)
    path = step_dir / STEP_METADATA_FILE
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def update_step_metadata(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    step_dir_name: str,
    updates: Dict[str, Any],
    root: Optional[Path] = None,
) -> None:
    """Update step_metadata.json (merge). Creates step dir if needed."""
    step_dir = _run_dir_path(workflow_definition_id, workflow_id, run_id, root) / "steps" / _safe_path_component(step_dir_name)
    step_dir.mkdir(parents=True, exist_ok=True)
    (step_dir / "input").mkdir(exist_ok=True)
    (step_dir / "output").mkdir(exist_ok=True)
    (step_dir / "logs").mkdir(exist_ok=True)
    path = step_dir / STEP_METADATA_FILE
    data: Dict[str, Any] = _default_step_metadata(step_dir_name)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    data.update(updates)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def list_run_steps(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    root: Optional[Path] = None,
) -> List[str]:
    """List step directory names under steps/ (sorted, e.g. 01_upload, 02_list_excel_files)."""
    steps_dir = _run_dir_path(workflow_definition_id, workflow_id, run_id, root) / "steps"
    if not steps_dir.is_dir():
        return []
    return sorted(d.name for d in steps_dir.iterdir() if d.is_dir())


# --- Create run directory ---


def create_run_dir(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    initial_parameters: Optional[Dict[str, Any]] = None,
    workflow_version: str = "v1",
    trigger: str = "manual",
    root: Optional[Path] = None,
) -> str:
    """
    Create the run directory structure (minimal, no legacy dirs):
      run_metadata.json
      steps/<NN_stepname>/ with input/, output/, logs/, step_metadata.json
      output/  (run-level work dir for activities, e.g. FundPackage work_dir)
    Does NOT create: initial_input, run-level input/, upload/, final_output (legacy or unused).
    Returns the absolute path to the run directory.
    """
    run_dir = _run_dir_path(workflow_definition_id, workflow_id, run_id, root)
    run_dir.mkdir(parents=True, exist_ok=True)

    # run_metadata.json
    meta = _default_run_metadata(workflow_definition_id, workflow_id, run_id, workflow_version, trigger)
    if initial_parameters:
        meta.setdefault("initial_parameters", initial_parameters)
    (run_dir / RUN_METADATA_FILE).write_text(
        json.dumps(meta, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # steps from definition (each step: input/, output/, logs/)
    (run_dir / "steps").mkdir(exist_ok=True)
    defn = load_workflow_definition(workflow_definition_id, workflow_version, root)
    steps = defn.get("steps") or []
    for step_entry in steps:
        step_id = step_entry.get("id") or step_entry.get("name") or "step"
        step_dir_name = step_id if (step_id and step_id[0].isdigit()) else f"01_{step_id}"
        step_dir = run_dir / "steps" / _safe_path_component(step_dir_name)
        step_dir.mkdir(parents=True, exist_ok=True)
        (step_dir / "input").mkdir(exist_ok=True)
        (step_dir / "output").mkdir(exist_ok=True)
        (step_dir / "logs").mkdir(exist_ok=True)
        step_meta = _default_step_metadata(step_dir_name)
        step_meta["step_name"] = step_entry.get("name") or step_dir_name
        (step_dir / STEP_METADATA_FILE).write_text(
            json.dumps(step_meta, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    # run-level output/ only (work_dir for activities; no run-level input/, upload/, final_output)
    (run_dir / "output").mkdir(exist_ok=True)

    # Persist run_id -> workflow_id mapping under workflow-runs/<def_id>/runs.json (never under workflow-definitions)
    runs_index = run_dir.parent.parent / "runs.json"
    index_data: Dict[str, str] = {}
    if runs_index.is_file():
        try:
            index_data = json.loads(runs_index.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    index_data[run_id] = workflow_id
    runs_index.parent.mkdir(parents=True, exist_ok=True)
    runs_index.write_text(json.dumps(index_data, indent=2), encoding="utf-8")

    return str(run_dir.resolve())


# --- Step I/O and chaining ---


def write_step_io_to_run(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    step_dir_name: str,
    input_val: Any,
    output_val: Any,
    root: Optional[Path] = None,
) -> None:
    """Write step input/output JSON into step dir (input.json / output.json for compatibility)."""
    step_dir = _run_dir_path(workflow_definition_id, workflow_id, run_id, root) / "steps" / _safe_path_component(step_dir_name)
    step_dir.mkdir(parents=True, exist_ok=True)
    (step_dir / "input").mkdir(exist_ok=True)
    (step_dir / "output").mkdir(exist_ok=True)
    (step_dir / "logs").mkdir(exist_ok=True)

    def _serialize(obj: Any) -> Any:
        if obj is None or isinstance(obj, (str, int, float, bool)):
            return obj
        if isinstance(obj, (list, tuple)):
            return [_serialize(x) for x in obj]
        if isinstance(obj, dict):
            return {str(k): _serialize(v) for k, v in obj.items()}
        return str(obj)

    (step_dir / "input.json").write_text(
        json.dumps(_serialize(input_val), indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    (step_dir / "output.json").write_text(
        json.dumps(_serialize(output_val), indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )


def copy_step_output_to_next_input(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    from_step_dir_name: str,
    to_step_dir_name: str,
    root: Optional[Path] = None,
) -> None:
    """
    Copy contents of from_step's output/ into to_step's input/.
    Used to chain step N output -> step N+1 input.
    """
    run_dir = _run_dir_path(workflow_definition_id, workflow_id, run_id, root)
    src = run_dir / "steps" / _safe_path_component(from_step_dir_name) / "output"
    dst = run_dir / "steps" / _safe_path_component(to_step_dir_name) / "input"
    if not src.is_dir():
        return
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        dest = dst / item.name
        if item.is_dir():
            shutil.copytree(item, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(item, dest)


def set_final_output(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    payload: Dict[str, Any],
    root: Optional[Path] = None,
) -> None:
    """Write final workflow result into final_output/ (e.g. result.json)."""
    run_dir = _run_dir_path(workflow_definition_id, workflow_id, run_id, root)
    final_dir = run_dir / "final_output"
    final_dir.mkdir(parents=True, exist_ok=True)
    (final_dir / "result.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )


def resume_from_step(
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    from_step_name: str,
    workflow_version: Optional[str] = None,
    root: Optional[Path] = None,
) -> Tuple[int, List[Dict[str, Any]]]:
    """
    Determine which step index to start from and return (start_index, step_outputs_for_previous_steps).
    from_step_name can be the step dir name (e.g. 03_read_excel_cell_b3) or the name field.
    Returns (index_in_ordered_steps, list of {step_id, output} for steps before that index).
    """
    if workflow_version is None:
        run_meta = get_run_metadata(workflow_definition_id, workflow_id, run_id, root)
        workflow_version = (run_meta or {}).get("workflow_version") or "v1"
    defn = load_workflow_definition(workflow_definition_id, version=workflow_version, root=root)
    steps = defn.get("steps") or []
    step_dir_names = [s.get("id") or s.get("name") or "" for s in steps]
    # Normalize to step dir name (e.g. 03_read_excel_cell_b3)
    from_dir_name = from_step_name
    if not from_dir_name[0:1].isdigit():
        for s in steps:
            if (s.get("name") or s.get("id") or "") == from_step_name:
                from_dir_name = s.get("id") or f"01_{from_step_name}"
                break

    try:
        start_index = step_dir_names.index(from_dir_name)
    except ValueError:
        start_index = 0

    initial_outputs: List[Dict[str, Any]] = []
    for i in range(start_index):
        step_dir_name = step_dir_names[i]
        meta = get_step_metadata(workflow_definition_id, workflow_id, run_id, step_dir_name, root)
        if meta and meta.get("status") == "completed":
            out_path = _run_dir_path(workflow_definition_id, workflow_id, run_id, root) / "steps" / _safe_path_component(step_dir_name) / "output.json"
            if out_path.is_file():
                try:
                    initial_outputs.append({
                        "step_id": step_dir_name,
                        "output": json.loads(out_path.read_text(encoding="utf-8")),
                    })
                except (json.JSONDecodeError, OSError):
                    pass
    return start_index, initial_outputs
