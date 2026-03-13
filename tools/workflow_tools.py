"""
Workflow tools for fund-package and similar workflows: copy_directory, list_excel_files,
read_excel_cell, rename_files_by_name, excel_to_pdf, zip_files.

These tools use context.get_step_input() for parameters (directory, file_rows, target_dir, etc.)
and return ToolResult with structured output for downstream steps. File paths in step_input
are typically absolute (from workflow/previous step); when directory is omitted,
list_excel_files uses the step's input artifact dir.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from .base_tool import BaseTool
from .tool_context import ToolExecutionContext
from .tool_result import ToolResult, STATUS_FAILED, STATUS_SUCCESS

try:
    from openpyxl import load_workbook
except ImportError:
    load_workbook = None

INVALID_FILENAME_PATTERN = re.compile(r'[\\/:*?"<>|]+')


def _sanitize_filename(value: Any) -> str:
    if value is None:
        return ""
    s = str(value).strip()
    s = INVALID_FILENAME_PATTERN.sub("_", s)
    return s.strip(".") or "unnamed"


# --- CopyDirectoryTool ---


class CopyDirectoryTool(BaseTool):
    """Copy a source directory to a target path; overwrite optional."""

    name = "copy_directory"
    description = "将源目录完整复制到目标路径；若目标已存在且 overwrite 为 true 则先删除。"
    category = "文件"

    def config_schema(self) -> Dict[str, Any]:
        return {}

    def input_schema(self) -> Dict[str, Any]:
        return {
            "source_dir": {"type": "string", "description": "源目录绝对路径"},
            "target_dir": {"type": "string", "description": "目标目录绝对路径"},
            "overwrite": {"type": "boolean", "description": "目标存在时是否覆盖", "default": True},
        }

    def execute(self, context: ToolExecutionContext) -> ToolResult:
        inp = context.get_step_input() or {}
        if isinstance(inp, dict):
            source_dir = inp.get("source_dir") or ""
            target_dir = inp.get("target_dir") or ""
            overwrite = inp.get("overwrite", True)
        else:
            return ToolResult(status=STATUS_FAILED, message="Step input must be a dict with source_dir, target_dir.")
        if not source_dir or not target_dir:
            return ToolResult(status=STATUS_FAILED, message="source_dir and target_dir are required.")
        src = Path(source_dir)
        tgt = Path(target_dir)
        try:
            if not src.exists():
                return ToolResult(status=STATUS_FAILED, message=f"Source directory not found: {src}")
            if tgt.exists():
                if overwrite:
                    shutil.rmtree(tgt)
                else:
                    return ToolResult(status=STATUS_FAILED, message=f"Target already exists: {tgt}")
            tgt.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, tgt)
            context.logger.info("Copied %s -> %s", source_dir, target_dir)
            return ToolResult(status=STATUS_SUCCESS, output={"target_dir": str(tgt), "ok": True})
        except Exception as e:
            context.logger.error("copy_directory failed: %s", e)
            return ToolResult(status=STATUS_FAILED, message=str(e))


# --- ListExcelFilesTool ---


class ListExcelFilesTool(BaseTool):
    """List Excel files (.xlsx/.xls/.xlsm) in a directory. If directory not in step_input, uses step input artifact dir."""

    name = "list_excel_files"
    description = "列出指定目录下所有 Excel 文件（.xlsx / .xls / .xlsm），按文件名排序。"
    category = "文件"

    def config_schema(self) -> Dict[str, Any]:
        return {}

    def input_schema(self) -> Dict[str, Any]:
        return {
            "directory": {"type": "string", "description": "要扫描的目录路径；不填则使用本步骤的 input 目录"},
        }

    def execute(self, context: ToolExecutionContext) -> ToolResult:
        inp = context.get_step_input()
        if isinstance(inp, dict) and inp.get("directory"):
            directory = inp["directory"]
        else:
            directory = context.store.get_step_artifact_dir("input")
            if not directory:
                return ToolResult(status=STATUS_FAILED, message="No directory in step input and no step input dir.")
        dir_path = Path(directory)
        if not dir_path.exists():
            return ToolResult(status=STATUS_FAILED, message=f"Directory not found: {directory}")
        exts = {".xlsx", ".xls", ".xlsm"}
        files = [p for p in dir_path.iterdir() if p.is_file() and p.suffix.lower() in exts]
        files.sort(key=lambda p: p.name.lower())
        rows = [
            {"file": str(p), "name": p.name, "stem": p.stem, "suffix": p.suffix}
            for p in files
        ]
        context.logger.info("Found %d Excel file(s) in %s", len(rows), directory)
        return ToolResult(status=STATUS_SUCCESS, output={"rows": rows, "count": len(rows)})


# --- ReadExcelCellTool ---


class ReadExcelCellTool(BaseTool):
    """Read a cell from each Excel file in file_rows; write value into output_field (e.g. fund_name)."""

    name = "read_excel_cell"
    description = "对每行 file 路径的 Excel 读取指定 sheet 的指定单元格，结果写入每行的 output_field（如 fund_name）。"
    category = "Excel"

    def config_schema(self) -> Dict[str, Any]:
        return {}

    def input_schema(self) -> Dict[str, Any]:
        return {
            "file_rows": {"type": "array", "description": "每项含 file 路径的行数组"},
            "cell": {"type": "string", "description": "单元格引用，如 B3", "default": "B3"},
            "sheet_name": {"type": "string", "description": "工作表名", "default": "Sheet1"},
            "output_field": {"type": "string", "description": "写入的字段名", "default": "fund_name"},
        }

    def execute(self, context: ToolExecutionContext) -> ToolResult:
        if load_workbook is None:
            return ToolResult(status=STATUS_FAILED, message="openpyxl is required: pip install openpyxl")
        inp = context.get_step_input() or {}
        if not isinstance(inp, dict):
            return ToolResult(status=STATUS_FAILED, message="Step input must be a dict.")
        file_rows = inp.get("file_rows") or []
        cell = inp.get("cell") or "B3"
        sheet_name = inp.get("sheet_name") or "Sheet1"
        output_field = inp.get("output_field") or "fund_name"
        if not file_rows:
            return ToolResult(status=STATUS_FAILED, message="file_rows is required.")
        updated = []
        try:
            for row in file_rows:
                path = Path(row.get("file") or "")
                if not path.exists():
                    context.logger.warning("File not found: %s", path)
                    continue
                wb = load_workbook(path, data_only=True)
                sheet = wb[sheet_name] if sheet_name in wb.sheetnames else wb.active
                value = sheet[cell].value
                fund_name = _sanitize_filename(value) if value is not None else ""
                new_row = dict(row)
                new_row[output_field] = fund_name
                updated.append(new_row)
            context.logger.info("Read cell %s from %d file(s)", cell, len(updated))
            return ToolResult(status=STATUS_SUCCESS, output={"rows": updated})
        except Exception as e:
            context.logger.error("read_excel_cell failed: %s", e)
            return ToolResult(status=STATUS_FAILED, message=str(e))


# --- RenameFilesByNameTool ---


class RenameFilesByNameTool(BaseTool):
    """Rename/move files to target_dir using name_field (e.g. fund_name), keeping extension."""

    name = "rename_files_by_name"
    description = "根据每行的 name_field（如 fund_name）将 file_field 指向的文件重命名并移动到 target_dir，保留原扩展名。"
    category = "文件"

    def config_schema(self) -> Dict[str, Any]:
        return {}

    def input_schema(self) -> Dict[str, Any]:
        return {
            "file_rows": {"type": "array", "description": "每项含 file 与 name_field 的行数组"},
            "target_dir": {"type": "string", "description": "目标目录"},
            "file_field": {"type": "string", "default": "file"},
            "name_field": {"type": "string", "default": "fund_name"},
        }

    def execute(self, context: ToolExecutionContext) -> ToolResult:
        inp = context.get_step_input() or {}
        if not isinstance(inp, dict):
            return ToolResult(status=STATUS_FAILED, message="Step input must be a dict.")
        file_rows = inp.get("file_rows") or []
        target_dir = inp.get("target_dir") or ""
        file_field = inp.get("file_field") or "file"
        name_field = inp.get("name_field") or "fund_name"
        if not file_rows or not target_dir:
            return ToolResult(status=STATUS_FAILED, message="file_rows and target_dir are required.")
        tgt = Path(target_dir)
        tgt.mkdir(parents=True, exist_ok=True)
        used: Set[Path] = set()
        result_rows = []
        try:
            for row in file_rows:
                src = Path(row.get(file_field) or "")
                name = _sanitize_filename(row.get(name_field) or "unnamed")
                ext = src.suffix
                dest = tgt / f"{name}{ext}"
                counter = 1
                while dest in used or dest.exists():
                    dest = tgt / f"{name}_{counter}{ext}"
                    counter += 1
                shutil.move(str(src), str(dest))
                used.add(dest)
                result_rows.append({**row, "file": str(dest), "name": dest.name})
            context.logger.info("Renamed %d file(s) to %s", len(result_rows), target_dir)
            return ToolResult(status=STATUS_SUCCESS, output={"rows": result_rows, "count": len(result_rows)})
        except Exception as e:
            context.logger.error("rename_files_by_name failed: %s", e)
            return ToolResult(status=STATUS_FAILED, message=str(e))


# --- ExcelToPdfTool ---


def _resolve_soffice_path(soffice_path: Optional[str] = None) -> Path:
    if soffice_path:
        return Path(soffice_path)
    for candidate in ("soffice", "libreoffice"):
        resolved = shutil.which(candidate)
        if resolved:
            return Path(resolved)
    raise RuntimeError("Excel 转 PDF 需要安装 LibreOffice（soffice 命令）。")


class ExcelToPdfTool(BaseTool):
    """Convert each Excel file in file_rows to PDF in output_dir using LibreOffice headless."""

    name = "excel_to_pdf"
    description = "对每行 file_field 指向的 Excel 调用 LibreOffice（soffice）转为 PDF，输出到 output_dir。"
    category = "Excel"

    def config_schema(self) -> Dict[str, Any]:
        return {
            "soffice_path": {"type": "string", "description": "soffice 可执行路径"},
            "timeout": {"type": "integer", "description": "单次转换超时秒数", "default": 60},
        }

    def input_schema(self) -> Dict[str, Any]:
        return {
            "file_rows": {"type": "array", "description": "每项含 file 路径的行数组"},
            "output_dir": {"type": "string", "description": "PDF 输出目录"},
            "file_field": {"type": "string", "default": "file"},
            "output_field": {"type": "string", "default": "pdf_file"},
        }

    def execute(self, context: ToolExecutionContext) -> ToolResult:
        inp = context.get_step_input() or {}
        if not isinstance(inp, dict):
            return ToolResult(status=STATUS_FAILED, message="Step input must be a dict.")
        file_rows = inp.get("file_rows") or []
        output_dir = inp.get("output_dir") or ""
        file_field = inp.get("file_field") or "file"
        output_field = inp.get("output_field") or "pdf_file"
        soffice_path = context.config.get("soffice_path") or inp.get("soffice_path")
        timeout = context.config.get("timeout") or inp.get("timeout") or 60
        if not file_rows or not output_dir:
            return ToolResult(status=STATUS_FAILED, message="file_rows and output_dir are required.")
        try:
            out = Path(output_dir)
            out.mkdir(parents=True, exist_ok=True)
            soffice = _resolve_soffice_path(soffice_path)
        except Exception as e:
            return ToolResult(status=STATUS_FAILED, message=str(e))
        updated = []
        try:
            for row in file_rows:
                src = Path(row.get(file_field) or "")
                cmd = [
                    str(soffice),
                    "--headless",
                    "--convert-to", "pdf",
                    "--outdir", str(out),
                    str(src),
                ]
                subprocess.run(cmd, check=True, timeout=timeout)
                pdf_path = out / f"{src.stem}.pdf"
                if not pdf_path.exists():
                    return ToolResult(status=STATUS_FAILED, message=f"Expected PDF not found: {pdf_path}")
                new_row = dict(row)
                new_row[output_field] = str(pdf_path)
                updated.append(new_row)
            context.logger.info("Converted %d Excel to PDF in %s", len(updated), output_dir)
            return ToolResult(status=STATUS_SUCCESS, output={"rows": updated})
        except subprocess.TimeoutExpired as e:
            return ToolResult(status=STATUS_FAILED, message=f"Conversion timeout: {e}")
        except Exception as e:
            context.logger.error("excel_to_pdf failed: %s", e)
            return ToolResult(status=STATUS_FAILED, message=str(e))


# --- ZipFilesTool ---


class ZipFilesTool(BaseTool):
    """Zip files from file_rows into one zip; optional password (requires pyzipper)."""

    name = "zip_files"
    description = "将 file_rows 中每个文件的路径指向的文件打入一个 zip；可配置密码加密（需 pyzipper）。"
    category = "文件"

    def config_schema(self) -> Dict[str, Any]:
        return {}

    def input_schema(self) -> Dict[str, Any]:
        return {
            "file_rows": {"type": "array", "description": "每项含 file 路径的行数组"},
            "zip_path": {"type": "string", "description": "输出的 zip 文件路径"},
            "expected_count": {"type": "integer", "description": "期望文件数，不匹配则失败"},
            "file_field": {"type": "string", "default": "file"},
            "password": {"type": "string", "description": "可选；设置后 ZIP 使用 AES 加密"},
        }

    def execute(self, context: ToolExecutionContext) -> ToolResult:
        inp = context.get_step_input() or {}
        if not isinstance(inp, dict):
            return ToolResult(status=STATUS_FAILED, message="Step input must be a dict.")
        file_rows = inp.get("file_rows") or []
        zip_path = inp.get("zip_path") or ""
        expected_count = inp.get("expected_count")
        file_field = inp.get("file_field") or "file"
        password = inp.get("password")
        if expected_count is None:
            expected_count = len(file_rows)
        if not zip_path:
            return ToolResult(status=STATUS_FAILED, message="zip_path is required.")
        if len(file_rows) != expected_count:
            return ToolResult(
                status=STATUS_FAILED,
                message=f"Expected {expected_count} files to zip, got {len(file_rows)}.",
            )
        zip_file = Path(zip_path)
        zip_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            if password:
                try:
                    import pyzipper
                except ImportError:
                    return ToolResult(status=STATUS_FAILED, message="加密 ZIP 需要安装 pyzipper: pip install pyzipper")
                pwd = password.encode("utf-8")
                with pyzipper.AESZipFile(zip_file, "w", pyzipper.ZIP_DEFLATED, encryption=pyzipper.WZ_AES_256) as zf:
                    zf.setpassword(pwd)
                    for row in file_rows:
                        path = Path(row.get(file_field) or "")
                        zf.write(path, path.name)
            else:
                with zipfile.ZipFile(zip_file, "w", zipfile.ZIP_DEFLATED) as zf:
                    for row in file_rows:
                        path = Path(row.get(file_field) or "")
                        zf.write(path, path.name)
            context.logger.info("Created zip %s with %d file(s)", zip_path, len(file_rows))
            return ToolResult(status=STATUS_SUCCESS, output={"zip_file": str(zip_file), "files": len(file_rows)})
        except Exception as e:
            context.logger.error("zip_files failed: %s", e)
            return ToolResult(status=STATUS_FAILED, message=str(e))
