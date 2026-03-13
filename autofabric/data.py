"""Dataclasses for workflow input/output (Temporal-serializable)."""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class FundPackageInput:
    """Input for the Fund Package workflow."""
    input_dir: str
    work_dir: str
    expected_file_count: int = 4
    fund_name_cell: str = "B3"
    zip_path: Optional[str] = None  # default: work_dir/funds.zip
    zip_require_password: bool = False  # when True, workflow waits for zip_password signal before zip step
    # Excel to PDF: only convert these 0-based sheet indices (e.g. [0,1,2,3] for first 4 sheets). None = whole workbook.
    excel_sheet_indices: Optional[List[int]] = None
    # When re-running from a step (e.g. after COMPLETED): start from this step index, use outputs from previous run
    start_from_step: Optional[int] = None
    initial_step_outputs: Optional[Dict[str, Any]] = None


@dataclass
class WorkflowConfig:
    """Generic workflow config (JSON-driven)."""
    workflow_type: str
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ConfigurableWorkflowInput:
    """Input for config-driven workflow: type + params + step definitions (from config)."""
    workflow_type: str
    params: Dict[str, Any]
    steps: List[Dict[str, Any]]  # [{ "id", "type", "input"?: {...} }, ...]
    result: Optional[Dict[str, Any]] = None  # optional { "success": {...}, "reject": {...} } with expressions


# --- Activity input/output (as dicts for flexibility) ---

def copy_result(target_dir: str) -> Dict[str, Any]:
    return {"target_dir": target_dir, "ok": True}


def list_result(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"rows": rows, "count": len(rows)}


def read_b3_result(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"rows": rows}


def rename_result(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"rows": rows, "count": len(rows)}


def zip_result(zip_path: str, file_count: int) -> Dict[str, Any]:
    return {"zip_file": zip_path, "files": file_count}
