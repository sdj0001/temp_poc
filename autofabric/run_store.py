"""
Run folder layout for storing step I/O and run metadata.

All storage access goes through the abstract Storage interface (get_storage()). No direct filesystem
or store package usage here, so switching to S3 or another implementation does not affect this module.

Temporal workflow_id is mapped via index to (workflow_definition_id, workflow_id_business, run_id);
step I/O and run metadata use the workflow-runs hierarchy when the implementation supports it.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional, Tuple

from autofabric.storage import get_storage

RUN_MAPPING_FILE = "run_mapping.json"
WORKFLOW_INDEX_FILE = "workflow_index.json"


def _read_workflow_index() -> Dict[str, Dict[str, str]]:
    """Read workflow index via storage interface. Returns by_id map: workflow_id -> { workflow_name, run_id, ... }."""
    try:
        storage = get_storage()
        raw = storage.read_index_file(WORKFLOW_INDEX_FILE)
        if not raw:
            return {}
        data = json.loads(raw.decode("utf-8"))
        return data.get("by_id") or {}
    except Exception:
        return {}


def save_workflow_index(
    workflow_id: str,
    workflow_name: str,
    run_id: str,
    upload_target: str = "first_step",
    workflow_id_business: Optional[str] = None,
) -> None:
    """Register Temporal workflow_id in index via storage interface. workflow_id_business: run name slug for workflow-runs path."""
    try:
        storage = get_storage()
        data: Dict[str, Any] = {}
        raw = storage.read_index_file(WORKFLOW_INDEX_FILE)
        if raw:
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                pass
        business_id = workflow_id_business
        if not business_id and workflow_id:
            parts = workflow_id.split("-")
            if len(parts) >= 2 and parts[0] == "fund" and parts[1] == "pkg":
                business_id = "_".join(parts[2:-1]) if len(parts) > 3 else workflow_id
            else:
                business_id = run_id
        data.setdefault("by_id", {})[workflow_id] = {
            "workflow_name": workflow_name,
            "run_id": run_id,
            "upload_target": upload_target,
            "workflow_definition_id": workflow_name,
            "workflow_id_business": business_id or run_id,
        }
        storage.write_index_file(WORKFLOW_INDEX_FILE, json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8"))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("save_workflow_index failed for workflow_id=%s: %s", workflow_id, e)


def resolve_workflow_name(workflow_id: str) -> Optional[str]:
    """Resolve Temporal workflow_id to workflow name from index. Returns None if not found."""
    by_id = _read_workflow_index()
    entry = by_id.get(workflow_id)
    if entry and isinstance(entry, dict):
        return entry.get("workflow_name")
    return None


def resolve_run_id_from_index(workflow_id: str) -> Optional[str]:
    """Resolve Temporal workflow_id to run_id (storage_run_id for that instance) from index. Used e.g. for upload dir."""
    by_id = _read_workflow_index()
    entry = by_id.get(workflow_id)
    if entry and isinstance(entry, dict):
        return entry.get("run_id")
    return None


def resolve_workflow_name_and_run_id(workflow_id: str) -> Tuple[Optional[str], Optional[str]]:
    """Resolve Temporal workflow_id to (workflow_name, run_id) from index."""
    by_id = _read_workflow_index()
    entry = by_id.get(workflow_id)
    if entry and isinstance(entry, dict):
        return entry.get("workflow_name"), entry.get("run_id")
    return None, None


def resolve_workflow_run_triple(workflow_id: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Resolve Temporal workflow_id to (workflow_definition_id, workflow_id_business, run_id) for new store layout."""
    by_id = _read_workflow_index()
    entry = by_id.get(workflow_id)
    if entry and isinstance(entry, dict):
        return (
            entry.get("workflow_definition_id") or entry.get("workflow_name"),
            entry.get("workflow_id_business") or entry.get("run_id"),
            entry.get("run_id"),
        )
    return None, None, None


def resolve_upload_target(workflow_id: str) -> str:
    """Resolve upload_target from index: 'first_step' or 'upload'. Default 'first_step'."""
    by_id = _read_workflow_index()
    entry = by_id.get(workflow_id)
    if entry and isinstance(entry, dict):
        return entry.get("upload_target") or "first_step"
    return "first_step"


