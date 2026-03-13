"""
Temporal WorkflowExecutionStatus 枚举值映射（后端可能返回数字 0-7）
@see https://docs.temporal.io/workflows#workflow-execution-status
"""
STATUS_MAP = {
    0: "UNSPECIFIED",
    1: "RUNNING",
    2: "COMPLETED",
    3: "FAILED",
    4: "CANCELED",
    5: "TERMINATED",
    6: "CONTINUED_AS_NEW",
    7: "TIMED_OUT",
}


def normalize_workflow_status(status) -> str:
    """将后端返回的 status 规范化为字符串（如 RUNNING, COMPLETED）。

    支持：数字 0-7、带前缀的字符串 "WorkflowExecutionStatus.RUNNING"、纯字符串 "RUNNING"。

    Args:
        status: 后端返回的 status（str | int | None）

    Returns:
        规范化后的状态字符串
    """
    if status is None:
        return "UNKNOWN"
    s = str(status).strip()
    if not s:
        return "UNKNOWN"
    # 数字形式（0-7）
    try:
        num = int(float(s))
        if 0 <= num <= 7:
            return STATUS_MAP.get(num, "UNKNOWN")
    except (ValueError, TypeError):
        pass
    # 带前缀：WorkflowExecutionStatus.RUNNING -> RUNNING
    prefix = "WorkflowExecutionStatus."
    if s.startswith(prefix):
        result = s[len(prefix) :]
        return result if result else "UNKNOWN"
    return s
