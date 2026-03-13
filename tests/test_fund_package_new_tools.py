"""
Test fund package workflow with new tools module and store (engine + StoreAdapter).

Runs list_excel_files -> read_excel_cell -> rename_files_by_name -> zip_files
using build_tool_context + execute_tool and verifies step I/O is persisted via store.
excel_to_pdf is skipped in test (requires LibreOffice); zip uses Excel files.
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest

# Create minimal Excel files in test (openpyxl)
pytest.importorskip("openpyxl")


def _create_sample_excel(dir_path: Path, name: str, b3_value: str) -> None:
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.title = "Sheet1"
    wb.active["B3"] = b3_value
    dir_path.mkdir(parents=True, exist_ok=True)
    wb.save(dir_path / name)


def test_fund_package_new_tools_and_store():
    """Run fund-package steps with new tools + StoreAdapter; verify store persistence."""
    from autofabric.engine import build_tool_context, execute_tool
    from autofabric.storage import get_storage, set_storage
    from autofabric.storage.local import LocalDirStorage

    with tempfile.TemporaryDirectory(prefix="fund_pkg_test_") as tmp:
        root = Path(tmp)
        storage = LocalDirStorage(root=root)
        set_storage(storage)
        try:
            wf_id = "fund_package"
            run_id = "run-1"
            step_01 = "01_upload"
            step_02 = "02_list_excel_files"
            step_03 = "03_read_excel_cell"
            step_04 = "04_rename_files_by_name"
            step_06 = "06_zip_files"

            # Seed step 01 input with sample Excel files
            storage.write_step_io_to_run(wf_id, "test-wf", run_id, step_01, {}, {})
            run_dir = Path(storage.get_run_dir_path(wf_id, "test-wf", run_id))
            step01_input = run_dir / "steps" / step_01 / "input"
            step01_input.mkdir(parents=True, exist_ok=True)
            for name, b3 in [("a.xlsx", "Fund A"), ("b.xlsx", "Fund B")]:
                _create_sample_excel(step01_input, name, b3)
            assert (step01_input / "a.xlsx").is_file() and (step01_input / "b.xlsx").is_file(), "input files must be under steps/01_upload/input"

            # 2. list_excel_files
            ctx2 = build_tool_context(
                wf_id, "test-wf", run_id, step_02,
                step_input={"directory": str(step01_input)},
            )
            r2 = execute_tool("list_excel_files", ctx2, step_input=ctx2.step_input)
            assert r2.is_success(), r2.message
            assert r2.output["count"] == 2

            # 3. read_excel_cell
            ctx3 = build_tool_context(
                wf_id, "test-wf", run_id, step_03,
                step_input={
                    "file_rows": r2.output["rows"],
                    "cell": "B3",
                    "sheet_name": "Sheet1",
                    "output_field": "fund_name",
                },
            )
            r3 = execute_tool("read_excel_cell", ctx3, step_input=ctx3.step_input)
            assert r3.is_success(), r3.message
            assert len(r3.output["rows"]) == 2

            # 4. rename_files_by_name — use run-level output/ (same as production work_dir)
            work_dir = run_dir / "output"
            work_dir.mkdir(parents=True, exist_ok=True)
            ctx4 = build_tool_context(
                wf_id, "test-wf", run_id, step_04,
                step_input={
                    "file_rows": r3.output["rows"],
                    "target_dir": str(work_dir),
                    "file_field": "file",
                    "name_field": "fund_name",
                },
            )
            r4 = execute_tool("rename_files_by_name", ctx4, step_input=ctx4.step_input)
            assert r4.is_success(), r4.message
            assert r4.output["count"] == 2
            # Assert renamed files are on disk under output/
            for row in r4.output.get("rows") or []:
                fpath = row.get("file") or row.get("path")
                if fpath:
                    assert Path(fpath).is_file(), f"rename output file should exist: {fpath}"
                    assert Path(fpath).resolve().parent == work_dir.resolve(), f"file should be under run output/: {fpath}"

            # 6. zip_files (zip the renamed Excel files)
            zip_path = str(run_dir / "output" / "funds.zip")
            ctx6 = build_tool_context(
                wf_id, "test-wf", run_id, step_06,
                step_input={
                    "file_rows": r4.output["rows"],
                    "zip_path": zip_path,
                    "expected_count": 2,
                    "file_field": "file",
                },
            )
            r6 = execute_tool("zip_files", ctx6, step_input=ctx6.step_input)
            assert r6.is_success(), r6.message
            assert r6.output["files"] == 2
            assert Path(zip_path).is_file(), "zip should be written to run output/"
            assert Path(zip_path).resolve().parent == work_dir.resolve(), "zip path should be under run output/"

            # Store: step I/O persisted in correct step dirs
            io2 = storage.read_step_io_from_run(wf_id, "test-wf", run_id, step_02)
            assert io2 and io2.get("output", {}).get("count") == 2
            io6 = storage.read_step_io_from_run(wf_id, "test-wf", run_id, step_06)
            assert io6 and "zip_file" in (io6.get("output") or {})
        finally:
            set_storage(LocalDirStorage())


def test_execution_files_saved_under_steps_and_output():
    """
    Create run with create_run_dir (simplified structure), run tool chain, assert files
    are on disk under steps/01_upload/input and run-level output/.
    """
    from autofabric.engine import build_tool_context, execute_tool
    from autofabric.storage import get_storage, set_storage
    from autofabric.storage.local import LocalDirStorage

    with tempfile.TemporaryDirectory(prefix="fund_pkg_exec_") as tmp:
        root = Path(tmp)
        def_dir = root / "workflow-definitions" / "fund_package" / "v1"
        def_dir.mkdir(parents=True)
        (def_dir / "definition.yaml").write_text("id: fund_package\nversion: v1\n")
        (def_dir / "steps.yaml").write_text("""
