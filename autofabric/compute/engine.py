"""
Computation engine: run a config-driven DAG of factors over datasets.

Input: ComputationConfig + dict of initial datasets (id -> Dataset).
Output: ComputationResult with all datasets and optional export paths.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

from .config import ComputationConfig, build_execution_order
from .dataset import Dataset
from .registry import run_factor


@dataclass
class ComputationResult:
    """Result of run_computation."""
    datasets: Dict[str, Dataset] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)
    export_paths: Dict[str, str] = field(default_factory=dict)  # dataset id -> path

    @property
    def success(self) -> bool:
        return len(self.errors) == 0


def run_computation(
    config: ComputationConfig,
    input_datasets: Dict[str, Dataset],
) -> ComputationResult:
    """
    Execute the computation DAG. input_datasets must contain all config.input_ids().
    Returns ComputationResult with datasets (including intermediates and outputs)
    and any errors. Export is not performed here; use io.export_to_excel etc. separately.
    """
    result = ComputationResult()
    # Validate we have all input datasets
    for iid in config.input_ids():
        if iid not in input_datasets:
            result.errors.append(f"Missing input dataset: {iid}")
    if result.errors:
        return result

    datasets: Dict[str, Dataset] = dict(input_datasets)
    order = build_execution_order(config)

    for op in order:
        try:
            # Build params: merge op.params with input/output mapping for single-input factors
            params = dict(op.params)
            if len(op.inputs) == 1:
                params.setdefault("input", op.inputs[0])
            if len(op.outputs) == 1:
                params.setdefault("output", op.outputs[0])

            inputs_for_op = {k: datasets[k] for k in op.inputs if k in datasets}
            out = run_factor(op.type, params, inputs_for_op)
            for oid, ds in out.items():
                datasets[oid] = ds
        except Exception as e:
            result.errors.append(f"Operation {op.type} (outputs {op.outputs}): {e}")
            # Continue to collect further errors if desired; we stop filling datasets for failed op
            break

    result.datasets = datasets
    return result
