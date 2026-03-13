"""
Dataset: tabular data as list of row dicts. Keys = column names.

Engine and factors operate on Dataset; I/O adapters convert to/from Excel, CSV, etc.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


class Dataset:
    """
    In-memory table: list of dicts, each dict = one row, keys = column names.
    Empty dataset has no columns until first row or explicit schema.
    """

    def __init__(self, rows: Optional[List[Dict[str, Any]]] = None, columns: Optional[List[str]] = None):
        self._rows: List[Dict[str, Any]] = list(rows) if rows else []
        self._columns: Optional[List[str]] = columns  # optional explicit order

    @property
    def rows(self) -> List[Dict[str, Any]]:
        return self._rows

    def columns(self) -> List[str]:
        """Column names; if not set, derived from first row keys (sorted)."""
        if self._columns is not None:
            return list(self._columns)
        if not self._rows:
            return []
        return sorted(self._rows[0].keys())

    def row_count(self) -> int:
        return len(self._rows)

    def copy(self) -> "Dataset":
        return Dataset(
            rows=[dict(r) for r in self._rows],
            columns=list(self._columns) if self._columns else None,
        )

    def __len__(self) -> int:
        return len(self._rows)

    def __repr__(self) -> str:
        return f"Dataset(rows={len(self._rows)}, columns={self.columns()})"
