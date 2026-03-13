"""
Config-driven workflow: one workflow class runs any process defined in JSON config.
No new code per workflow type — add a config file and (optionally) new activities.

Config format: workflow_type, params, steps (each step: id, type, input with "${...}" expressions),
optional result.success / result.reject templates. Rollback (approval + resume from step) is built-in.
"""
import inspect
from datetime import timedelta
from typing import Any, Dict, List, Optional

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from autofabric.workflows.base import WorkflowWithApprovalRollback
    from autofabric.work.activities import (
        copy_directory,
        excel_to_pdf,
        list_excel_files,
        read_excel_cell_b3,
        rename_files_by_fund_name,
        send_approval_notification,
        transaction_summary_compute,
        zip_folder,
    )


# Registry: step "type" (activity name) -> activity function. Add new activities here when you add new tools.
_ACTIVITY_REGISTRY: Dict[str, Any] = {
    "copy_directory": copy_directory,
    "list_excel_files": list_excel_files,
    "read_excel_cell_b3": read_excel_cell_b3,
    "rename_files_by_fund_name": rename_files_by_fund_name,
    "excel_to_pdf": excel_to_pdf,
    "zip_folder": zip_folder,
    "send_approval_notification": send_approval_notification,
    "transaction_summary_compute": transaction_summary_compute,
}


def _resolve_one(path: str, ctx: Dict[str, Any]) -> Any:
    """Resolve a single expression path like params.x or steps.a.b."""
    parts = path.strip().split(".")
    cur: Any = ctx
    for p in parts:
        if cur is None or not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    return cur


def _resolve_value(val: Any, ctx: Dict[str, Any]) -> Any:
    """Resolve ${params.x}, ${steps.step_id.key}, ${workflow_id}, ${run_id}. Supports inline ${...} in strings."""
    if isinstance(val, str):
        if val.startswith("${") and val.endswith("}") and val.count("${") == 1:
            return _resolve_one(val[2:-1].strip(), ctx)
        import re
        def repl(m: Any) -> str:
            v = _resolve_one(m.group(1), ctx)
            return str(v) if v is not None else m.group(0)
        return re.sub(r"\$\{([^}]+)\}", repl, val)
    if isinstance(val, dict):
        return {k: _resolve_value(v, ctx) for k, v in val.items()}
    if isinstance(val, list):
        return [_resolve_value(v, ctx) for v in val]
    return val


def _is_approval_step(step: Dict[str, Any]) -> bool:
    t = (step.get("type") or "").strip().lower()
    return t in ("signal", "approval", "wait_review")


@workflow.defn(name="ConfigurableStepWorkflow")
class ConfigurableStepWorkflow(WorkflowWithApprovalRollback):
    """
    Single workflow class that runs any config-defined process.
    Input: { workflow_type, params, steps [, result ] }. Steps come from config (passed at start).
    """

    def __init__(self) -> None:
        super().__init__()
        self._config_steps: List[Dict[str, Any]] = []
        self._upload_complete = False

    @workflow.signal
    def upload_complete(self) -> None:
        """User has uploaded files and clicked 开始执行; proceed from first activity."""
        self._upload_complete = True

    @workflow.query
    def workflow_state(self) -> Dict[str, Any]:
        """Override to add waiting_for upload_confirm when first step is upload."""
        state = super().workflow_state()
        if state.get("waiting_for") is not None:
            return state
        if self._phase == "running":
            steps = getattr(self, "_config_steps", []) or []
            activity_steps = [s for s in steps if not _is_approval_step(s)]
            if activity_steps and activity_steps[0].get("type") == "upload" and not getattr(self, "_upload_complete", False):
                state["waiting_for"] = {"tool_ui": "upload_confirm", "step_id": "upload"}
        return state

    def get_rollback_step_ids(self) -> List[str]:
        return [s["id"] for s in self._config_steps if not _is_approval_step(s)]

    async def run_steps_from(self, start_index: int, input: Any) -> Dict[str, Any]:
        steps: List[Dict[str, Any]] = (input or {}).get("steps") or []
        params: Dict[str, Any] = (input or {}).get("params") or {}
        result_tpl: Dict[str, Any] = (input or {}).get("result") or {}
        activity_timeout = timedelta(minutes=5)

        activity_steps = [s for s in steps if not _is_approval_step(s)]
        if not activity_steps:
            return {"fatal": True, "result": {"ok": False, "error": "No activity steps in config"}}

        # When first step is "upload", wait for upload_complete signal then skip that step (no activity)
        if start_index == 0 and activity_steps[0].get("type") == "upload":
            if not getattr(self, "_upload_complete", False):
                await workflow.wait_condition(
                    lambda: getattr(self, "_upload_complete", False),
                    timeout=timedelta(days=365),
                )
            start_index = 1

        info = workflow.info()
        ctx = {
            "params": params,
            "steps": self._step_outputs,
            "workflow_id": info.workflow_id or "",
            "run_id": info.run_id or "",
        }

        for i in range(start_index, len(activity_steps)):
            step = activity_steps[i]
            step_id = step.get("id") or step.get("type") or str(i)
            step_type = (step.get("type") or "").strip()
            if not step_type:
                return {"fatal": True, "result": {"ok": False, "error": f"Step {step_id} has no type", "step": step_id}}

            activity_fn = _ACTIVITY_REGISTRY.get(step_type)
            if not activity_fn:
                return {"fatal": True, "result": {"ok": False, "error": f"Unknown activity type: {step_type}", "step": step_id}}

            raw_input = step.get("input") or {}
            resolved = _resolve_value(raw_input, ctx)
            if not isinstance(resolved, dict):
                resolved = {}

            # Temporal SDK expects args (positional), not kwargs. Build args in activity param order.
            try:
                sig = inspect.signature(activity_fn)
                param_names = [p for p in sig.parameters if p != "self"]
                args = [resolved.get(name) for name in param_names]
            except (ValueError, TypeError):
                args = list(resolved.values()) if resolved else []

            try:
                out = await workflow.execute_activity(
                    activity_fn,
                    args=args,
                    start_to_close_timeout=activity_timeout,
                )
            except Exception as e:
                return {
                    "fatal": True,
                    "result": {
                        "ok": False,
                        "error": str(e),
                        "step": step_id,
                        "review_history": list(self._review_history),
                    },
                }

            self._step_outputs[step_id] = out
            ctx["steps"] = self._step_outputs

        # Build success/reject result from templates or defaults
        success_result = _resolve_value(result_tpl.get("success") or {"ok": True}, ctx)
        reject_result = _resolve_value(result_tpl.get("reject") or {"ok": False, "rejected": True, "message": "User rejected"}, ctx)
        if not isinstance(success_result, dict):
            success_result = {"ok": True}
        if not isinstance(reject_result, dict):
            reject_result = {"ok": False, "rejected": True}

        return {
            "at_approval": True,
            "success_result": success_result,
            "reject_result": reject_result,
        }

    @workflow.run
    async def run(self, input: Any) -> Dict[str, Any]:
        inp = input or {}
        self._config_steps = inp.get("steps") or []
        start = inp.get("start_from_step") or 0
        initial_outputs = inp.get("initial_step_outputs") if start > 0 else None
        return await self.run_with_approval_rollback(
            input, initial_start_index=start, initial_step_outputs=initial_outputs
        )
