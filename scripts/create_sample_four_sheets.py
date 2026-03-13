#!/usr/bin/env python3
"""Create 4 sample Excel files under sample/, each with 4 sheets (Sheet1–Sheet4). For testing fund_package_four_sheets workflow."""
import sys
from pathlib import Path

# Allow running from project root or from scripts/
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from openpyxl import Workbook
from openpyxl.utils import get_column_letter

SAMPLE_DIR = ROOT / "sample"
SHEET_NAMES = ["Sheet1", "Sheet2", "Sheet3", "Sheet4"]
FILE_NAMES = ["report_q1.xlsx", "report_q2.xlsx", "report_q3.xlsx", "report_q4.xlsx"]


def make_workbook_with_four_sheets(base_name: str) -> Workbook:
    wb = Workbook()
    # Rename default sheet to Sheet1 if needed
    wb.active.title = SHEET_NAMES[0]
    for i in range(1, 4):
        ws = wb.create_sheet(SHEET_NAMES[i])
        ws["A1"] = f"{base_name} - {SHEET_NAMES[i]}"
        ws["B3"] = base_name  # fund_name_cell for read_excel_cell_b3
    ws0 = wb[SHEET_NAMES[0]]
    ws0["A1"] = f"{base_name} - {SHEET_NAMES[0]}"
    ws0["B3"] = base_name
    return wb


def main():
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    stems = ["Fund_Alpha", "Fund_Beta", "Fund_Gamma", "Fund_Delta"]
    for filename, stem in zip(FILE_NAMES, stems):
        wb = make_workbook_with_four_sheets(stem)
        out = SAMPLE_DIR / filename
        wb.save(out)
        print(f"Created {out}")
    print(f"Done. {len(FILE_NAMES)} files in {SAMPLE_DIR}")


if __name__ == "__main__":
    main()
