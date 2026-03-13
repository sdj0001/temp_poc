"""
Built-in tools: file_upload, zip_extract, approval.

These tools are registered by the tools package so workflows can reference them by name.
"""
from __future__ import annotations

import io
import zipfile
from typing import Any, Dict, List, Optional

from .base_tool import BaseTool
from .interaction_schema import ToolInteractionSchema
from .tool_context import ToolExecutionContext
from .tool_result import ToolResult, STATUS_FAILED, STATUS_SUCCESS, STATUS_WAITING_INTERACTION


class FileUploadTool(BaseTool):
    """
    Allow the user to upload multiple files; they are written to the step input
    directory and available to downstream steps.
    """

    name = "file_upload"
    description = "Request the user to upload one or more files; files are stored as step input for later steps."
    category = "文件"

    def config_schema(self) -> Dict[str, Any]:
        return {
            "title": {"type": "string", "description": "Title for the upload UI"},
            "description": {"type": "string", "description": "Description shown to the user"},
            "multiple": {"type": "boolean", "description": "Allow multiple files", "default": True},
        }

    def input_schema(self) -> Dict[str, Any]:
        return {}

    def execute(self, context: ToolExecutionContext) -> ToolResult:
        return ToolResult(
            status=STATUS_WAITING_INTERACTION,
            interaction_schema=ToolInteractionSchema.file_upload(
                title=context.config.get("title") or "Upload Files",
                description=context.config.get("description") or "Upload required files before continuing.",
                multiple=context.config.get("multiple", True),
            ),
        )

    def resume(self, context: ToolExecutionContext, interaction_input: Dict[str, Any]) -> ToolResult:
        uploaded = interaction_input.get("files") or interaction_input.get("file_paths") or []
        if isinstance(uploaded, str):
            uploaded = [uploaded]
        for item in uploaded:
            if isinstance(item, dict):
                # e.g. {"name": "a.zip", "path": "/tmp/..."} or {"name": "a.zip", "content": base64}
                name = item.get("name") or item.get("filename") or "upload"
                path = item.get("path")
                content = item.get("content")
                if path:
                    try:
                        with open(path, "rb") as f:
                            context.store.write_step_input_file(name, f.read())
                    except OSError as e:
                        context.logger.warning("Could not read uploaded file %s: %s", path, e)
                elif content is not None:
                    if isinstance(content, str):
                        context.store.write_step_input_file(name, content.encode("utf-8"))
                    else:
                        context.store.write_step_input_file(name, content)
            elif isinstance(item, str):
                # path string
                try:
                    name = item.split("/")[-1].split("\\")[-1] or "upload"
                    with open(item, "rb") as f:
                        context.store.write_step_input_file(name, f.read())
                except OSError as e:
                    context.logger.warning("Could not read uploaded file %s: %s", item, e)
        return ToolResult(status=STATUS_SUCCESS, output={"uploaded_count": len(uploaded)})


class ZipExtractTool(BaseTool):
    """
    Extract zip files from step input. If config require_password is true,
    requests password via human-in-the-loop and resumes with the password.
    """

    name = "zip_extract"
    description = "Extract zip files with optional password. Supports human-in-the-loop for password entry."
    category = "文件"

    def config_schema(self) -> Dict[str, Any]:
        return {
            "require_password": {"type": "boolean", "description": "If true, prompt for ZIP password", "default": False},
        }

    def input_schema(self) -> Dict[str, Any]:
        return {
            "zip_files": {"type": "array", "items": {"type": "string"}, "description": "Filenames of zip files in step input"},
        }

    def execute(self, context: ToolExecutionContext) -> ToolResult:
        if context.config.get("require_password"):
            return ToolResult(
                status=STATUS_WAITING_INTERACTION,
                interaction_schema=ToolInteractionSchema.form(
                    fields=[ToolInteractionSchema.password_field(name="password", label="Enter ZIP password")],
                    title="ZIP password",
                ),
            )
        return self._extract(context, None)

    def resume(self, context: ToolExecutionContext, interaction_input: Dict[str, Any]) -> ToolResult:
        password = (interaction_input.get("password") or "").encode("utf-8") or None
        return self._extract(context, password)

    def _extract(
        self,
        context: ToolExecutionContext,
        password: Optional[bytes],
    ) -> ToolResult:
        files_list = context.store.list_step_artifact_files()
        input_names = [f["name"] for f in files_list.get("input", [])]
        zip_names = [n for n in input_names if n.lower().endswith(".zip")]
        if not zip_names:
            return ToolResult(
                status=STATUS_FAILED,
                message="No zip files found in step input.",
            )
        extracted: List[str] = []
        for zname in zip_names:
            data = context.store.read_step_input_file(zname)
            if not data:
                context.logger.warning("Zip file not found in input: %s", zname)
                continue
            try:
                with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
                    if password:
                        zf.setpassword(password)
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        rel_path = info.filename
                        content = zf.read(info)
                        context.store.write_step_output_file(rel_path, content)
                        extracted.append(rel_path)
            except zipfile.BadZipFile as e:
                return ToolResult(status=STATUS_FAILED, message=f"Invalid zip file {zname}: {e}")
            except RuntimeError as e:
                if "password" in str(e).lower() or "bad password" in str(e).lower():
                    return ToolResult(status=STATUS_FAILED, message=f"Wrong password for {zname}")
                raise
        return ToolResult(
            status=STATUS_SUCCESS,
            output_files=extracted,
            output={"extracted": extracted, "count": len(extracted)},
        )


class ApprovalTool(BaseTool):
    """
    Human-in-the-loop approval: show a message and let the user approve or reject.
    Resume returns success if approved, failed if rejected.
    """

    name = "approval"
    description = "Pause for user approval; continue on approve, fail on reject."
    category = "审批"

    def config_schema(self) -> Dict[str, Any]:
        return {
            "title": {"type": "string", "description": "Title for the approval UI", "default": "Approve Step"},
            "message": {"type": "string", "description": "Message to show", "default": "Review outputs and approve to continue."},
        }

    def input_schema(self) -> Dict[str, Any]:
        return {}

    def execute(self, context: ToolExecutionContext) -> ToolResult:
        return ToolResult(
            status=STATUS_WAITING_INTERACTION,
            interaction_schema=ToolInteractionSchema.approval(
                title=context.config.get("title") or "Approve Step",
                message=context.config.get("message") or "Review outputs and approve to continue.",
            ),
        )

    def resume(self, context: ToolExecutionContext, interaction_input: Dict[str, Any]) -> ToolResult:
        approved = interaction_input.get("approved", False)
        if approved:
            return ToolResult(status=STATUS_SUCCESS)
        return ToolResult(status=STATUS_FAILED, message="User rejected step")
