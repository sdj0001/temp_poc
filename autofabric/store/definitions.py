"""
Load workflow definitions from store/workflow-definitions/<workflow_definition_id>/<version>/.

Runtime behavior: READ-ONLY. This module only reads definition.yaml, steps.yaml, config.json
and lists templates/; it never writes or creates files under workflow-definitions. Definitions
are expected to be edited rarely (e.g. by an admin or CI), so the folder mtime should stay stable.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore


def _store_root() -> Path:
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
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in str(s)) or "v1"


def _definition_dir(workflow_definition_id: str, version: str, root: Optional[Path] = None) -> Path:
    base = root or _store_root()
    return base / "workflow-definitions" / _safe_path_component(workflow_definition_id) / _safe_path_component(version)


def load_workflow_definition(
    workflow_definition_id: str,
    version: str = "v1",
    root: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Load a workflow definition from workflow-definitions/<id>/<version>/.
    Returns dict with keys: definition (metadata), steps (list with id/name/type), config (dict).
    """
    base = _definition_dir(workflow_definition_id, version, root)
    out: Dict[str, Any] = {"workflow_definition_id": workflow_definition_id, "version": version}

    # definition.yaml
    def_path = base / "definition.yaml"
    if def_path.is_file():
        if yaml:
            out["definition"] = yaml.safe_load(def_path.read_text(encoding="utf-8")) or {}
        else:
            out["definition"] = {}
    else:
        out["definition"] = {}

    # steps.yaml
    steps_path = base / "steps.yaml"
    if steps_path.is_file():
        if yaml:
            steps_data = yaml.safe_load(steps_path.read_text(encoding="utf-8")) or {}
            out["steps"] = steps_data.get("steps") or []
        else:
            out["steps"] = []
    else:
        out["steps"] = []

    # config.json
    config_path = base / "config.json"
    if config_path.is_file():
        try:
            out["config"] = json.loads(config_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            out["config"] = {}
    else:
        out["config"] = {}

    out["templates_dir"] = str(base / "templates") if (base / "templates").is_dir() else None
    return out


def get_step_dir_name_for_activity(
    workflow_definition_id: str,
    activity_id: str,
    version: str = "v1",
    root: Optional[Path] = None,
) -> Optional[str]:
    """Return the step directory name (e.g. 02_list_excel_files) for an activity id (e.g. list_excel_files)."""
    defn = load_workflow_definition(workflow_definition_id, version=version, root=root)
    for step in defn.get("steps") or []:
        if (step.get("name") or step.get("id") or "") == activity_id:
            return step.get("id") or f"01_{activity_id}"
    return None


def list_definition_versions(workflow_definition_id: str, root: Optional[Path] = None) -> List[str]:
    """List available versions (e.g. v1, v2) for a workflow definition."""
    base = root or _store_root()
    defs_dir = base / "workflow-definitions" / _safe_path_component(workflow_definition_id)
    if not defs_dir.is_dir():
        return []
    return sorted(d.name for d in defs_dir.iterdir() if d.is_dir())
