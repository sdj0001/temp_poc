"""
Store package: workflow definitions and workflow runs with step-level tracking and resume.

Layout:
  workflow-definitions/<workflow_definition_id>/<version>/  (definition.yaml, steps.yaml, config.json, templates/)
  workflow-runs/<workflow_definition_id>/<workflow_id>/<run_id>/  (run_metadata.json, initial_input/, steps/, final_output/)
"""
from __future__ import annotations

from autofabric.store.definitions import load_workflow_definition
from autofabric.store.runs import (
    create_run_dir,
    get_run_metadata,
    get_step_metadata,
    list_run_steps,
    resume_from_step,
    update_run_metadata,
    update_step_metadata,
    write_step_io_to_run,
    copy_step_output_to_next_input,
    set_final_output,
    get_run_dir_path,
    get_step_dir_path,
)

__all__ = [
    "load_workflow_definition",
    "create_run_dir",
    "get_run_metadata",
    "update_run_metadata",
    "get_step_metadata",
    "update_step_metadata",
    "list_run_steps",
    "resume_from_step",
    "write_step_io_to_run",
    "copy_step_output_to_next_input",
    "set_final_output",
    "get_run_dir_path",
    "get_step_dir_path",
]
