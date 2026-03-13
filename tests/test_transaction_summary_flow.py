"""
Test transaction_summary workflow: activity transaction_summary_compute with sample Excel.

Uses sample/transactions_sample.xlsx (date, amount) and compute config from
config/transaction_summary.json. Asserts output Excel has one sheet 汇总.
Does not require Temporal server.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_EXCEL = ROOT / "sample" / "transactions_sample.xlsx"
WORKFLOW_CONFIG_PATH = ROOT / "config" / "transaction_summary.json"


def _load_compute_config() -> dict:
    """Load compute config from workflow config (same as backend passes to activity)."""
    data = json.loads(WORKFLOW_CONFIG_PATH.read_text(encoding="utf-8"))
    return data.get("compute") or {}


@pytest.fixture
def temp_input_output():
    """Copy sample to input dir; return (input_dir, output_dir)."""
    with tempfile.TemporaryDirectory() as tmp:
        inp = Path(tmp) / "input"
        out = Path(tmp) / "output"
        inp.mkdir()
        out.mkdir()
        if SAMPLE_EXCEL.is_file():
            shutil.copy(SAMPLE_EXCEL, inp / "transactions.xlsx")
        yield str(inp), str(out)


def test_transaction_summary_compute_activity(temp_input_output):
    """Run transaction_summary_compute with config-driven compute; assert output sheet 汇总."""
    from autofabric.compute import io as compute_io
    from autofabric.work.activities import _run_transaction_summary_compute

    input_dir, output_dir = temp_input_output
    compute_config = _load_compute_config()
    result = _run_transaction_summary_compute(
        input_dir=input_dir, output_dir=output_dir, compute_config=compute_config
    )
    assert result.get("ok") is True
    summary_path = result.get("summary_excel")
    assert summary_path and Path(summary_path).is_file()

    # One sheet 汇总 with columns year, quarter, month, day, total
    summary = compute_io.read_excel(summary_path, sheet_name="汇总")
    assert summary.row_count() >= 1
    cols = summary.columns()
    assert "year" in cols and "total" in cols
    # Totals by year (sample has 2023, 2024, 2025)
    by_year_totals = {}
    for r in summary.rows:
        y = r.get("year")
        if y is not None:
            by_year_totals[y] = by_year_totals.get(y, 0) + (r.get("total") or 0)
    assert 2023 in by_year_totals
    assert 2024 in by_year_totals


def test_transaction_summary_compute_no_file_raises():
    """Empty input dir should raise."""
    from autofabric.work.activities import _run_transaction_summary_compute

    with tempfile.TemporaryDirectory() as tmp:
        inp = Path(tmp) / "empty"
        inp.mkdir()
        compute_config = _load_compute_config()
        with pytest.raises(FileNotFoundError, match="No .xlsx"):
            _run_transaction_summary_compute(
                input_dir=str(inp), output_dir=str(Path(tmp) / "out"), compute_config=compute_config
            )


def test_transaction_summary_sample_exists():
    """Ensure sample file exists for manual runs."""
    assert SAMPLE_EXCEL.is_file(), f"Run scripts/create_transactions_sample.py to create {SAMPLE_EXCEL}"
