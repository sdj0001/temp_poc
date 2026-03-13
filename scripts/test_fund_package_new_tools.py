"""
Test fund package workflow using the NEW tools module and store (engine + StoreAdapter).

Runs the same logical steps as FundPackageWorkflow but via:
  - tools module: list_excel_files, read_excel_cell, rename_files_by_name, excel_to_pdf, zip_files
  - engine: build_tool_context, execute_tool
  - store: StoreAdapter → autofabric storage (workflow-runs layout)

Usage:
  python scripts/test_fund_package_new_tools.py

Requires: input/Jan with sample Excel files (run scripts/create_sample_excel.py first).
Optional: LibreOffice (soffice) for excel_to_pdf step; skip PDF step if missing.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

# Run from project root
BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

# Step IDs matching fund package (without upload signal)
WORKFLOW_DEFINITION_ID = "fund_package"
WORKFLOW_ID = "test-new-tools"
RUN_ID = "run-1"

STEP_01_UPLOAD = "01_upload"
STEP_02_LIST = "02_list_excel_files"
STEP_03_READ = "03_read_excel_cell"
STEP_04_RENAME = "04_rename_files_by_name"
STEP_05_PDF = "05_excel_to_pdf"
STEP_06_ZIP = "06_zip_files"


def main() -> int:
    input_jan = BASE / "input" / "Jan"
    if not input_jan.exists():
        print("ERROR: input/Jan not found. Run: python scripts/create_sample_excel.py")
        return 1

    with tempfile.TemporaryDirectory(prefix="fund_pkg_new_tools_") as tmp:
        root = Path(tmp)
        # Use temp store so we don't touch project store
        from autofabric.storage import get_storage, set_storage
        from autofabric.storage.local import LocalDirStorage

        storage = LocalDirStorage(root=root)
        set_storage(storage)
        try:
            # Create run: write step 01 I/O so step dirs exist
            storage.write_step_io_to_run(
                WORKFLOW_DEFINITION_ID, WORKFLOW_ID, RUN_ID,
                STEP_01_UPLOAD, {}, {},
            )
            run_dir = Path(storage.get_run_dir_path(WORKFLOW_DEFINITION_ID, WORKFLOW_ID, RUN_ID))
            step01_input = run_dir / "steps" / STEP_01_UPLOAD / "input"
            step01_input.mkdir(parents=True, exist_ok=True)
            for f in input_jan.iterdir():
                if f.is_file() and f.suffix.lower() in (".xlsx", ".xls", ".xlsm"):
                    shutil.copy2(f, step01_input / f.name)
            print(f"1. Seeded {STEP_01_UPLOAD}/input with {len(list(step01_input.iterdir()))} Excel files")

            from autofabric.engine import build_tool_context, execute_tool

            # 2. list_excel_files
            dir_path = str(step01_input)
            ctx2 = build_tool_context(
                WORKFLOW_DEFINITION_ID, WORKFLOW_ID, RUN_ID, STEP_02_LIST,
                step_input={"directory": dir_path},
            )
            result2 = execute_tool("list_excel_files", ctx2, step_input={"directory": dir_path})
            if not result2.is_success():
                print(f"2. list_excel_files FAILED: {result2.message}")
                return 1
            list_out = result2.output
            print(f"2. list_excel_files OK: {list_out['count']} files")

            # 3. read_excel_cell (B3 → fund_name)
            ctx3 = build_tool_context(
                WORKFLOW_DEFINITION_ID, WORKFLOW_ID, RUN_ID, STEP_03_READ,
                step_input={
                    "file_rows": list_out["rows"],
                    "cell": "B3",
                    "sheet_name": "Sheet1",
                    "output_field": "fund_name",
                },
            )
            result3 = execute_tool("read_excel_cell", ctx3, step_input=ctx3.step_input)
            if not result3.is_success():
                print(f"3. read_excel_cell FAILED: {result3.message}")
                return 1
            read_out = result3.output
            print(f"3. read_excel_cell OK: {len(read_out['rows'])} rows with fund_name")

            # 4. rename_files_by_name → target work dir (step 04 output as work dir)
            work_dir = run_dir / "work"
            work_dir.mkdir(parents=True, exist_ok=True)
            ctx4 = build_tool_context(
                WORKFLOW_DEFINITION_ID, WORKFLOW_ID, RUN_ID, STEP_04_RENAME,
                step_input={
                    "file_rows": read_out["rows"],
                    "target_dir": str(work_dir),
                    "file_field": "file",
                    "name_field": "fund_name",
                },
            )
            result4 = execute_tool("rename_files_by_name", ctx4, step_input=ctx4.step_input)
            if not result4.is_success():
                print(f"4. rename_files_by_name FAILED: {result4.message}")
                return 1
            rename_out = result4.output
            print(f"4. rename_files_by_name OK: {rename_out['count']} files in {work_dir}")

            # 5. excel_to_pdf (optional: requires LibreOffice)
            rows_for_zip = rename_out["rows"]
            file_field_for_zip = "file"
            try:
                ctx5 = build_tool_context(
                    WORKFLOW_DEFINITION_ID, WORKFLOW_ID, RUN_ID, STEP_05_PDF,
                    step_input={
                        "file_rows": rename_out["rows"],
                        "output_dir": str(work_dir),
                        "file_field": "file",
                        "output_field": "pdf_file",
                    },
                )
                result5 = execute_tool("excel_to_pdf", ctx5, step_input=ctx5.step_input)
                if result5.is_success():
                    rows_for_zip = result5.output["rows"]
                    file_field_for_zip = "pdf_file"
                    print(f"5. excel_to_pdf OK: {len(rows_for_zip)} PDFs")
                else:
                    print(f"5. excel_to_pdf SKIP (no soffice?): {result5.message}, will zip Excel files")
            except Exception as e:
                print(f"5. excel_to_pdf SKIP: {e}, will zip Excel files")

            # 6. zip_files (zip PDFs if step 5 succeeded, else zip Excel files)
            zip_path = str(run_dir / "funds.zip")
            expected = len(rows_for_zip)
            ctx6 = build_tool_context(
                WORKFLOW_DEFINITION_ID, WORKFLOW_ID, RUN_ID, STEP_06_ZIP,
                step_input={
                    "file_rows": rows_for_zip,
                    "zip_path": zip_path,
                    "expected_count": expected,
                    "file_field": file_field_for_zip,
                },
            )
            result6 = execute_tool("zip_files", ctx6, step_input=ctx6.step_input)
            if not result6.is_success():
                print(f"6. zip_files FAILED: {result6.message}")
                return 1
            zip_out = result6.output
            print(f"6. zip_files OK: {zip_out['zip_file']} ({zip_out['files']} files)")

            # Verify store: step I/O persisted
            io2 = storage.read_step_io_from_run(WORKFLOW_DEFINITION_ID, WORKFLOW_ID, RUN_ID, STEP_02_LIST)
            assert io2 and "output" in io2 and io2["output"].get("count") == list_out["count"]
            io6 = storage.read_step_io_from_run(WORKFLOW_DEFINITION_ID, WORKFLOW_ID, RUN_ID, STEP_06_ZIP)
            assert io6 and "output" in io6 and "zip_file" in io6["output"]
            print("Store: step I/O persisted correctly.")

            print("\nOK: Fund package flow runs with new tools + store.")
            return 0
        finally:
            set_storage(LocalDirStorage())  # restore default


if __name__ == "__main__":
    sys.exit(main())
