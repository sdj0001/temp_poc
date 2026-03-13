"""
Tool 注册表：id -> 元数据 + 实现函数。支持动态注册，便于扩展。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from autofabric.tools import impl

# 参数描述：name, type, required, description
ParamSpec = Dict[str, Any]


def _param(name: str, type_: str, required: bool = True, description: str = "") -> ParamSpec:
    return {"name": name, "type": type_, "required": required, "description": description}


# 内置 tools 元数据 + 实现
_BUILTIN: List[Dict[str, Any]] = [
    {
        "id": "copy_directory",
        "name": "复制目录",
        "description": "将源目录完整复制到目标路径；若目标已存在且 overwrite 为 true 则先删除。",
        "category": "文件",
        "params": [
            _param("source_dir", "string", True, "源目录绝对路径"),
            _param("target_dir", "string", True, "目标目录绝对路径"),
            _param("overwrite", "boolean", False, "目标存在时是否覆盖，默认 true"),
        ],
        "usage": "流程中常用于将用户上传目录复制到工作目录，便于后续步骤在独立副本上操作。",
        "fn": impl.tool_copy_directory,
    },
    {
        "id": "list_excel_files",
        "name": "列出 Excel 文件",
        "description": "列出指定目录下所有 Excel 文件（.xlsx / .xls / .xlsm），按文件名排序。",
        "category": "文件",
        "params": [
            _param("directory", "string", True, "要扫描的目录路径"),
        ],
        "usage": "通常接在 copy_directory 之后，对工作目录执行，得到文件列表供 read_excel_cell 等使用。",
        "fn": impl.tool_list_excel_files,
    },
    {
        "id": "read_excel_cell",
        "name": "读取 Excel 单元格",
        "description": "对上一级传入的每行（含 file 路径），打开对应 Excel，读取指定 sheet 的指定单元格，结果写入每行的 output_field（如 fund_name）。",
        "category": "Excel",
        "params": [
            _param("file_rows", "array", True, "每项含 file 路径的行数组，通常来自 list_excel_files"),
            _param("cell", "string", False, "单元格引用，如 B3，默认 B3"),
            _param("sheet_name", "string", False, "工作表名，默认 Sheet1"),
            _param("output_field", "string", False, "写入的字段名，默认 fund_name"),
        ],
        "usage": "用于从每个 Excel 中抽取同一位置的标识（如基金名称），再配合 rename_files_by_name 按该字段重命名。",
        "fn": impl.tool_read_excel_cell,
    },
    {
        "id": "rename_files_by_name",
        "name": "按字段名重命名文件",
        "description": "根据每行的 name_field（如 fund_name）将 file_field 指向的文件重命名并移动到 target_dir，保留原扩展名；重名时自动加 _1, _2...。",
        "category": "文件",
        "params": [
            _param("file_rows", "array", True, "每项含 file 与 name_field 的行数组"),
            _param("target_dir", "string", True, "目标目录"),
            _param("file_field", "string", False, "文件路径字段名，默认 file"),
            _param("name_field", "string", False, "新文件名来源字段，默认 fund_name"),
        ],
        "usage": "常接在 read_excel_cell 之后，用读出的 fund_name 将文件重命名为「基金名.xlsx」。",
        "fn": impl.tool_rename_files_by_name,
    },
    {
        "id": "excel_to_pdf",
        "name": "Excel 转 PDF",
        "description": "对每行 file_field 指向的 Excel 文件调用 LibreOffice（soffice）转为 PDF，输出到 output_dir，同主文件名.pdf；每行增加 output_field 记录 PDF 路径。",
        "category": "Excel",
        "params": [
            _param("file_rows", "array", True, "每项含 file 路径的行数组"),
            _param("output_dir", "string", True, "PDF 输出目录"),
            _param("file_field", "string", False, "Excel 路径字段名，默认 file"),
            _param("output_field", "string", False, "输出 PDF 路径写入的字段名，默认 pdf_file"),
            _param("sheet_indices", "array", False, "仅转换这些 0-based sheet 序号，如 [0,1,2,3] 表示前 4 个 sheet；不传则整本转 PDF"),
            _param("merge_sheets_into_one_pdf", "boolean", False, "当 sheet_indices 有效时：True（默认）= 多个 sheet 合并为一个 PDF；False = 每 sheet 转成 PDF 后再用 PyPDF2 合并为一个"),
            _param("soffice_path", "string", False, "LibreOffice soffice 可执行路径，不填则自动查找"),
            _param("timeout", "integer", False, "单次转换超时秒数，默认 60"),
        ],
        "usage": "在重命名 Excel 之后调用，得到同名的 PDF；可传 sheet_indices 仅转前 N 个 sheet。需安装 LibreOffice。",
        "fn": impl.tool_excel_to_pdf,
    },
    {
        "id": "zip_files",
        "name": "打包为 ZIP",
        "description": "将 file_rows 中每个文件的路径指向的文件打入一个 zip；若行数不等于 expected_count 则报错（用于“凑齐 N 个再打包”）。",
        "category": "文件",
        "params": [
            _param("file_rows", "array", True, "每项含 file 路径的行数组"),
            _param("zip_path", "string", True, "输出的 zip 文件路径"),
            _param("expected_count", "integer", True, "期望文件数，不匹配则失败"),
            _param("file_field", "string", False, "文件路径字段名，默认 file"),
            _param("password", "string", False, "可选；设置后 ZIP 使用 AES 加密，需 pyzipper"),
        ],
        "usage": "在流程中可先判断 list 结果数量等于预期后再调用。可配置 require_password，由用户输入密码后加密 ZIP。",
        "fn": impl.tool_zip_files,
    },
]

_REGISTRY: Dict[str, Dict[str, Any]] = {}
for t in _BUILTIN:
    _REGISTRY[t["id"]] = {k: v for k, v in t.items() if k != "fn"}
    _REGISTRY[t["id"]]["_fn"] = t["fn"]


def register_tool(
    id: str,
    name: str,
    description: str,
    params: List[ParamSpec],
    fn: Callable[..., Any],
    category: str = "其他",
    usage: str = "",
) -> None:
    """注册一个新 tool，便于扩展。"""
    _REGISTRY[id] = {
        "id": id,
        "name": name,
        "description": description,
        "category": category,
        "params": params,
        "usage": usage or description,
    }
    _REGISTRY[id]["_fn"] = fn


def get_all_tools() -> List[Dict[str, Any]]:
    """返回所有 tools 的元数据（不含实现函数），供 API/前端展示。"""
    return [
        {k: v for k, v in _REGISTRY[tid].items() if k != "_fn"}
        for tid in sorted(_REGISTRY.keys())
    ]


def get_tool_meta(tool_id: str) -> Optional[Dict[str, Any]]:
    """返回指定 tool 的元数据，不含 _fn。"""
    if tool_id not in _REGISTRY:
        return None
    return {k: v for k, v in _REGISTRY[tool_id].items() if k != "_fn"}


def run_tool(tool_id: str, **kwargs: Any) -> Any:
    """根据 id 查找并执行 tool，返回结果。"""
    if tool_id not in _REGISTRY:
        raise ValueError(f"Unknown tool: {tool_id}")
    fn = _REGISTRY[tool_id]["_fn"]
    return fn(**kwargs)
