#!/usr/bin/env python3
"""Create sample/transactions_sample.xlsx for transaction_summary workflow (columns: date, amount)."""
import datetime
import random
from pathlib import Path

from openpyxl import Workbook

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "sample" / "transactions_sample.xlsx"

def main():
    wb = Workbook()
    ws = wb.active
    ws.title = "交易明细"
    ws.append(["date", "amount"])  # header
    random.seed(42)
    rows = []
    # 2023: multiple months, many days
    for month in range(1, 13):
        days_in_month = (datetime.date(2023, month + 1, 1) - datetime.date(2023, month, 1)).days if month < 12 else 31
        for _ in range(3, 8):
            d = random.randint(1, days_in_month)
            rows.append((datetime.date(2023, month, d), random.randint(50, 800)))
    # 2024: similar
    for month in range(1, 13):
        days_in_month = (datetime.date(2024, month + 1, 1) - datetime.date(2024, month, 1)).days if month < 12 else 31
        for _ in range(4, 10):
            d = random.randint(1, days_in_month)
            rows.append((datetime.date(2024, month, d), random.randint(80, 1200)))
    # 2025: partial year
    for month in range(1, 4):
        days_in_month = (datetime.date(2025, month + 1, 1) - datetime.date(2025, month, 1)).days if month < 3 else 31
        for _ in range(2, 6):
            d = random.randint(1, days_in_month)
            rows.append((datetime.date(2025, month, d), random.randint(100, 600)))
    rows.sort(key=lambda x: (x[0], x[1]))
    for date, amount in rows:
        ws.append([date, amount])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    print(f"Created {OUT} with {len(rows)} rows")

if __name__ == "__main__":
    main()
