"""
Factor (operation) registry: type name -> metadata + implementation.

Factors are the configurable computation units. Each factor has:
  - type id (e.g. "aggregate", "derive_columns", "filter")
  - metadata for UI/docs: name, description, params schema
  - run(datasets, params) -> output datasets
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from .dataset import Dataset

# Signature: (params: Dict, inputs: Dict[str, Dataset]) -> Dict[str, Dataset]
FactorFn = Callable[[Dict[str, Any], Dict[str, Dataset]], Dict[str, Dataset]]


_REGISTRY: Dict[str, Dict[str, Any]] = {}


def register_factor(
    type_id: str,
    name: str,
    description: str,
    run: FactorFn,
    params_schema: Optional[Dict[str, Any]] = None,
    category: str = "compute",
) -> None:
    """Register a factor type. Overwrites if type_id exists."""
    _REGISTRY[type_id] = {
        "id": type_id,
        "name": name,
        "description": description,
        "category": category,
        "params_schema": params_schema or {},
        "_run": run,
    }


def get_factor_meta(type_id: str) -> Optional[Dict[str, Any]]:
    """Metadata for a factor (no _run)."""
    if type_id not in _REGISTRY:
        return None
    return {k: v for k, v in _REGISTRY[type_id].items() if k != "_run"}


def get_all_factors() -> List[Dict[str, Any]]:
    """All factors metadata, for API/UI."""
    return [get_factor_meta(tid) or {} for tid in sorted(_REGISTRY.keys())]


def run_factor(type_id: str, params: Dict[str, Any], inputs: Dict[str, Dataset]) -> Dict[str, Dataset]:
    """Execute a factor by type_id. Used by engine."""
    if type_id not in _REGISTRY:
        raise ValueError(f"Unknown factor type: {type_id}")
    return _REGISTRY[type_id]["_run"](params, inputs)


# --- Built-in factors ---

def _factor_aggregate(params: Dict[str, Any], inputs: Dict[str, Dataset]) -> Dict[str, Dataset]:
    """Group by columns, then aggregate measures (sum, count, avg, min, max)."""
    input_id = params.get("input") or (list(inputs.keys())[0] if inputs else None)
    if not input_id or input_id not in inputs:
        raise ValueError("aggregate requires 'input' in params or single input dataset")
    ds = inputs[input_id]
    group_by = params.get("group_by")
    if not group_by:
        raise ValueError("aggregate requires 'group_by' (list of column names)")
    if isinstance(group_by, str):
        group_by = [group_by]
    measures = params.get("measures") or []
    if not measures:
        raise ValueError("aggregate requires 'measures' (e.g. [{column, agg: sum}])")

    # Build key -> list of rows
    groups: Dict[tuple, List[Dict[str, Any]]] = {}
    for row in ds.rows:
        key = tuple(row.get(c) for c in group_by)
        groups.setdefault(key, []).append(dict(row))

    out_rows = []
    for key, group_rows in groups.items():
        out_row = dict(zip(group_by, key))
        for m in measures:
            col = m.get("column")
            agg = (m.get("agg") or "sum").lower()
            if not col:
                continue
            values = [r.get(col) for r in group_rows if r.get(col) is not None]
            if agg == "sum":
                val = sum((v if isinstance(v, (int, float)) else 0) for v in values)
            elif agg == "count":
                val = len(values)
            elif agg == "avg":
                n = len(values)
                val = sum((v if isinstance(v, (int, float)) else 0) for v in values) / n if n else None
            elif agg == "min":
                val = min((v for v in values if isinstance(v, (int, float))), default=None)
            elif agg == "max":
                val = max((v for v in values if isinstance(v, (int, float))), default=None)
            else:
                val = sum((v if isinstance(v, (int, float)) else 0) for v in values)
            out_name = m.get("output") or f"{col}_{agg}"
            out_row[out_name] = val
        out_rows.append(out_row)

    output_id = params.get("output") or "result"
    return {output_id: Dataset(rows=out_rows)}


def _factor_derive_columns(params: Dict[str, Any], inputs: Dict[str, Dataset]) -> Dict[str, Dataset]:
    """Add or overwrite columns from expressions. Expression can be column name or simple expr."""
    input_id = params.get("input") or (list(inputs.keys())[0] if inputs else None)
    if not input_id or input_id not in inputs:
        raise ValueError("derive_columns requires 'input' in params or single input dataset")
    ds = inputs[input_id]
    columns = params.get("columns") or {}
    if not columns:
        raise ValueError("derive_columns requires 'columns' (dict: new_col -> expression)")

    out_rows = []
    for row in ds.rows:
        new_row = dict(row)
        for out_col, expr in columns.items():
            if isinstance(expr, str) and expr in row:
                new_row[out_col] = row[expr]
            elif isinstance(expr, str) and expr.startswith("year:"):
                # "year:date_col" -> year of date
                col = expr.split(":", 1)[1].strip()
                v = row.get(col)
                if hasattr(v, "year"):
                    new_row[out_col] = v.year
                elif v is not None:
                    import datetime
                    if isinstance(v, str):
                        try:
                            dt = datetime.datetime.fromisoformat(v.replace("Z", "+00:00"))
                            new_row[out_col] = dt.year
                        except Exception:
                            new_row[out_col] = v
                    else:
                        new_row[out_col] = v
                else:
                    new_row[out_col] = None
            elif isinstance(expr, str) and expr.startswith("quarter:"):
                col = expr.split(":", 1)[1].strip()
                v = row.get(col)
                if hasattr(v, "month"):
                    new_row[out_col] = (v.month - 1) // 3 + 1
                elif v is not None:
                    import datetime
                    if isinstance(v, str):
                        try:
                            dt = datetime.datetime.fromisoformat(v.replace("Z", "+00:00"))
                            new_row[out_col] = (dt.month - 1) // 3 + 1
                        except Exception:
                            new_row[out_col] = v
                    else:
                        new_row[out_col] = v
                else:
                    new_row[out_col] = None
            elif isinstance(expr, str) and expr.startswith("month:"):
                col = expr.split(":", 1)[1].strip()
                v = row.get(col)
                if hasattr(v, "month"):
                    new_row[out_col] = v.month
                elif v is not None:
                    import datetime
                    if isinstance(v, str):
                        try:
                            dt = datetime.datetime.fromisoformat(v.replace("Z", "+00:00"))
                            new_row[out_col] = dt.month
                        except Exception:
                            new_row[out_col] = v
                    else:
                        new_row[out_col] = v
                else:
                    new_row[out_col] = None
            elif isinstance(expr, str) and expr.startswith("day:"):
                col = expr.split(":", 1)[1].strip()
                v = row.get(col)
                if hasattr(v, "day"):
                    new_row[out_col] = v.day
                elif v is not None:
                    import datetime
                    if isinstance(v, str):
                        try:
                            dt = datetime.datetime.fromisoformat(v.replace("Z", "+00:00"))
                            new_row[out_col] = dt.day
                        except Exception:
                            new_row[out_col] = v
                    else:
                        new_row[out_col] = v
                else:
                    new_row[out_col] = None
            else:
                new_row[out_col] = row.get(expr) if isinstance(expr, str) else expr
        out_rows.append(new_row)

    output_id = params.get("output") or "result"
    return {output_id: Dataset(rows=out_rows)}


def _match_one(row: Dict[str, Any], c: Dict[str, Any]) -> bool:
    col = c.get("column")
    op = (c.get("op") or "==").strip()
    val = c.get("value")
    if col is None:
        return True
    cell = row.get(col)
    if op == "==":
        return cell == val
    if op == "!=":
        return cell != val
    if op in (">", ">=", "<", "<="):
        if cell is None or val is None:
            return False
        return (cell > val) if op == ">" else (cell >= val) if op == ">=" else (cell < val) if op == "<" else (cell <= val)
    return False


def _factor_filter(params: Dict[str, Any], inputs: Dict[str, Dataset]) -> Dict[str, Dataset]:
    """Keep rows where condition holds. Condition: column op value, or list of and'd conditions."""
    input_id = params.get("input") or (list(inputs.keys())[0] if inputs else None)
    if not input_id or input_id not in inputs:
        raise ValueError("filter requires 'input' in params or single input dataset")
    ds = inputs[input_id]
    condition = params.get("condition")
    if condition is None:
        raise ValueError("filter requires 'condition'")

    def row_matches(row: Dict[str, Any]) -> bool:
        if isinstance(condition, dict):
            return _match_one(row, condition)
        if isinstance(condition, list):
            return all(_match_one(row, c) for c in condition if isinstance(c, dict))
        return True

    out_rows = [r for r in ds.rows if row_matches(r)]
    output_id = params.get("output") or "result"
    return {output_id: Dataset(rows=out_rows)}


