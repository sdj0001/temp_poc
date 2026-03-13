"""
Automated tests for every tool in the tools module.

Uses temp storage (LocalDirStorage) and engine build_tool_context/execute_tool/resume_tool
to verify each tool behaves correctly. No Temporal or backend required.
"""
from __future__ import annotations

import io
import tempfile
import zipfile
from pathlib import Path

import pytest


# --- Fixtures ---


@pytest.fixture
def temp_storage():
    """Provide a temp directory as store root; set/restore storage around test."""
    from autofabric.storage import get_storage, set_storage
    from autofabric.storage.local import LocalDirStorage

    with tempfile.TemporaryDirectory(prefix="tools_test_") as tmp:
        root = Path(tmp)
        storage = LocalDirStorage(root=root)
        set_storage(storage)
        try:
            yield storage
        finally:
            set_storage(LocalDirStorage())


def _ensure_step_dir(storage, wf_id: str, wf_run_id: str, run_id: str, step_id: str) -> Path:
    """Create run + step dir; return path to step dir (steps/<step_id>)."""
    storage.write_step_io_to_run(wf_id, wf_run_id, run_id, step_id, {}, {})
    run_dir = Path(storage.get_run_dir_path(wf_id, wf_run_id, run_id))
    return run_dir / "steps" / step_id


def _run_tool(tool_name: str, step_id: str, step_input, config=None, storage=None):
    """Build context and execute tool; return ToolResult."""
    from autofabric.engine import build_tool_context, execute_tool

    wf_id, wf_run_id, run_id = "test_wf", "test_run", "r1"
    if storage:
        _ensure_step_dir(storage, wf_id, wf_run_id, run_id, step_id)
    ctx = build_tool_context(
        wf_id, wf_run_id, run_id, step_id,
        config=config or {},
        step_input=step_input,
    )
    return execute_tool(tool_name, ctx, step_input=step_input)


def _resume_tool(tool_name: str, step_id: str, interaction_input: dict, step_input=None, storage=None):
    """Build context and resume tool; return ToolResult."""
    from autofabric.engine import build_tool_context, resume_tool

    wf_id, wf_run_id, run_id = "test_wf", "test_run", "r1"
    if storage:
        _ensure_step_dir(storage, wf_id, wf_run_id, run_id, step_id)
    ctx = build_tool_context(
        wf_id, wf_run_id, run_id, step_id,
        step_input=step_input,
    )
    return resume_tool(tool_name, ctx, interaction_input, step_input=step_input)


# --- file_upload ---


def test_tool_file_upload_execute_returns_waiting(temp_storage):
    r = _run_tool("file_upload", "step_upload", None, storage=temp_storage)
    assert r.is_waiting_interaction()
    assert r.interaction_schema is not None
    assert r.interaction_schema.get("type") == "file_upload"


def test_tool_file_upload_resume_writes_files(temp_storage):
    step_id = "step_upload"
    _ensure_step_dir(temp_storage, "test_wf", "test_run", "r1", step_id)
    from autofabric.engine import build_tool_context, execute_tool, resume_tool

    ctx = build_tool_context("test_wf", "test_run", "r1", step_id, step_input=None)
    execute_tool("file_upload", ctx, step_input=None)
    # Resume with inline content (no real file path)
    r = resume_tool("file_upload", ctx, {"files": [{"name": "a.txt", "content": "hello"}]}, step_input=None)
    assert r.is_success()
    assert r.output.get("uploaded_count") == 1
    # File should be in step input dir
    run_dir = Path(temp_storage.get_run_dir_path("test_wf", "test_run", "r1"))
    inp_file = run_dir / "steps" / step_id / "input" / "a.txt"
    assert inp_file.is_file()
    assert inp_file.read_text() == "hello"


# --- zip_extract ---


def test_tool_zip_extract_no_password(temp_storage):
    step_id = "step_zip"
    step_dir = _ensure_step_dir(temp_storage, "test_wf", "test_run", "r1", step_id)
    inp_dir = step_dir / "input"
    inp_dir.mkdir(parents=True, exist_ok=True)
    # Create a zip in memory and write to step input
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("inner.txt", "content")
    (inp_dir / "data.zip").write_bytes(buf.getvalue())

    r = _run_tool("zip_extract", step_id, None, storage=temp_storage)
    assert r.is_success()
    assert r.output.get("count") == 1
    assert "inner.txt" in (r.output.get("extracted") or [])
    out_file = step_dir / "output" / "inner.txt"
    assert out_file.is_file()
    assert out_file.read_text() == "content"


def test_tool_zip_extract_no_zip_fails(temp_storage):
    _ensure_step_dir(temp_storage, "test_wf", "test_run", "r1", "step_zip")
    r = _run_tool("zip_extract", "step_zip", None, storage=temp_storage)
    assert r.is_failed()
    assert "No zip files" in (r.message or "")