steps:
  - id: 01_upload
    name: upload
  - id: 02_list_excel_files
    name: list_excel_files
  - id: 03_read_excel_cell_b3
    name: read_excel_cell_b3
  - id: 04_rename_files_by_fund_name
    name: rename_files_by_fund_name
  - id: 06_zip_folder
    name: zip_folder
""")
        (def_dir / "config.json").write_text("{}")
        storage = LocalDirStorage(root=root)
        set_storage(storage)
        try:
            path = storage.create_run_dir("fund_package", "biz_1", "run_1", {}, "v1", "manual")
            assert path
            run_dir = Path(path)
            assert (run_dir / "run_metadata.json").is_file()
            assert (run_dir / "output").is_dir()
            assert not (run_dir / "initial_input").exists()
            assert not (run_dir / "upload").exists()

            # Use storage to get step input dir (same path backend/API use)
            step01_input_str = storage.get_step_artifact_dir("fund_package", "run_1", "01_upload", "input")
            assert step01_input_str
            step01_input = Path(step01_input_str)
            assert step01_input.is_dir()
            for name, b3 in [("f1.xlsx", "Fund One"), ("f2.xlsx", "Fund Two")]:
                _create_sample_excel(step01_input, name, b3)

            work_dir = run_dir / "output"
            # list_excel_files
            ctx2 = build_tool_context(
                "fund_package", "biz_1", "run_1", "02_list_excel_files",
                step_input={"directory": str(step01_input)},
            )
            r2 = execute_tool("list_excel_files", ctx2, step_input=ctx2.step_input)
            assert r2.is_success(), r2.message
            assert r2.output["count"] == 2

            ctx3 = build_tool_context(
                "fund_package", "biz_1", "run_1", "03_read_excel_cell_b3",
                step_input={
                    "file_rows": r2.output["rows"],
                    "cell": "B3",
                    "sheet_name": "Sheet1",
                    "output_field": "fund_name",
                },
            )
            r3 = execute_tool("read_excel_cell", ctx3, step_input=ctx3.step_input)
            assert r3.is_success(), r3.message

            ctx4 = build_tool_context(
                "fund_package", "biz_1", "run_1", "04_rename_files_by_fund_name",
                step_input={
                    "file_rows": r3.output["rows"],
                    "target_dir": str(work_dir),
                    "file_field": "file",
                    "name_field": "fund_name",
                },
            )
            r4 = execute_tool("rename_files_by_name", ctx4, step_input=ctx4.step_input)
            assert r4.is_success(), r4.message

            zip_path = str(work_dir / "funds.zip")
            ctx6 = build_tool_context(
                "fund_package", "biz_1", "run_1", "06_zip_folder",
                step_input={
                    "file_rows": r4.output["rows"],
                    "zip_path": zip_path,
                    "expected_count": 2,
                    "file_field": "file",
                },
            )
            r6 = execute_tool("zip_files", ctx6, step_input=ctx6.step_input)
            assert r6.is_success(), r6.message

            # Assert: list_excel_files read from steps/01_upload/input (paths in rows point there; files may have been moved to output/ by rename)
            for row in r2.output.get("rows") or []:
                fp = row.get("file") or row.get("path")
                assert fp, row
                assert Path(fp).resolve().parent == step01_input.resolve(), f"list_excel_files should have seen file under step input dir: {fp}"
            # Assert: renamed files and zip under run-level output/
            output_files = list(work_dir.iterdir())
            assert Path(zip_path).is_file(), "zip should be in run output/"
            renamed = [p for p in output_files if p.suffix == ".xlsx"]
            assert len(renamed) == 2, f"expected 2 xlsx in output/, got {output_files}"
            # Assert: step I/O persisted in step dirs
            io2 = storage.read_step_io_from_run("fund_package", "biz_1", "run_1", "02_list_excel_files")
            assert io2 and io2.get("output", {}).get("count") == 2
            io6 = storage.read_step_io_from_run("fund_package", "biz_1", "run_1", "06_zip_folder")
            assert io6 and (io6.get("output") or {}).get("zip_file")
        finally:
            set_storage(LocalDirStorage())