def _factor_select_columns(params: Dict[str, Any], inputs: Dict[str, Dataset]) -> Dict[str, Dataset]:
    """Select and optionally rename columns."""
    input_id = params.get("input") or (list(inputs.keys())[0] if inputs else None)
    if not input_id or input_id not in inputs:
        raise ValueError("select_columns requires 'input' in params or single input dataset")
    ds = inputs[input_id]
    columns = params.get("columns")  # list of col names, or dict old_name -> new_name
    if not columns:
        raise ValueError("select_columns requires 'columns' (list or dict)")

    if isinstance(columns, list):
        out_rows = [{k: r.get(k) for k in columns} for r in ds.rows]
    else:
        out_rows = [{new_k: r.get(old_k) for old_k, new_k in columns.items()} for r in ds.rows]

    output_id = params.get("output") or "result"
    return {output_id: Dataset(rows=out_rows)}


def _register_builtins() -> None:
    register_factor(
        "aggregate",
        name="聚合",
        description="按列分组并对度量列做 sum/count/avg/min/max 聚合",
        run=_factor_aggregate,
        params_schema={
            "input": "string (optional if single input)",
            "output": "string (optional, default result)",
            "group_by": "list of column names",
            "measures": "list of {column, agg: sum|count|avg|min|max, output?: name}",
        },
        category="aggregation",
    )
    register_factor(
        "derive_columns",
        name="派生列",
        description="从已有列或表达式派生新列，支持 year:, quarter:, month:, day: 从日期列提取",
        run=_factor_derive_columns,
        params_schema={
            "input": "string (optional)",
            "output": "string (optional)",
            "columns": "dict: new_column -> expression or column name",
        },
        category="transform",
    )
    register_factor(
        "filter",
        name="过滤",
        description="按条件过滤行，condition 为 {column, op, value} 或列表",
        run=_factor_filter,
        params_schema={
            "input": "string (optional)",
            "output": "string (optional)",
            "condition": "{column, op, value} or list of same",
        },
        category="transform",
    )
    register_factor(
        "select_columns",
        name="选择列",
        description="选择或重命名列",
        run=_factor_select_columns,
        params_schema={
            "input": "string (optional)",
            "output": "string (optional)",
            "columns": "list of names or dict old_name -> new_name",
        },
        category="transform",
    )


_register_builtins()
