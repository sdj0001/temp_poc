"""
Platform base for workflows that need approval + rollback.

Any workflow that inherits WorkflowWithApprovalRollback and implements
  - get_rollback_step_ids() -> list of step id strings
  - run_steps_from(start_index, input) -> dict (see below)
gets by default:
  - review_result(approved, resume_from_step, comments) signal
  - continue_after_fix(comments) signal
  - workflow_state query (phase, resume_from_step, review_history)
  - Loop: run steps -> wait review -> if reject+resume wait continue -> re-run from step
"""
from datetime import timedelta
from typing import Any, Dict, List, Optional

from temporalio import workflow


def _iso_ts() -> str:
    try:
        return workflow.now().isoformat()
    except Exception:
        return ""


class WorkflowWithApprovalRollback:
    """
    Base class for workflows that support approval with optional rollback to a step.
    Do not use @workflow.defn on this class; use it as a base for your workflow class.
    """

    def __init__(self) -> None:
        self._step_outputs: Dict[str, Any] = {}
        self._review_history: List[Dict[str, Any]] = []
        self._review_signal: Optional[tuple] = None  # (approved, resume_from_step, comments)
        self._continue_signal = False
        self._phase: str = "running"  # running | waiting_review | waiting_fix
        self._resume_from_step: Optional[str] = None  # when waiting_fix
        self._initial_start_index: int = 0  # for replay-from-step; used by API to build full steps list
        self._initial_step_outputs: Optional[Dict[str, Any]] = None

    # --- Subclass must implement ---

    def get_rollback_step_ids(self) -> List[str]:
        """Ordered list of step ids that the user can rollback to (e.g. activity names)."""
        raise NotImplementedError

    async def run_steps_from(self, start_index: int, input: Any) -> Dict[str, Any]:
        """
        Run steps from start_index to the approval point (inclusive: send notification then stop).
        Return:
          - {"fatal": True, "result": {...}}  -> workflow returns result and exits
          - {"at_approval": True, "success_result": {...}, "reject_result": {...}}
            -> base will wait for review signal; success_result/reject_result used for final return
        """
        raise NotImplementedError

    # --- Signals (platform default) ---

    @workflow.signal
    def review_result(
        self,
        approved: bool,
        resume_from_step: Optional[str] = None,
        comments: Optional[str] = None,
    ) -> None:
        """Approve, or reject (optionally with step to resume from). Comments stored in history."""
        self._review_history.append({
            "action": "review",
            "approved": approved,
            "resume_from_step": resume_from_step or None,
            "comments": (comments or "").strip(),
            "timestamp": _iso_ts(),
        })
        self._review_signal = (approved, resume_from_step, (comments or "").strip())

    @workflow.signal
    def continue_after_fix(self, comments: Optional[str] = None) -> None:
        """User has finished fixing; run from the chosen step again."""
        self._review_history.append({
            "action": "continue_after_fix",
            "comments": (comments or "").strip(),
            "timestamp": _iso_ts(),
        })
        self._continue_signal = True

    @workflow.query
    def workflow_state(self) -> Dict[str, Any]:
        """Phase, resume_from_step, resume_from_index, review_history, rollback_step_ids, initial_start_index, initial_step_outputs, waiting_for for UI."""
        step_ids = self.get_rollback_step_ids()
        resume_from_index: Optional[int] = None
        if self._phase == "waiting_fix" and self._resume_from_step and self._resume_from_step in step_ids:
            resume_from_index = step_ids.index(self._resume_from_step)
        # Generic: when waiting for review, expose tool_ui for framework to render approval UI via hook
        waiting_for: Optional[Dict[str, Any]] = None
        if self._phase == "waiting_review":
            waiting_for = {"tool_ui": "approval", "step_id": "approval"}
        return {
            "phase": self._phase,
            "resume_from_step": self._resume_from_step,
            "resume_from_index": resume_from_index,
            "review_history": list(self._review_history),
            "rollback_step_ids": step_ids,
            "initial_start_index": self._initial_start_index,
            "initial_step_outputs": dict(self._initial_step_outputs) if self._initial_step_outputs else None,
            "waiting_for": waiting_for,
        }

    # --- Shared approval loop (call from your @workflow.run) ---

    async def run_with_approval_rollback(
        self,
        input: Any,
        initial_start_index: int = 0,
        initial_step_outputs: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Run the step loop, wait for review, handle reject+resume and continue.
        Call this from your workflow's run() and implement get_rollback_step_ids + run_steps_from.
        When re-running from a step (e.g. after COMPLETED), pass initial_start_index and initial_step_outputs
        so steps before that index are skipped and their outputs are used.
        """
        step_ids = self.get_rollback_step_ids()
        self._initial_start_index = initial_start_index
        self._initial_step_outputs = dict(initial_step_outputs) if initial_step_outputs else None
        start_index = initial_start_index
        if initial_step_outputs:
            self._step_outputs.update(initial_step_outputs)
        timeout = timedelta(days=365)

        while True:
            self._phase = "running"
            self._resume_from_step = None

            out = await self.run_steps_from(start_index, input)

            if out.get("fatal"):
                result = out.get("result") or {}
                if isinstance(result, dict) and "review_history" not in result:
                    result = {**result, "review_history": list(self._review_history)}
                return result

            if not out.get("at_approval"):
                return {**out, "review_history": list(self._review_history)}

            success_result = out.get("success_result") or {}
            reject_result = out.get("reject_result") or {}
            if isinstance(success_result, dict) and "review_history" not in success_result:
                success_result = {**success_result, "review_history": list(self._review_history)}
            if isinstance(reject_result, dict) and "review_history" not in reject_result:
                reject_result = {**reject_result, "review_history": list(self._review_history)}

            self._phase = "waiting_review"
            await workflow.wait_condition(
                lambda: self._review_signal is not None,
                timeout=timeout,
            )
            approved, resume_from_step, _ = self._review_signal
            self._review_signal = None

            if approved:
                if isinstance(success_result, dict):
                    success_result = {**success_result, "review_history": list(self._review_history)}
                return success_result

            if resume_from_step is None:
                if isinstance(reject_result, dict):
                    reject_result = {**reject_result, "review_history": list(self._review_history)}
                return reject_result

            if resume_from_step not in step_ids:
                return {
                    "ok": False,
                    "rejected": True,
                    "error": f"Invalid resume_from_step: {resume_from_step}",
                    "review_history": list(self._review_history),
                }

            start_index = step_ids.index(resume_from_step)
            self._phase = "waiting_fix"
            self._resume_from_step = resume_from_step
            await workflow.wait_condition(lambda: self._continue_signal, timeout=timeout)
            self._continue_signal = False
