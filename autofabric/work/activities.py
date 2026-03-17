"""
Temporal activities：薄封装，委托给 tools 层执行具体逻辑。
保持 activity 名称与参数不变，便于现有 workflow 无需修改。
执行完成后将 input/output 上报给 backend，供详情页展示。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from temporalio import activity

from autofabric.email_notify import send_approval_notification_email
from autofabric.run_store import write_step_io
from autofabric.tools.registry import run_tool
from pathlib import Path



def _record(workflow_id: str, run_id: str, activity_id: str, input_val: Any, output_val: Any) -> None:
    """Persist step I/O JSON to the step directory (input.json / output.json)."""
    try:
        write_step_io(workflow_id, run_id, activity_id, input_val, output_val)
    except Exception:
        pass


def _archive_step_files(
    workflow_id: str,
    run_id: str,
    step_id: str,
    input_files: Optional[List[str]] = None,
    output_files: Optional[List[str]] = None,
) -> None:
    """Copy referenced files into the step's input/ and output/ artifact directories.

    Silently skips on any error so archival never breaks the activity.
    """
    try:
        from autofabric.run_store import resolve_workflow_name_and_run_id
        from autofabric.storage import get_storage

        storage = get_storage()
        workflow_name, storage_run_id = resolve_workflow_name_and_run_id(workflow_id)
        if not workflow_name or not storage_run_id:
            return
        if input_files:
            storage.archive_files_to_step_dir(workflow_name, storage_run_id, step_id, "input", input_files)
        if output_files:
            storage.archive_files_to_step_dir(workflow_name, storage_run_id, step_id, "output", output_files)
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("archive_step_files failed for workflow_id=%s: %s", workflow_id, e)


def _extract_file_paths_from_rows(rows: List[Dict[str, Any]], *fields: str) -> List[str]:
    """Extract file paths from row dicts by field names."""
    paths: List[str] = []
    for row in rows or []:
        for field in fields:
            val = row.get(field)
            if val and isinstance(val, str):
                paths.append(val)
    return paths


def _get_all_file_paths(
    root: str | Path,
    recursive: bool = True,
    follow_symlinks: bool = False,
) -> List[str]:
    """
    获取目录下所有文件的路径。
    :param root: 目录路径（字符串或 Path）
    :param recursive: 是否递归子目录，默认 True
    :param follow_symlinks: 是否跟随符号链接，默认 False
    :return: 文件绝对路径列表（字符串）
    """
    root = Path(root).resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {root}")
    paths: List[str] = []
    if recursive:
        for p in root.rglob("*"):
            if p.is_file():
                paths.append(str(p))
    else:
        for p in root.iterdir():
            if p.is_file():
                paths.append(str(p))
    return sorted(paths)


@activity.defn(name="copy_directory")
def copy_directory(source_dir: str, target_dir: str, overwrite: bool = True) -> Dict[str, Any]:
    info = activity.info()
    step_id = info.activity_id or "0"
    inp = {"source_dir": source_dir, "target_dir": target_dir, "overwrite": overwrite}
    out = run_tool("copy_directory", source_dir=source_dir, target_dir=target_dir, overwrite=overwrite)
    _record(info.workflow_id, info.workflow_run_id, step_id, inp, out)
    _archive_step_files(
        info.workflow_id, info.workflow_run_id, step_id,
        input_files=_get_all_file_paths(source_dir),
        output_files=_get_all_file_paths(target_dir),
    )
    return out


@activity.defn(name="list_excel_files")
def list_excel_files(directory: str) -> Dict[str, Any]:
    info = activity.info()
    step_id = info.activity_id or "0"
    inp = {"directory": directory}
    out = run_tool("list_excel_files", directory=directory)
    _record(info.workflow_id, info.workflow_run_id, step_id, inp, out)
    _archive_step_files(
        info.workflow_id, info.workflow_run_id, step_id,
        input_files=_get_all_file_paths(directory),
    )
    return out


@activity.defn(name="read_excel_cell_b3")
def read_excel_cell_b3(
    file_rows: List[Dict[str, Any]],
    cell: str = "B3",
    sheet_name: str = "Sheet1",
) -> Dict[str, Any]:
    info = activity.info()
    step_id = info.activity_id or "0"
    inp = {"file_rows": file_rows, "cell": cell, "sheet_name": sheet_name}
    out = run_tool(
        "read_excel_cell",
        file_rows=file_rows,
        cell=cell,
        sheet_name=sheet_name,
        output_field="fund_name",
    )
    _record(info.workflow_id, info.workflow_run_id, step_id, inp, out)
    input_files = _extract_file_paths_from_rows(file_rows, "file")
    _archive_step_files(
        info.workflow_id, info.workflow_run_id, step_id,
        input_files=input_files,
    )
    return out


@activity.defn(name="rename_files_by_fund_name")
def rename_files_by_fund_name(
    file_rows: List[Dict[str, Any]],
    target_dir: str,
    file_field: str = "file",
    name_field: str = "fund_name",
) -> Dict[str, Any]:
    info = activity.info()
    step_id = info.activity_id or "0"
    inp = {"file_rows": file_rows, "target_dir": target_dir, "file_field": file_field, "name_field": name_field}
    input_files = _extract_file_paths_from_rows(file_rows)
    out = run_tool(
        "rename_files_by_name",
        file_rows=file_rows,
        target_dir=target_dir,
        file_field=file_field,
        name_field=name_field,
    )
    _record(info.workflow_id, info.workflow_run_id, step_id, inp, out)
    output_files = _extract_file_paths_from_rows(out.get("rows") or [], "file")
    _archive_step_files(
        info.workflow_id, info.workflow_run_id, step_id,
        input_files=input_files,
        output_files=_get_all_file_paths(target_dir),
    )
    return out


@activity.defn(name="excel_to_pdf")
def excel_to_pdf(
    file_rows: List[Dict[str, Any]],
    output_dir: str,
    file_field: str = "file",
    output_field: str = "pdf_file",
    sheet_indices: Optional[List[int]] = None,
    merge_sheets_into_one_pdf: bool = True,
) -> Dict[str, Any]:
    info = activity.info()
    step_id = info.activity_id or "0"
    inp = {"file_rows": file_rows, "output_dir": output_dir, "file_field": file_field, "output_field": output_field, "sheet_indices": sheet_indices, "merge_sheets_into_one_pdf": merge_sheets_into_one_pdf}
    input_files = _extract_file_paths_from_rows(file_rows)
    out = run_tool(
        "excel_to_pdf",
        file_rows=file_rows,
        output_dir=output_dir,
        file_field=file_field,
        output_field=output_field,
        sheet_indices=sheet_indices,
        merge_sheets_into_one_pdf=merge_sheets_into_one_pdf,
    )
    _record(info.workflow_id, info.workflow_run_id, step_id, inp, out)
    output_files = _get_all_file_paths(output_dir)
    _archive_step_files(
        info.workflow_id, info.workflow_run_id, step_id,
        input_files=input_files,
        output_files=output_files,
    )
    return out


def _zip_progress_heartbeat(current: int, total: int) -> None:
    """Progress callback for zip_files: heartbeat so long encryption is not marked timed out."""
    activity.heartbeat(current)


@activity.defn(name="zip_folder")
def zip_folder(
    file_rows: List[Dict[str, Any]],
    zip_path: str,
    expected_count: int,
    file_field: str = "file",
    password: Optional[str] = None,
) -> Dict[str, Any]:
    info = activity.info()
    step_id = info.activity_id or "0"
    inp = {"file_rows": file_rows, "zip_path": zip_path, "expected_count": expected_count, "file_field": file_field, "password": "(set)" if password else None}
    input_files = _extract_file_paths_from_rows(file_rows)
    out = run_tool(
        "zip_files",
        file_rows=file_rows,
        zip_path=zip_path,
        expected_count=expected_count,
        file_field=file_field,
        password=password,
        progress_callback=_zip_progress_heartbeat,
    )
    _record(info.workflow_id, info.workflow_run_id, step_id, inp, out)
    zip_out = out.get("zip_file")
    _archive_step_files(
        info.workflow_id, info.workflow_run_id, step_id,
        input_files=input_files,
        output_files=[zip_out] if zip_out else None,
    )
    return out


@activity.defn(name="send_approval_notification")
def send_approval_notification(
    workflow_id: str,
    run_id: str,
    zip_path: str = "",
    frontend_url: str = "",
) -> Dict[str, Any]:
    """发送待审核通知邮件（可配置收件人，默认见 config/email.json）。"""
    info = activity.info()
    inp = {
        "workflow_id": workflow_id,
        "run_id": run_id,
        "zip_path": zip_path,
        "frontend_url": frontend_url or None,
    }
    sent = send_approval_notification_email(
        workflow_id=workflow_id,
        run_id=run_id,
        zip_path=zip_path,
        frontend_url=frontend_url or None,
    )
    out = {"sent": sent}
    _record(info.workflow_id, info.workflow_run_id, info.activity_id or "0", inp, out)
    return out


# --- New tools module (temporal/tools): execute_tool / resume_tool activities ---


@activity.defn(name="execute_tool")
def execute_tool_activity(
    tool_name: str,
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    step_id: str,
    config: Optional[Dict[str, Any]] = None,
    step_input: Any = None,
) -> Dict[str, Any]:
    """
    Run a tool from the tools module (file_upload, zip_extract, approval, etc.).
    Uses engine StoreAdapter + StepLoggerAdapter; persists result to store.
    Returns ToolResult as dict (status, message, output, interaction_schema, ...).
    """
    from autofabric.engine import build_tool_context, execute_tool as run_tool_new

    context = build_tool_context(
        workflow_definition_id=workflow_definition_id,
        workflow_id=workflow_id,
        run_id=run_id,
        step_id=step_id,
        config=config or {},
        step_input=step_input,
    )
    result = run_tool_new(tool_name, context, step_input=step_input)
    return result.to_dict()


def _run_transaction_summary_compute(
    input_dir: str,
    output_dir: str,
    compute_config: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Core logic: read Excel, run compute from config (inputs + operations),
    write one Excel sheet from config.output (dataset + sheet_name).
    compute_config: { inputs, operations, output: { dataset, sheet_name } }.
    """
    from pathlib import Path

    from autofabric.compute import load_config, run_computation
    from autofabric.compute import io as compute_io

    if not compute_config:
        raise ValueError("compute_config is required")

    path_in = Path(input_dir)
    if not path_in.is_dir():
        raise FileNotFoundError(f"Input dir not found: {input_dir}")

    xlsx_files = sorted(path_in.glob("*.xlsx"))
    if not xlsx_files:
        raise FileNotFoundError("No .xlsx file in input dir")
    excel_path = str(xlsx_files[0])

    raw = compute_io.read_excel(excel_path)
    if raw.row_count() == 0:
        raise ValueError("Excel has no data rows")

    # Engine config: inputs + operations only (outputs list optional)
    config_dict = {
        "inputs": compute_config.get("inputs") or [],
        "operations": compute_config.get("operations") or [],
        "outputs": compute_config.get("outputs") or [],
    }
    config = load_config(config_dict)
    result = run_computation(config, {"raw": raw})
    if not result.success:
        err_msg = "; ".join(result.errors)
        raise RuntimeError(err_msg)

    out_spec = compute_config.get("output") or {}
    dataset_id = out_spec.get("dataset") or "by_day"
    sheet_name = out_spec.get("sheet_name") or "汇总"
    if dataset_id not in result.datasets:
        raise ValueError(f"Output dataset '{dataset_id}' not in result; have: {list(result.datasets.keys())}")

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    summary_path = str(Path(output_dir) / "transaction_summary.xlsx")
    compute_io.write_excel(
        result.datasets[dataset_id],
        summary_path,
        sheet_name=sheet_name,
    )
    return {"summary_excel": summary_path, "ok": True}


