"""
Tool 实现：纯函数，无 Temporal 依赖，可被 activities 或其它调用方复用。
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from openpyxl import load_workbook, Workbook

INVALID_FILENAME_PATTERN = re.compile(r'[\\/:*?"<>|]+')


def _sanitize_filename(value: str) -> str:
    if value is None:
        return ""
    s = str(value).strip()
    s = INVALID_FILENAME_PATTERN.sub("_", s)
    return s.strip(".") or "unnamed"


def tool_copy_directory(source_dir: str, target_dir: str, overwrite: bool = True) -> Dict[str, Any]:
    """复制目录到目标路径。"""
    src = Path(source_dir)
    tgt = Path(target_dir)
    if not src.exists():
        raise FileNotFoundError(f"Source directory not found: {src}")
    if tgt.exists():
        if overwrite:
            shutil.rmtree(tgt)
        else:
            raise FileExistsError(f"Target already exists: {tgt}")
    tgt.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, tgt)
    return {"target_dir": str(tgt), "ok": True}


def tool_list_excel_files(directory: str) -> Dict[str, Any]:
    """列出目录下 Excel 文件（.xlsx/.xls/.xlsm）。"""
    dir_path = Path(directory)
    if not dir_path.exists():
        raise FileNotFoundError(f"Directory not found: {directory}")
    exts = {".xlsx", ".xls", ".xlsm"}
    files = [p for p in dir_path.iterdir() if p.is_file() and p.suffix.lower() in exts]
    files.sort(key=lambda p: p.name.lower())
    rows = [
        {"file": str(p), "name": p.name, "stem": p.stem, "suffix": p.suffix}
        for p in files
    ]
    return {"rows": rows, "count": len(rows)}


def tool_read_excel_cell(
    file_rows: List[Dict[str, Any]],
    cell: str = "B3",
    sheet_name: str = "Sheet1",
    output_field: str = "fund_name",
) -> Dict[str, Any]:
    """从每个 Excel 文件中读取指定单元格，写入每行的 output_field。"""
    updated = []
    for row in file_rows:
        path = Path(row["file"])
        wb = load_workbook(path, data_only=True)
        sheet = wb[sheet_name] if sheet_name in wb.sheetnames else wb.active
        value = sheet[cell].value
        fund_name = _sanitize_filename(value) if value is not None else ""
        new_row = dict(row)
        new_row[output_field] = fund_name
        updated.append(new_row)
    return {"rows": updated}


def tool_rename_files_by_name(
    file_rows: List[Dict[str, Any]],
    target_dir: str,
    file_field: str = "file",
    name_field: str = "fund_name",
) -> Dict[str, Any]:
    """按每行的 name_field 重命名文件到 target_dir，保留扩展名。"""
    tgt = Path(target_dir)
    used: set[Path] = set()
    result_rows = []
    for row in file_rows:
        src = Path(row[file_field])
        name = row.get(name_field) or "unnamed"
        name = _sanitize_filename(name)
        ext = src.suffix
        dest = tgt / f"{name}{ext}"
        counter = 1
        while dest in used or dest.exists():
            dest = tgt / f"{name}_{counter}{ext}"
            counter += 1
        shutil.move(str(src), str(dest))
        used.add(dest)
        result_rows.append({**row, "file": str(dest), "name": dest.name})
    return {"rows": result_rows, "count": len(result_rows)}


def _resolve_soffice_path(soffice_path: Optional[str] = None) -> Path:
    if soffice_path:
        return Path(soffice_path)
    for candidate in ("soffice", "libreoffice"):
        resolved = shutil.which(candidate)
        if resolved:
            return Path(resolved)
    raise RuntimeError("Excel 转 PDF 需要安装 LibreOffice（soffice 命令）。")

def tool_excel_to_pdf(
    file_rows: List[Dict[str, Any]],
    output_dir: str,
    file_field: str = "file",
    output_field: str = "pdf_file",
    sheet_indices: Optional[List[int]] = None,
    merge_sheets_into_one_pdf: bool = True,
    soffice_path: Optional[str] = None,
    timeout: Optional[int] = 60,
) -> Dict[str, Any]:
    """将每行 file_field 指向的 Excel 转为 PDF，输出到 output_dir，路径写入每行的 output_field。

    sheet_indices: 若提供（如 [0,1,2,3]），仅转换这些 0-based 序号的 sheet。
    merge_sheets_into_one_pdf: 当 sheet_indices 有效时，True（默认）= 将选中的 sheet 转成「一个 PDF 一个文件」（多页）；
        False = 每个 sheet 单独转成一个 PDF，该行 output_field 为 PDF 路径列表（下游需能处理多文件）。
    """
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    soffice = _resolve_soffice_path(soffice_path)
    updated = []
    for row in file_rows:
        src = Path(row[file_field])
        xlsx_to_convert = src
        temp_xlsx = None
        if sheet_indices is not None and len(sheet_indices) > 0:
            wb = load_workbook(src)
            names = wb.sheetnames
            to_remove = [names[i] for i in range(len(names)) if i not in sheet_indices]
            for name in reversed(to_remove):
                del wb[name]
            if merge_sheets_into_one_pdf:
                # One temp workbook with selected sheets → soffice → one PDF per file
                fd, temp_xlsx = tempfile.mkstemp(suffix=".xlsx")
                try:
                    os.close(fd)
                    wb.save(temp_xlsx)
                    xlsx_to_convert = Path(temp_xlsx)
                except Exception:
                    Path(temp_xlsx).unlink(missing_ok=True)
                    raise
            else:
                # One PDF per sheet: convert each sheet to temp workbook, then merge PDFs with PyPDF2
                xlsx_to_convert = src
                pdf_paths_per_sheet: List[Path] = []
                for idx in sheet_indices:
                    if idx >= len(wb.sheetnames):
                        continue
                    wb_single = Workbook()
                    src_ws = wb[wb.sheetnames[idx]]
                    tgt_ws = wb_single.active
                    tgt_ws.title = src_ws.title
                    for r in src_ws.iter_rows():
                        for c in r:
                            tgt_ws[c.coordinate] = c.value
                    fd, temp_one = tempfile.mkstemp(suffix=".xlsx")
                    os.close(fd)
                    try:
                        wb_single.save(temp_one)
                        subprocess.run(
                            [str(soffice), "--headless", "--convert-to", "pdf", "--outdir", str(out), temp_one],
                            check=True, timeout=timeout,
                        )
                        stem = Path(temp_one).stem
                        pdf_paths_per_sheet.append(out / f"{stem}.pdf")
                    finally:
                        Path(temp_one).unlink(missing_ok=True)
                if not pdf_paths_per_sheet:
                    raise FileNotFoundError(f"No sheets converted for {src}")
                if len(pdf_paths_per_sheet) == 1:
                    pdf_path = pdf_paths_per_sheet[0]
                else:
                    try:
                        from PyPDF2 import PdfMerger
                    except ImportError:
                        raise RuntimeError("merge_sheets_into_one_pdf=False 需要 PyPDF2: pip install PyPDF2")
                    merger = PdfMerger()
                    for p in pdf_paths_per_sheet:
                        merger.append(str(p))
                    final_pdf = out / f"{src.stem}.pdf"
                    merger.write(str(final_pdf))
                    merger.close()
                    for p in pdf_paths_per_sheet:
                        p.unlink(missing_ok=True)
                    pdf_path = final_pdf
                new_row = dict(row)
                new_row[output_field] = str(pdf_path)
                updated.append(new_row)
                continue
        try:
            cmd = [
                str(soffice),
                "--headless",
                "--convert-to", "pdf",
                "--outdir", str(out),
                str(xlsx_to_convert),
            ]
            subprocess.run(cmd, check=True, timeout=timeout)
            pdf_name = xlsx_to_convert.stem + ".pdf"
            pdf_path = out / pdf_name
            if temp_xlsx:
                final_pdf = out / f"{src.stem}.pdf"
                if pdf_path != final_pdf and pdf_path.exists():
                    shutil.move(str(pdf_path), str(final_pdf))
                    pdf_path = final_pdf
            if not pdf_path.exists():
                raise FileNotFoundError(f"Expected PDF not found: {pdf_path}")
            new_row = dict(row)
            new_row[output_field] = str(pdf_path)
            updated.append(new_row)
        finally:
            if temp_xlsx and Path(temp_xlsx).exists():
                Path(temp_xlsx).unlink(missing_ok=True)
    return {"rows": updated}


def tool_zip_files(
    file_rows: List[Dict[str, Any]],
    zip_path: str,
    expected_count: int,
    file_field: str = "file",
    password: Optional[str] = None,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> Dict[str, Any]:
    """将 file_rows 中的文件打成 zip；若数量不等于 expected_count 则报错。password 非空时使用加密 zip（需 pyzipper）。
    progress_callback(current_index, total) 每添加一个文件后调用，供 activity 发心跳避免超时。"""
    if len(file_rows) != expected_count:
        raise ValueError(
            f"Expected {expected_count} files to zip, got {len(file_rows)}. "
            "Ensure all files are present before zipping."
        )
    zip_file = Path(zip_path)
    zip_file.parent.mkdir(parents=True, exist_ok=True)
    total = len(file_rows)
    if password:
        try:
            import pyzipper
        except ImportError:
            raise ValueError("加密 ZIP 需要安装 pyzipper: pip install pyzipper")
        pwd = password.encode("utf-8")
        # WZ_AES + nbits=256 for AES-256 (pyzipper has WZ_AES; 256-bit via encryption_kwargs)
        with pyzipper.AESZipFile(
            zip_file, "w", pyzipper.ZIP_DEFLATED,
            encryption=pyzipper.WZ_AES,
            encryption_kwargs=dict(nbits=256),
        ) as zf:
            zf.setpassword(pwd)
            for i, row in enumerate(file_rows):
                path = Path(row[file_field])
                zf.write(path, path.name)
                if progress_callback:
                    progress_callback(i + 1, total)
    else:
        with zipfile.ZipFile(zip_file, "w", zipfile.ZIP_DEFLATED) as zf:
            for i, row in enumerate(file_rows):
                path = Path(row[file_field])
                zf.write(path, path.name)
                if progress_callback:
                    progress_callback(i + 1, total)
    return {"zip_file": str(zip_file), "files": len(file_rows)}
