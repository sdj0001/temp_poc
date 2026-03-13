"""
Fund Package workflow: 第一步为「上传文件」(step type upload，等待 signal)；然后 list Excel → read B3 → rename → excel_to_pdf → zip → review.
zip 步骤可配置 zip_require_password：为 True 时等待用户通过 signal 输入密码再加密打包。
"""
from datetime import timedelta
from typing import Any, Dict, List, Optional

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from autofabric.workflows.base import WorkflowWithApprovalRollback
    from autofabric.work.activities import (
        excel_to_pdf,
        list_excel_files,
        read_excel_cell_b3,
        rename_files_by_fund_name,
        send_approval_notification,
        zip_folder,
    )
    from autofabric.data import FundPackageInput

# 第一步 upload 为可选 step（本 workflow 需要）；后续为活动步骤
STEP_IDS = [
    "upload",
    "list_excel_files",
    "read_excel_cell_b3",
    "rename_files_by_fund_name",
    "excel_to_pdf",
    "zip_folder",
]


@workflow.defn(name="FundPackageWorkflow")
class FundPackageWorkflow(WorkflowWithApprovalRollback):
    """Step 0: wait for upload_complete signal. Then list Excel in input_dir, read B3, rename, excel_to_pdf, zip, wait for review."""

    def __init__(self) -> None:
        super().__init__()
        self._upload_complete = False
        self._zip_password: Optional[str] = None
        self._waiting_zip_password = False

    @workflow.signal
    def upload_complete(self) -> None:
        """User has uploaded files and clicked 开始执行; proceed to list_excel_files."""
        self._upload_complete = True

    @workflow.signal
    def zip_password(self, password: str) -> None:
        """User has entered the ZIP password; proceed with encrypted zip (only when zip_require_password is True)."""
        if password is not None and isinstance(password, str) and password.strip():
            self._zip_password = password.strip()

    @workflow.query
    def zip_password_status(self) -> Dict[str, Any]:
        """Return whether the workflow is waiting for the user to input ZIP password. (Legacy; prefer workflow_state.waiting_for.)"""
        return {"waiting": getattr(self, "_waiting_zip_password", False)}

    @workflow.query
    def workflow_state(self) -> Dict[str, Any]:
        """Override to add waiting_for for upload_confirm and zip_password (approval comes from base)."""
        state = super().workflow_state()
        if state.get("waiting_for") is not None:
            return state
        if self._phase == "running":
            if getattr(self, "_waiting_zip_password", False):
                state["waiting_for"] = {"tool_ui": "zip_password", "step_id": "zip_folder"}
            elif not getattr(self, "_upload_complete", True):
                state["waiting_for"] = {"tool_ui": "upload_confirm", "step_id": "upload"}
            else:
                state["waiting_for"] = None
        return state

    def get_rollback_step_ids(self) -> List[str]:
        return list(STEP_IDS)

    async def run_steps_from(self, start_index: int, input: FundPackageInput) -> Dict[str, Any]:
        activity_timeout = timedelta(minutes=5)
        input_dir = input.input_dir
        work_dir = input.work_dir
        expected = input.expected_file_count
        zip_path = input.zip_path or f"{work_dir.rstrip('/')}/funds.zip"

        for i in range(start_index, len(STEP_IDS)):
            step_id = STEP_IDS[i]
            if step_id == "upload":
                await workflow.wait_condition(lambda: self._upload_complete)
                continue
            if step_id == "list_excel_files":
                list_out = await workflow.execute_activity(
                    list_excel_files,
                    args=[input_dir],
                    start_to_close_timeout=activity_timeout,
                )
                self._step_outputs["list_excel_files"] = list_out
                if list_out["count"] == 0:
                    return {
                        "fatal": True,
                        "result": {
                            "ok": False,
                            "error": "No Excel files found in input directory",
                            "step": "list_excel_files",
                        },
                    }
            elif step_id == "read_excel_cell_b3":
                rows = self._step_outputs["list_excel_files"]["rows"]
                read_out = await workflow.execute_activity(
                    read_excel_cell_b3,
                    args=[rows, input.fund_name_cell, "Sheet1"],
                    start_to_close_timeout=activity_timeout,
                )
                self._step_outputs["read_excel_cell_b3"] = read_out
            elif step_id == "rename_files_by_fund_name":
                rows_with_fund = self._step_outputs["read_excel_cell_b3"]["rows"]
                rename_out = await workflow.execute_activity(
                    rename_files_by_fund_name,
                    args=[rows_with_fund, work_dir],
                    start_to_close_timeout=activity_timeout,
                )
                self._step_outputs["rename_files_by_fund_name"] = rename_out
            elif step_id == "excel_to_pdf":
                renamed_rows = self._step_outputs["rename_files_by_fund_name"]["rows"]
                sheet_indices = getattr(input, "excel_sheet_indices", None)
                pdf_out = await workflow.execute_activity(
                    excel_to_pdf,
                    args=[renamed_rows, work_dir, "file", "pdf_file", sheet_indices],
                    start_to_close_timeout=activity_timeout,
                )
                self._step_outputs["excel_to_pdf"] = pdf_out
            elif step_id == "zip_folder":
                pdf_rows = self._step_outputs["excel_to_pdf"]["rows"]
                if len(pdf_rows) != expected:
                    return {
                        "fatal": True,
                        "result": {
                            "ok": False,
                            "error": (
                                f"Expected {expected} PDFs to zip, got {len(pdf_rows)}. "
                                "Cannot create zip until all files are present."
                            ),
                            "step": "zip_folder",
                            "count": len(pdf_rows),
                            "expected": expected,
                        },
                    }
                zip_pwd: Optional[str] = None
                if getattr(input, "zip_require_password", False):
                    self._waiting_zip_password = True
                    self._zip_password = None
                    await workflow.wait_condition(lambda: self._zip_password is not None)
                    self._waiting_zip_password = False
                    zip_pwd = self._zip_password
                # 加密 ZIP 较慢，单独给更长超时；带心跳避免长时间加密被判定超时
                zip_timeout = timedelta(minutes=30) if zip_pwd else activity_timeout
                zip_opts: Dict[str, Any] = {"start_to_close_timeout": zip_timeout}
                if zip_pwd:
                    zip_opts["heartbeat_timeout"] = timedelta(minutes=2)
                zip_out = await workflow.execute_activity(
                    zip_folder,
                    args=[pdf_rows, zip_path, expected, "pdf_file", zip_pwd],
                    **zip_opts,
                )
                self._step_outputs["zip_folder"] = zip_out

        zip_file = self._step_outputs["zip_folder"]["zip_file"]
        pdf_rows = self._step_outputs["excel_to_pdf"]["rows"]
        target_dir = work_dir

        info = workflow.info()
        await workflow.execute_activity(
            send_approval_notification,
            args=[info.workflow_id, info.run_id, zip_file, ""],
            start_to_close_timeout=timedelta(minutes=1),
        )

        return {
            "at_approval": True,
            "success_result": {
                "ok": True,
                "zip_file": zip_file,
                "files_count": len(pdf_rows),
                "work_dir": target_dir,
            },
            "reject_result": {
                "ok": False,
                "rejected": True,
                "message": "User rejected the zip content",
                "zip_file": zip_file,
            },
        }

    @workflow.run
    async def run(self, input: FundPackageInput) -> Dict[str, Any]:
        start = 0
        initial_outputs = None
        if getattr(input, "start_from_step", None) is not None and input.start_from_step > 0:
            start = input.start_from_step
            initial_outputs = getattr(input, "initial_step_outputs", None) or {}
        return await self.run_with_approval_rollback(
            input, initial_start_index=start, initial_step_outputs=initial_outputs
        )
