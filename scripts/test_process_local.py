"""
Run the same steps as FundPackageWorkflow using activity code directly.
Verifies copy → list → read B3 → rename → zip without Temporal.
"""
from pathlib import Path
import sys
import tempfile
import shutil

# Run from temporal dir so autofabric is importable
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from autofabric.work.activities import (
    copy_directory,
    list_excel_files,
    read_excel_cell_b3,
    rename_files_by_fund_name,
    zip_folder,
)

def main():
    input_jan = BASE / "input" / "Jan"
    if not input_jan.exists():
        print("ERROR: input/Jan not found. Run scripts/create_sample_excel.py first.")
        sys.exit(1)

    with tempfile.TemporaryDirectory(prefix="autofabric_test_") as tmp:
        work_dir = Path(tmp) / "work"
        zip_path = str(work_dir / "funds.zip")
        expected = 4

        print("1. copy_directory...")
        copy_directory(str(input_jan), str(work_dir), overwrite=True)
        print(f"   -> {work_dir}")

        print("2. list_excel_files...")
        list_out = list_excel_files(str(work_dir))
        rows = list_out["rows"]
        print(f"   -> {list_out['count']} files: {[r['name'] for r in rows]}")

        print("3. read_excel_cell_b3 (B3 = fund name)...")
        read_out = read_excel_cell_b3(rows, cell="B3", sheet_name="Sheet1")
        rows_with_fund = read_out["rows"]
        for r in rows_with_fund:
            print(f"   {r['name']} -> fund_name={r['fund_name']!r}")

        print("4. rename_files_by_fund_name...")
        rename_out = rename_files_by_fund_name(rows_with_fund, str(work_dir))
        renamed = rename_out["rows"]
        print(f"   -> {[r['name'] for r in renamed]}")

        if rename_out["count"] != expected:
            print(f"   ERROR: expected {expected} files, got {rename_out['count']}")
            sys.exit(1)

        print("5. zip_folder...")
        zip_out = zip_folder(renamed, zip_path, expected)
        print(f"   -> {zip_out['zip_file']} ({zip_out['files']} files)")

        # Verify zip contents
        import zipfile
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
        print(f"   Zip contains: {names}")

    print("\nOK: Process works. (Full E2E with Temporal requires Docker + worker + backend.)")

if __name__ == "__main__":
    main()
