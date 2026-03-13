"""
Automated tests for the configurable computation engine (autofabric.compute).

Covers: Dataset, config load/validate, execution order, built-in factors,
full pipeline (derive + aggregate), Excel I/O.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from autofabric.compute import (
    Dataset,
    ComputationConfig,
    load_config,
    load_config_from_yaml,
    validate_config,
    build_execution_order,
    get_all_factors,
    get_factor_meta,
    register_factor,
    run_factor,
    run_computation,
    ComputationResult,
    io,
)


# --- Dataset ---


def test_dataset_empty():
    ds = Dataset()
    assert ds.row_count() == 0
    assert ds.columns() == []


def test_dataset_from_rows():
    ds = Dataset(rows=[{"a": 1, "b": 2}, {"a": 3, "b": 4}])
    assert ds.row_count() == 2
    assert sorted(ds.columns()) == ["a", "b"]
    assert ds.rows[0]["a"] == 1


def test_dataset_copy():
    ds = Dataset(rows=[{"x": 1}])
    ds2 = ds.copy()
    ds2.rows[0]["x"] = 99
    assert ds.rows[0]["x"] == 1


# --- Config ---


def test_load_config():
    data = {
        "inputs": [{"id": "raw", "source": "excel", "params": {}}],
        "operations": [
            {"type": "derive_columns", "inputs": ["raw"], "outputs": ["with_time"], "params": {"columns": {"year": "year:date"}}},
            {"type": "aggregate", "inputs": ["with_time"], "outputs": ["by_year"], "params": {"group_by": ["year"], "measures": [{"column": "amount", "agg": "sum"}]}},
        ],
        "outputs": [{"dataset": "by_year", "params": {"path": "out.xlsx"}}],
    }
    config = load_config(data)
    assert len(config.inputs) == 1
    assert config.inputs[0].id == "raw"
    assert len(config.operations) == 2
    assert config.operations[1].type == "aggregate"
    assert "by_year" in config.all_dataset_ids()


def test_load_config_from_yaml():
    yaml_text = """
inputs:
  - id: raw
    source: excel
operations:
  - type: filter
    inputs: [raw]
    outputs: [filtered]
    params:
      condition: { column: status, op: "==", value: ok }
