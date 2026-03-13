"""Create sample Excel files with fund name in B3 for testing the Fund Package workflow."""
from pathlib import Path
from openpyxl import Workbook

INPUT_JAN = Path(__file__).resolve().parent.parent / "input" / "Jan"

def create_one(path: Path, fund_name: str) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws["B3"] = fund_name
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    print(f"Created {path} with B3={fund_name!r}")

def main() -> None:
    INPUT_JAN.mkdir(parents=True, exist_ok=True)
    samples = [
        ("report_q1.xlsx", "Fund Alpha"),
        ("report_q2.xlsx", "Fund Beta"),
        ("report_q3.xlsx", "Fund Gamma"),
        ("report_q4.xlsx", "Fund Delta"),
    ]
    for name, fund in samples:
        create_one(INPUT_JAN / name, fund)
    print(f"Done. {len(samples)} files in {INPUT_JAN}")

if __name__ == "__main__":
    main()
