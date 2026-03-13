"""
I/O adapters: read/write Dataset from/to Excel (and optionally CSV).

Used by workflow steps or tools to load input datasets and write output.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from openpyxl import load_workbook, Workbook

from .dataset import Dataset


def read_excel(
    path: str,
    sheet_name: Optional[str] = None,
) -> Dataset:
    """
    Read first sheet (or named sheet) from Excel file into Dataset.
    First row = column names, following rows = data.
    """
    wb = load_workbook(path, data_only=True, read_only=True)
    try:
        if sheet_name:
            ws = wb[sheet_name]
        else:
            ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        header = next(rows_iter, None)
        if not header:
            return Dataset(rows=[])
        columns = [str(c) if c is not None else f"_col{i}" for i, c in enumerate(header)]
        out_rows = []
        for row in rows_iter:
            out_rows.append(dict(zip(columns, row)))
        return Dataset(rows=out_rows)
    finally:
        wb.close()


def write_excel(
    dataset: Dataset,
    path: str,
    sheet_name: str = "Sheet1",
) -> None:
    """
    Write Dataset to an Excel file. One sheet with header row then data.
    """
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]  # Excel limit
    cols = dataset.columns()
    if cols:
        ws.append(cols)
        for row in dataset.rows:
            ws.append([row.get(c) for c in cols])
    wb.save(path)


def write_excel_multi(
    datasets: dict,
    path: str,
    sheet_names: Optional[dict] = None,
) -> None:
    """
    Write multiple datasets to one Excel file, each to a sheet.
    datasets: id -> Dataset. sheet_names: optional id -> sheet name.
    """
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    sheet_names = sheet_names or {}
    first = True
    for did, ds in datasets.items():
        name = sheet_names.get(did, did)[:31]
        if first:
            ws = wb.active
            ws.title = name
            first = False
        else:
            ws = wb.create_sheet(title=name)
        cols = ds.columns()
        if cols:
            ws.append(cols)
            for row in ds.rows:
                ws.append([row.get(c) for c in cols])
    wb.save(path)


def export_outputs_from_config(
    output_defs: list,
    datasets: Dict[str, Dataset],
    base_path: str,
) -> Dict[str, str]:
    """
    Export datasets according to output definitions.
    output_defs: list of { dataset: id, params: { path?, sheet_name? } }.
    base_path: directory for relative paths. Returns dataset_id -> written path.
    """
    written = {}
    base = Path(base_path)
    for o in output_defs:
        did = o.get("dataset") if isinstance(o, dict) else getattr(o, "dataset", None)
        params = o.get("params", {}) if isinstance(o, dict) else getattr(o, "params", {}) or {}
        if not did or did not in datasets:
            continue
        path = params.get("path") or f"{did}.xlsx"
        if not Path(path).is_absolute():
            path = str(base / path)
        sheet_name = params.get("sheet_name", did[:31])
        write_excel(datasets[did], path, sheet_name=sheet_name)
        written[did] = path
    return written