outputs: []
"""
    config = load_config_from_yaml(yaml_text)
    assert config.inputs[0].id == "raw"
    assert config.operations[0].type == "filter"


def test_build_execution_order():
    config = load_config({
        "inputs": [{"id": "a"}],
        "operations": [
            {"type": "derive_columns", "inputs": ["a"], "outputs": ["b"]},
            {"type": "aggregate", "inputs": ["b"], "outputs": ["c"]},
        ],
    })
    order = build_execution_order(config)
    assert len(order) == 2
    assert order[0].type == "derive_columns"
    assert order[1].type == "aggregate"


def test_build_execution_order_cycle_raises():
    # b depends on c, c depends on b -> cycle
    config = load_config({
        "inputs": [{"id": "a"}],
        "operations": [
            {"type": "aggregate", "inputs": ["c"], "outputs": ["b"]},
            {"type": "aggregate", "inputs": ["b"], "outputs": ["c"]},
        ],
    })
    with pytest.raises(ValueError, match="Cycle"):
        build_execution_order(config)


def test_validate_config_unknown_factor():
    config = load_config({
        "inputs": [{"id": "x"}],
        "operations": [{"type": "nonexistent", "inputs": ["x"], "outputs": ["y"]}],
    })
    errs = validate_config(config)
    assert any("Unknown factor" in e for e in errs)


def test_validate_config_missing_input():
    config = load_config({
        "inputs": [{"id": "a"}],
        "operations": [{"type": "aggregate", "inputs": ["b"], "outputs": ["c"]}],
    })
    errs = validate_config(config)
    assert any("not an input" in e or "b" in e for e in errs)


# --- Factors ---


def test_get_all_factors():
    factors = get_all_factors()
    assert len(factors) >= 4
    ids = [f["id"] for f in factors]
    assert "aggregate" in ids
    assert "derive_columns" in ids
    assert "filter" in ids


def test_factor_aggregate():
    ds = Dataset(rows=[
        {"year": 2023, "amount": 10},
        {"year": 2023, "amount": 20},
        {"year": 2024, "amount": 5},
    ])
    out = run_factor("aggregate", {"group_by": ["year"], "measures": [{"column": "amount", "agg": "sum", "output": "total"}]}, {"raw": ds})
    assert "result" in out or "total" in out
    result_ds = out.get("result") or out.get("total") or list(out.values())[0]
    assert result_ds.row_count() == 2
    by_year = {r["year"]: r for r in result_ds.rows}
    assert by_year[2023]["total"] == 30
    assert by_year[2024]["total"] == 5


def test_factor_derive_columns_year():
    import datetime
    ds = Dataset(rows=[
        {"date": datetime.date(2023, 6, 15), "amount": 1},
        {"date": datetime.date(2024, 1, 1), "amount": 2},
    ])
    out = run_factor("derive_columns", {"columns": {"year": "year:date", "month": "month:date"}}, {"raw": ds})
    result = list(out.values())[0]
    assert result.rows[0]["year"] == 2023
    assert result.rows[0]["month"] == 6
    assert result.rows[1]["year"] == 2024


def test_factor_filter():
    ds = Dataset(rows=[
        {"status": "ok", "v": 1},
        {"status": "skip", "v": 2},
        {"status": "ok", "v": 3},
    ])
    out = run_factor("filter", {"condition": {"column": "status", "op": "==", "value": "ok"}}, {"raw": ds})
    result = list(out.values())[0]
    assert result.row_count() == 2
    assert all(r["status"] == "ok" for r in result.rows)


def test_factor_select_columns():
    ds = Dataset(rows=[{"a": 1, "b": 2, "c": 3}])
    out = run_factor("select_columns", {"columns": ["a", "c"]}, {"raw": ds})
    result = list(out.values())[0]
    assert result.columns() == ["a", "c"]
    assert result.rows[0] == {"a": 1, "c": 3}


# --- Engine run_computation ---


def test_run_computation_full_pipeline():
    import datetime
    raw = Dataset(rows=[
        {"date": datetime.date(2023, 3, 1), "amount": 100},
        {"date": datetime.date(2023, 3, 2), "amount": 200},
        {"date": datetime.date(2023, 4, 1), "amount": 50},
        {"date": datetime.date(2024, 1, 1), "amount": 300},
    ])
    config = load_config({
        "inputs": [{"id": "raw"}],
        "operations": [
            {"type": "derive_columns", "inputs": ["raw"], "outputs": ["with_time"], "params": {"columns": {"year": "year:date", "month": "month:date"}}},
            {"type": "aggregate", "inputs": ["with_time"], "outputs": ["by_year"], "params": {"group_by": ["year"], "measures": [{"column": "amount", "agg": "sum", "output": "total"}]}},
            {"type": "aggregate", "inputs": ["with_time"], "outputs": ["by_month"], "params": {"group_by": ["year", "month"], "measures": [{"column": "amount", "agg": "sum", "output": "total"}]}},
        ],
        "outputs": [],
    })
    result = run_computation(config, {"raw": raw})
    assert result.success
    assert "raw" in result.datasets
    assert "with_time" in result.datasets
    assert "by_year" in result.datasets
    assert "by_month" in result.datasets
    by_year = {r["year"]: r["total"] for r in result.datasets["by_year"].rows}
    assert by_year[2023] == 350
    assert by_year[2024] == 300
    assert len(result.datasets["by_month"].rows) == 3


def test_run_computation_missing_input():
    config = load_config({"inputs": [{"id": "x"}], "operations": []})
    result = run_computation(config, {})
    assert not result.success
    assert any("Missing" in e for e in result.errors)


# --- Excel I/O ---


@pytest.fixture
def temp_dir():
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


def test_read_write_excel_roundtrip(temp_dir):
    ds = Dataset(rows=[{"a": 1, "b": 2}, {"a": 3, "b": 4}])
    path = temp_dir / "out.xlsx"
    io.write_excel(ds, str(path), sheet_name="Data")
    assert path.is_file()
    back = io.read_excel(str(path), sheet_name="Data")
    assert back.row_count() == 2
    assert back.columns() == ["a", "b"]
    assert back.rows[0]["a"] == 1


def test_write_excel_multi(temp_dir):
    d1 = Dataset(rows=[{"x": 1}])
    d2 = Dataset(rows=[{"y": 2}])
    path = temp_dir / "multi.xlsx"
    io.write_excel_multi({"sheet1": d1, "sheet2": d2}, str(path), {"sheet1": "First", "sheet2": "Second"})
    assert path.is_file()
    first = io.read_excel(str(path), sheet_name="First")
    second = io.read_excel(str(path), sheet_name="Second")
    assert first.rows[0]["x"] == 1
    assert second.rows[0]["y"] == 2


def test_export_outputs_from_config(temp_dir):
    ds = Dataset(rows=[{"k": 1}])
    output_defs = [{"dataset": "res", "params": {"path": "exported.xlsx", "sheet_name": "Result"}}]
    written = io.export_outputs_from_config(output_defs, {"res": ds}, str(temp_dir))
    assert written["res"] == str(temp_dir / "exported.xlsx")
    assert (temp_dir / "exported.xlsx").is_file()


# --- Register custom factor ---


def test_register_custom_factor():
    def my_factor(params, inputs):
        ds = list(inputs.values())[0]
        n = params.get("n", 0)
        return {"out": Dataset(rows=ds.rows[:n])}

    register_factor("take_n", "取前N行", "Take first N rows", my_factor)
    meta = get_factor_meta("take_n")
    assert meta["name"] == "取前N行"
    ds = Dataset(rows=[{"a": 1}, {"a": 2}, {"a": 3}])
    out = run_factor("take_n", {"n": 2}, {"x": ds})
    assert out["out"].row_count() == 2