def test_tool_zip_extract_require_password_returns_waiting(temp_storage):
    step_id = "step_zip_pwd"
    step_dir = _ensure_step_dir(temp_storage, "test_wf", "test_run", "r1", step_id)
    (step_dir / "input").mkdir(parents=True, exist_ok=True)
    (step_dir / "input" / "data.zip").write_bytes(io.BytesIO().getvalue())  # minimal zip
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("x.txt", "data")
    (step_dir / "input" / "data.zip").write_bytes(buf.getvalue())
    r = _run_tool("zip_extract", step_id, None, config={"require_password": True}, storage=temp_storage)
    assert r.is_waiting_interaction()
    assert r.interaction_schema and r.interaction_schema.get("type") == "form"


# --- approval ---


def test_tool_approval_execute_returns_waiting(temp_storage):
    r = _run_tool("approval", "step_approval", None, storage=temp_storage)
    assert r.is_waiting_interaction()
    assert r.interaction_schema.get("type") == "approval"


def test_tool_approval_resume_approved_succeeds(temp_storage):
    _ensure_step_dir(temp_storage, "test_wf", "test_run", "r1", "step_approval")
    from autofabric.engine import build_tool_context, execute_tool, resume_tool

    ctx = build_tool_context("test_wf", "test_run", "r1", "step_approval", step_input=None)
    execute_tool("approval", ctx, step_input=None)
    r = resume_tool("approval", ctx, {"approved": True}, step_input=None)
    assert r.is_success()


def test_tool_approval_resume_rejected_fails(temp_storage):
    _ensure_step_dir(temp_storage, "test_wf", "test_run", "r1", "step_approval")
    from autofabric.engine import build_tool_context, execute_tool, resume_tool

    ctx = build_tool_context("test_wf", "test_run", "r1", "step_approval", step_input=None)
    execute_tool("approval", ctx, step_input=None)
    r = resume_tool("approval", ctx, {"approved": False}, step_input=None)
    assert r.is_failed()
    assert "rejected" in (r.message or "").lower()


# --- copy_directory ---


def test_tool_copy_directory_success(temp_storage):
    with tempfile.TemporaryDirectory(prefix="src_") as src:
        (Path(src) / "f.txt").write_text("x")
        run_dir = Path(temp_storage.get_run_dir_path("test_wf", "test_run", "r1"))
        tgt = run_dir.parent / "target_copy"  # must not exist for copytree
        r = _run_tool(
            "copy_directory",
            "step_copy",
            {"source_dir": src, "target_dir": str(tgt), "overwrite": True},
            storage=temp_storage,
        )
        assert r.is_success()
        assert (tgt / "f.txt").is_file()
        assert (tgt / "f.txt").read_text() == "x"


def test_tool_copy_directory_missing_source_fails(temp_storage):
    r = _run_tool(
        "copy_directory",
        "step_copy",
        {"source_dir": "/nonexistent/path", "target_dir": "/tmp/tgt"},
        storage=temp_storage,
    )
    assert r.is_failed()
    assert "not found" in (r.message or "").lower()


# --- list_excel_files ---


def test_tool_list_excel_files_with_directory(temp_storage):
    with tempfile.TemporaryDirectory(prefix="excel_dir_") as d:
        (Path(d) / "a.xlsx").write_bytes(b"x")  # minimal invalid xlsx is enough for "exists"
        (Path(d) / "b.xlsx").write_bytes(b"y")
        (Path(d) / "ignore.txt").write_text("no")
        r = _run_tool("list_excel_files", "step_list", {"directory": d}, storage=temp_storage)
        assert r.is_success()
        assert r.output["count"] == 2
        names = [row["name"] for row in r.output["rows"]]
        assert "a.xlsx" in names and "b.xlsx" in names


def test_tool_list_excel_files_uses_step_input_dir_when_no_directory(temp_storage):
    step_id = "step_list"
    step_dir = _ensure_step_dir(temp_storage, "test_wf", "test_run", "r1", step_id)
    (step_dir / "input").mkdir(parents=True, exist_ok=True)
    (step_dir / "input" / "only.xlsx").write_bytes(b"x")
    r = _run_tool("list_excel_files", step_id, {}, storage=temp_storage)
    assert r.is_success()
    assert r.output["count"] == 1
    assert r.output["rows"][0]["name"] == "only.xlsx"


# --- read_excel_cell ---


pytest.importorskip("openpyxl")


