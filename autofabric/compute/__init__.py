"""
Configurable computation engine: config-driven DAG of operations over datasets.

Input: multiple datasets (e.g. from Excel). Config defines inputs, operations (factors),
and outputs. Engine executes operations in dependency order and can export to Excel.

Aligned with workflow definitions and tools: computation definitions can live in store
or be passed as step input; engine is dependency-free from Temporal and can be invoked
from an activity or tool.
"""
from __future__ import annotations

from .dataset import Dataset
from .config import (
    ComputationConfig,
    load_config,
    load_config_from_yaml,
    validate_config,
    build_execution_order,
)
from .registry import get_all_factors, get_factor_meta, register_factor, run_factor
from .engine import run_computation, ComputationResult
from . import io

__all__ = [
    "Dataset",
    "ComputationConfig",
    "load_config",
    "load_config_from_yaml",
    "validate_config",
    "build_execution_order",
    "get_all_factors",
    "get_factor_meta",
    "register_factor",
    "run_factor",
    "run_computation",
    "ComputationResult",
    "io",
]
