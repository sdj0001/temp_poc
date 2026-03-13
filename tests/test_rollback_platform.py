"""
E2E test for platform rollback: approve -> reject+resume -> continue -> approve.
Uses a minimal workflow (no activities) that extends WorkflowWithApprovalRollback.
"""
import asyncio
import pytest
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker
from temporalio import workflow

# Import base and define minimal workflow in test to avoid activity deps
with workflow.unsafe.imports_passed_through():
    from autofabric.workflows.base import WorkflowWithApprovalRollback


@workflow.defn(name="MinimalRollbackWorkflow")
class MinimalRollbackWorkflow(WorkflowWithApprovalRollback):
    """Minimal workflow: no activities, run_steps_from always returns at_approval."""

    def get_rollback_step_ids(self):
        return ["step0", "step1"]

    async def run_steps_from(self, start_index: int, input):
        # No activities; go straight to approval
        return {
            "at_approval": True,
            "success_result": {"ok": True, "approved": True},
            "reject_result": {"ok": False, "rejected": True, "message": "User rejected"},
        }

    @workflow.run
    async def run(self, input):
        return await self.run_with_approval_rollback(input)


async def _wait_for_phase(handle, phase: str, max_wait_sec: float = 10.0):
    import time
    state = None
    start = time.monotonic()
    while (time.monotonic() - start) < max_wait_sec:
        state = await handle.query(MinimalRollbackWorkflow.workflow_state)
        if (state or {}).get("phase") == phase:
            return state
        await asyncio.sleep(0.1)
    raise AssertionError(f"Timeout waiting for phase={phase}, last state={state}")


@pytest.mark.asyncio
async def test_rollback_reject_then_continue_then_approve():
    """Full cycle: start -> waiting_review -> reject+resume -> waiting_fix -> continue -> waiting_review -> approve -> done."""
    async with await WorkflowEnvironment.start_time_skipping() as env:
        task_queue = "test-rollback-queue"
        worker = Worker(
            env.client,
            task_queue=task_queue,
            workflows=[MinimalRollbackWorkflow],
        )
        async with worker:
            handle = await env.client.start_workflow(
                MinimalRollbackWorkflow.run,
                {},
                id="test-rollback-1",
                task_queue=task_queue,
            )

            # Wait until workflow is waiting for review
            state = await _wait_for_phase(handle, "waiting_review")
            assert state is not None
            assert state.get("phase") == "waiting_review"
            assert state.get("rollback_step_ids") == ["step0", "step1"]

            # Reject and ask to resume from step0
            await handle.signal(MinimalRollbackWorkflow.review_result, args=(False, "step0", "reject comment"))

            # Should move to waiting_fix
            state = await _wait_for_phase(handle, "waiting_fix")
            assert state.get("resume_from_step") == "step0"
            assert state.get("resume_from_index") == 0
            assert state.get("rollback_step_ids") == ["step0", "step1"]
            review_history = state.get("review_history") or []
            assert len(review_history) >= 1
            assert review_history[-1].get("action") == "review"
            assert review_history[-1].get("approved") is False
            assert review_history[-1].get("resume_from_step") == "step0"
            assert review_history[-1].get("comments") == "reject comment"

            # Continue after fix
            await handle.signal(MinimalRollbackWorkflow.continue_after_fix, args=("fixed",))

            # Should be waiting_review again
            state = await _wait_for_phase(handle, "waiting_review")
            assert len(state.get("review_history") or []) >= 2
            assert (state.get("review_history") or [])[-1].get("action") == "continue_after_fix"
            assert (state.get("review_history") or [])[-1].get("comments") == "fixed"

            # Approve
            await handle.signal(MinimalRollbackWorkflow.review_result, args=(True, None, "approved"))

            result = await handle.result()
            assert result.get("ok") is True
            assert result.get("approved") is True
            history = result.get("review_history") or []
            assert len(history) == 3
            assert history[0].get("action") == "review" and history[0].get("approved") is False
            assert history[1].get("action") == "continue_after_fix"
            assert history[2].get("action") == "review" and history[2].get("approved") is True


@pytest.mark.asyncio
async def test_rollback_resume_from_step1_has_resume_from_index_one():
    """When rejecting and resuming from step1, workflow_state must include resume_from_index=1."""
    async with await WorkflowEnvironment.start_time_skipping() as env:
        task_queue = "test-rollback-index-queue"
        worker = Worker(env.client, task_queue=task_queue, workflows=[MinimalRollbackWorkflow])
        async with worker:
            handle = await env.client.start_workflow(
                MinimalRollbackWorkflow.run,
                {},
                id="test-rollback-index",
                task_queue=task_queue,
            )
            await _wait_for_phase(handle, "waiting_review")
            await handle.signal(MinimalRollbackWorkflow.review_result, args=(False, "step1", "redo from step1"))
            state = await _wait_for_phase(handle, "waiting_fix")
            assert state.get("resume_from_step") == "step1"
            assert state.get("resume_from_index") == 1
            assert state.get("rollback_step_ids") == ["step0", "step1"]


@pytest.mark.asyncio
async def test_rollback_reject_only_end():
    """Reject without resume: workflow ends with rejected result."""
    async with await WorkflowEnvironment.start_time_skipping() as env:
        task_queue = "test-rollback-end-queue"
        worker = Worker(env.client, task_queue=task_queue, workflows=[MinimalRollbackWorkflow])
        async with worker:
            handle = await env.client.start_workflow(
                MinimalRollbackWorkflow.run,
                {},
                id="test-rollback-2",
                task_queue=task_queue,
            )
            await _wait_for_phase(handle, "waiting_review")
            await handle.signal(MinimalRollbackWorkflow.review_result, args=(False, None, "just reject"))
            result = await handle.result()
            assert result.get("ok") is False
            assert result.get("rejected") is True
            assert len(result.get("review_history") or []) == 1
