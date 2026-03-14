"""
Record activity input/output to the backend so the detail page can show them.
Called by each activity after it runs (worker sends to backend).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict


def _serialize(obj: Any) -> Any:
    """Make values JSON-serializable."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, (list, tuple)):
        return [_serialize(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): _serialize(v) for k, v in obj.items()}
    return str(obj)


def record_step_io(workflow_id: str, activity_id: str, input_val: Any, output_val: Any) -> None:
    """POST activity input/output to backend. No-op if BACKEND_URL not set or request fails."""
    base = os.environ.get("BACKEND_URL", "http://localhost:8000").rstrip("/")
    url = f"{base}/workflows/{workflow_id}/steps/io"
    try:
        body = json.dumps({
            "activity_id": activity_id,
            "input": _serialize(input_val),
            "output": _serialize(output_val),
        }, default=str).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        urllib.request.urlopen(req, timeout=5)
    except (urllib.error.URLError, urllib.error.HTTPError, OSError):
        pass  # Don't fail the activity if recording fails