@activity.defn(name="transaction_summary_compute")
def transaction_summary_compute(
    input_dir: str,
    output_dir: str,
    compute_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Run config-driven compute: read Excel from input_dir, execute operations from
    compute_config, write one sheet to output_dir (dataset/sheet_name from config.output).
    """
    if not compute_config:
        raise ValueError("transaction_summary_compute requires compute_config (set workflow config compute)")
    info = activity.info()
    step_id = info.activity_id or "0"
    inp = {"input_dir": input_dir, "output_dir": output_dir, "compute_config": compute_config}
    try:
        out = _run_transaction_summary_compute(input_dir, output_dir, compute_config)
    except (FileNotFoundError, ValueError, RuntimeError) as e:
        try:
            _record(info.workflow_id, info.workflow_run_id, step_id, inp, {"error": str(e)})
        except RuntimeError:
            pass
        raise
    try:
        _record(info.workflow_id, info.workflow_run_id, step_id, inp, out)
    except RuntimeError:
        pass
    _archive_step_files(
        info.workflow_id, info.workflow_run_id, step_id,
        input_files=[input_dir],
        output_files=[output_dir],
    )
    return out


@activity.defn(name="resume_tool")
def resume_tool_activity(
    tool_name: str,
    workflow_definition_id: str,
    workflow_id: str,
    run_id: str,
    step_id: str,
    interaction_input: Dict[str, Any],
    config: Optional[Dict[str, Any]] = None,
    step_input: Any = None,
) -> Dict[str, Any]:
    """
    Resume a tool after user interaction (e.g. approval, password, file upload).
    Returns ToolResult as dict.
    """
    from autofabric.engine import build_tool_context, resume_tool as run_resume

    context = build_tool_context(
        workflow_definition_id=workflow_definition_id,
        workflow_id=workflow_id,
        run_id=run_id,
        step_id=step_id,
        config=config or {},
        step_input=step_input,
    )
    result = run_resume(tool_name, context, interaction_input, step_input=step_input)
    return result.to_dict()
