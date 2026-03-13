"""
Computation config: inputs, operations (factors), outputs.

Config is a dict (from YAML/JSON). Structure:
  inputs: [{ id, source, ... }]
  operations: [{ id?, type, inputs, outputs, params }]
  outputs: [{ dataset, export? }]  optional
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore


@dataclass
class InputDef:
    """One input dataset definition."""
    id: str
    source: str  # "inline" | "excel" | "file"
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class OperationDef:
    """One operation in the pipeline."""
    type: str
    inputs: List[str]  # dataset ids
    outputs: List[str]  # dataset ids (usually one)
    params: Dict[str, Any] = field(default_factory=dict)
    id: Optional[str] = None


@dataclass
class OutputDef:
    """Export target for a dataset."""
    dataset: str
    params: Dict[str, Any] = field(default_factory=dict)  # e.g. sheet_name, path


@dataclass
class ComputationConfig:
    """Full computation definition."""
    inputs: List[InputDef] = field(default_factory=list)
    operations: List[OperationDef] = field(default_factory=list)
    outputs: List[OutputDef] = field(default_factory=list)

    def input_ids(self) -> List[str]:
        return [i.id for i in self.inputs]

    def all_dataset_ids(self) -> List[str]:
        """All dataset ids (inputs + every output from operations)."""
        out = set(self.input_ids())
        for op in self.operations:
            out.update(op.outputs)
        return sorted(out)


def _parse_input(raw: Dict[str, Any]) -> InputDef:
    return InputDef(
        id=str(raw["id"]),
        source=str(raw.get("source", "inline")),
        params=dict(raw.get("params") or {}),
    )


def _parse_operation(raw: Dict[str, Any]) -> OperationDef:
    return OperationDef(
        type=str(raw["type"]),
        inputs=list(raw.get("inputs") or []),
        outputs=list(raw.get("outputs") or []),
        params=dict(raw.get("params") or {}),
        id=raw.get("id"),
    )


def _parse_output(raw: Dict[str, Any]) -> OutputDef:
    return OutputDef(
        dataset=str(raw["dataset"]),
        params=dict(raw.get("params") or {}),
    )


def load_config(data: Dict[str, Any]) -> ComputationConfig:
    """Build ComputationConfig from dict (e.g. from YAML/JSON)."""
    inputs = [_parse_input(x) for x in (data.get("inputs") or [])]
    operations = [_parse_operation(x) for x in (data.get("operations") or [])]
    outputs = [_parse_output(x) for x in (data.get("outputs") or [])]
    return ComputationConfig(inputs=inputs, operations=operations, outputs=outputs)


def load_config_from_yaml(text: str) -> ComputationConfig:
    """Load config from YAML string."""
    if yaml is None:
        raise RuntimeError("PyYAML is required for YAML config: pip install PyYAML")
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError("Config must be a YAML object")
    return load_config(data)


def validate_config(config: ComputationConfig) -> List[str]:
    """
    Validate config: references, no cycles, factor types exist.
    Returns list of error messages; empty if valid.
    """
    from .registry import get_factor_meta

    errors: List[str] = []
    input_ids = set(config.input_ids())

    for op in config.operations:
        if not op.type:
            errors.append(f"Operation missing 'type': {op}")
            continue
        meta = get_factor_meta(op.type)
        if meta is None:
            errors.append(f"Unknown factor type: {op.type}")
        for inp in op.inputs:
            if inp not in input_ids:
                errors.append(f"Operation {op.type} input '{inp}' is not an input or output of a prior operation")
        for out in op.outputs:
            input_ids.add(out)

    # Check outputs reference existing datasets
    for o in config.outputs:
        if o.dataset not in input_ids:
            errors.append(f"Output dataset '{o.dataset}' not defined")

    # Cycle check: build graph and topsort
    try:
        build_execution_order(config)
    except ValueError as e:
        errors.append(str(e))

    return errors


def build_execution_order(config: ComputationConfig) -> List[OperationDef]:
    """Topological order of operations. Raises ValueError if cycle."""
    # id -> set of dataset ids that this op produces
    produced: Dict[str, List[str]] = {}  # op index -> output ids
    # which datasets exist before each op
    available: set = set(config.input_ids())
    order: List[int] = []
    remaining = list(range(len(config.operations)))

    while remaining:
        chosen = None
        for i in remaining:
            op = config.operations[i]
            if all(inp in available for inp in op.inputs):
                chosen = i
                break
        if chosen is None:
            raise ValueError("Cycle or missing input in operations dependency graph")
        order.append(chosen)
        op = config.operations[chosen]
        available.update(op.outputs)
        remaining.remove(chosen)

    return [config.operations[i] for i in order]