def _make_excel(path: Path, b3_value: str) -> None:
    from openpyxl import Workbook
    wb = Workbook()
    wb.active["B3"] = b3_value
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def test_tool_read_excel_cell_success(temp_storage):
    with tempfile.TemporaryDirectory(prefix="excel_") as d:
        p1, p2 = Path(d) / "1.xlsx", Path(d) / "2.xlsx"
        _make_excel(p1, "Fund A")
        _make_excel(p2, "Fund B")
        r = _run_tool(
            "read_excel_cell",
            "step_read",
            {"file_rows": [{"file": str(p1)}, {"file": str(p2)}], "cell": "B3", "output_field": "fund_name"},
            storage=temp_storage,
        )
        assert r.is_success()
        rows = r.output["rows"]
        assert len(rows) == 2
        assert rows[0].get("fund_name") == "Fund A"
        assert rows[1].get("fund_name") == "Fund B"


def test_tool_read_excel_cell_empty_file_rows_fails(temp_storage):
    """Empty file_rows yields failed with message."""
    r = _run_tool("read_excel_cell", "step_read", {"file_rows": []}, storage=temp_storage)
    assert r.is_failed()
    assert "required" in (r.message or "").lower() or "file_rows" in (r.message or "").lower()


# --- rename_files_by_name ---


def test_tool_rename_files_by_name_success(temp_storage):
    with tempfile.TemporaryDirectory(prefix="rename_") as d:
        src_dir = Path(d) / "src"
        src_dir.mkdir()
        (src_dir / "a.xlsx").write_text("a")
        (src_dir / "b.xlsx").write_text("b")
        tgt_dir = Path(d) / "tgt"
        tgt_dir.mkdir()
        file_rows = [
            {"file": str(src_dir / "a.xlsx"), "fund_name": "Alpha"},
            {"file": str(src_dir / "b.xlsx"), "fund_name": "Beta"},
        ]
        r = _run_tool(
            "rename_files_by_name",
            "step_rename",
            {"file_rows": file_rows, "target_dir": str(tgt_dir), "name_field": "fund_name"},
            storage=temp_storage,
        )
        assert r.is_success()
        assert r.output["count"] == 2
        assert (tgt_dir / "Alpha.xlsx").is_file()
        assert (tgt_dir / "Beta.xlsx").is_file()


# --- excel_to_pdf ---


def test_tool_excel_to_pdf_fails_without_soffice_or_invalid_input(temp_storage):
    """Without LibreOffice or with bad input, excel_to_pdf returns failed."""
    r = _run_tool(
        "excel_to_pdf",
        "step_pdf",
        {"file_rows": [], "output_dir": "/tmp"},  # empty file_rows
        storage=temp_storage,
    )
    assert r.is_failed()
    assert "required" in (r.message or "").lower() or "file_rows" in (r.message or "").lower()


# --- zip_files ---


def test_tool_zip_files_success(temp_storage):
    with tempfile.TemporaryDirectory(prefix="zip_") as d:
        (Path(d) / "a.txt").write_text("a")
        (Path(d) / "b.txt").write_text("b")
        zip_path = Path(d) / "out.zip"
        r = _run_tool(
            "zip_files",
            "step_zip",
            {
                "file_rows": [{"file": str(Path(d) / "a.txt")}, {"file": str(Path(d) / "b.txt")}],
                "zip_path": str(zip_path),
                "expected_count": 2,
            },
            storage=temp_storage,
        )
        assert r.is_success()
        assert zip_path.is_file()
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
        assert "a.txt" in names and "b.txt" in names


def test_tool_zip_files_wrong_count_fails(temp_storage):
    with tempfile.TemporaryDirectory(prefix="zip_") as d:
        (Path(d) / "a.txt").write_text("a")
        zip_path = Path(d) / "out.zip"
        r = _run_tool(
            "zip_files",
            "step_zip",
            {
                "file_rows": [{"file": str(Path(d) / "a.txt")}],
                "zip_path": str(zip_path),
                "expected_count": 2,
            },
            storage=temp_storage,
        )
        assert r.is_failed()
        assert "expected" in (r.message or "").lower()


# --- Unknown tool ---


def test_unknown_tool_returns_failed(temp_storage):
    r = _run_tool("nonexistent_tool", "step_x", None, storage=temp_storage)
    assert r.is_failed()
    assert "unknown" in (r.message or "").lower() or "nonexistent" in (r.message or "").lower()


# --- Metadata ---


def test_all_tools_have_metadata():
    from tools import list_metadata

    meta_list = list_metadata()
    names = {m["name"] for m in meta_list}
    for name in ["file_upload", "zip_extract", "approval", "copy_directory", "list_excel_files",
                 "read_excel_cell", "rename_files_by_name", "excel_to_pdf", "zip_files"]:
        assert name in names, f"Tool {name} not in list_metadata"
    for m in meta_list:
        assert m.get("name")
        assert "description" in m
        assert "input_schema" in m
        assert "config_schema" in m