def resolve_run_id_for_storage(workflow_name: str, temporal_run_id: str) -> str:
    """Resolve Temporal run_id to storage_run_id using workflows/{workflow_name}/run_mapping.json; return temporal_run_id if no mapping."""
    try:
        storage = get_storage()
        raw = storage.read_workflow_file(workflow_name, RUN_MAPPING_FILE)
        if not raw:
            return temporal_run_id
        data = json.loads(raw.decode("utf-8"))
        run_ids = data.get("run_ids") or data
        return run_ids.get(temporal_run_id) or temporal_run_id
    except Exception:
        return temporal_run_id


def _safe_step_id(activity_id: str) -> str:
    """Normalize activity_id for use as step_id in storage (legacy flat step dir name)."""
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in str(activity_id)) or "step"


def _step_dir_name_for_activity(workflow_definition_id: str, activity_id: str, version: str = "v1") -> Optional[str]:
    """Resolve activity_id to numbered step dir name via storage interface."""
    try:
        return get_storage().get_step_dir_name_for_activity(workflow_definition_id, activity_id, version=version)
    except Exception:
        return None


def _read_legacy_step_io(workflow_id: str, run_id: str, activity_id: str) -> Optional[Dict[str, Any]]:
    """Read step I/O from legacy path via storage interface."""
    try:
        return get_storage().read_legacy_step_io(workflow_id, run_id, activity_id)
    except Exception:
        return None


def write_step_io(workflow_id: str, run_id: str, activity_id: str, input_val: Any, output_val: Any) -> None:
    """Write step input/output via storage interface. Uses workflow-runs layout when supported and index has triple."""
    try:
        storage = get_storage()
        workflow_name = resolve_workflow_name(workflow_id)
        if not workflow_name:
            workflow_name = workflow_id
        storage_run_id = resolve_run_id_for_storage(workflow_name, run_id)
        def_id, wf_business, _ = resolve_workflow_run_triple(workflow_id)
        if def_id and wf_business:
            from datetime import datetime
            version = "v1"
            run_meta = storage.get_run_metadata(def_id, wf_business, storage_run_id)
            if run_meta:
                version = run_meta.get("workflow_version") or "v1"
            step_dir_name = storage.get_step_dir_name_for_activity(def_id, activity_id, version)
            if step_dir_name:
                storage.write_step_io_to_run(def_id, wf_business, storage_run_id, step_dir_name, input_val, output_val)
                storage.update_step_metadata(def_id, wf_business, storage_run_id, step_dir_name, {
                    "status": "completed",
                    "end_time": datetime.utcnow().isoformat() + "Z",
                })
                storage.update_run_metadata(def_id, wf_business, storage_run_id, {"current_step": step_dir_name, "status": "running"})
                return
        step_id = _safe_step_id(activity_id)
        storage.write_step_io(workflow_name, storage_run_id, step_id, input_val, output_val)
    except Exception:
        try:
            storage = get_storage()
            step_id = _safe_step_id(activity_id)
            workflow_name = resolve_workflow_name(workflow_id) or workflow_id
            storage_run_id = resolve_run_id_for_storage(workflow_name, run_id)
            storage.write_step_io(workflow_name, storage_run_id, step_id, input_val, output_val)
        except Exception:
            pass


def read_step_io(workflow_id: str, run_id: str, activity_id: str) -> Optional[Dict[str, Any]]:
    """Read step input/output via storage interface. Prefers workflow-runs layout; falls back to legacy."""
    try:
        storage = get_storage()
        workflow_name = resolve_workflow_name(workflow_id)
        if not workflow_name:
            workflow_name = workflow_id
        storage_run_id = resolve_run_id_for_storage(workflow_name, run_id)
        def_id, wf_business, _ = resolve_workflow_run_triple(workflow_id)
        if def_id and wf_business:
            run_meta = storage.get_run_metadata(def_id, wf_business, storage_run_id)
            version = (run_meta or {}).get("workflow_version") or "v1"
            step_dir_name = storage.get_step_dir_name_for_activity(def_id, activity_id, version)
            if step_dir_name:
                data = storage.read_step_io_from_run(def_id, wf_business, storage_run_id, step_dir_name)
                if data is not None:
                    return data
        data = storage.read_step_io(workflow_name, storage_run_id, _safe_step_id(activity_id))
        if data is not None:
            return data
        return _read_legacy_step_io(workflow_id, run_id, activity_id)
    except Exception:
        return _read_legacy_step_io(workflow_id, run_id, activity_id)
