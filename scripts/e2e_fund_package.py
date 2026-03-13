"""
E2E test: Fund Package workflow via backend API.

Prerequisites:
  - Backend running: cd temporal && PYTHONPATH=. uvicorn backend.main:app --host 0.0.0.0 --port 8000
  - Temporal server + worker running (worker executes activities)
  - Sample Excel files in input/Jan (run scripts/create_sample_excel.py)

Usage:
  API_BASE=http://localhost:8000/api python scripts/e2e_fund_package.py

Flow: createRun -> upload files to step "upload" -> signalUploadComplete -> poll until COMPLETED or approval -> signalReview(approve).
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from utils.workflow_status import normalize_workflow_status

try:
    import requests
except ImportError:
    print("pip install requests")
    sys.exit(1)

BASE = Path(__file__).resolve().parent.parent
API_BASE = os.environ.get("API_BASE", "http://localhost:8000/api").rstrip("/")


def request(method: str, path: str, **kwargs):
    url = f"{API_BASE}{path}"
    r = requests.request(method, url, timeout=30, **kwargs)
    if not r.ok:
        try:
            err = r.json()
            detail = err.get("detail", r.text)
        except Exception:
            detail = r.text
        raise RuntimeError(f"{r.status_code} {path}: {detail}")
    return r.json() if r.content else {}


def main() -> int:
    input_jan = BASE / "input" / "Jan"
    if not input_jan.exists():
        print("ERROR: input/Jan not found. Run: python scripts/create_sample_excel.py")
        return 1

    print("1. createRun (fund_package)...")
    try:
        body = request("POST", "/workflows/create-run", json={"workflow_type": "fund_package"})
    except requests.exceptions.ConnectionError as e:
        print(f"   ERROR: Cannot connect to {API_BASE}. Start backend and Temporal worker first.")
        print("   Example: PYTHONPATH=. uvicorn backend.main:app --port 8000")
        return 1
    workflow_id = body.get("workflow_id")
    run_id = body.get("run_id")
    if not workflow_id or not run_id:
        raise RuntimeError("create-run did not return workflow_id/run_id")
    print(f"   workflow_id={workflow_id} run_id={run_id}")

    print("2. Upload Excel files to step 'upload'...")
    step_id = "upload"
    files = [f for f in input_jan.iterdir() if f.is_file() and f.suffix.lower() in (".xlsx", ".xls", ".xlsm")]
    if not files:
        print("   ERROR: no Excel files in input/Jan")
        return 1
    for f in files[:4]:
        with open(f, "rb") as fp:
            r = requests.post(
                f"{API_BASE}/workflows/{workflow_id}/runs/{run_id}/steps/{step_id}/upload",
                files={"file": (f.name, fp, "application/octet-stream")},
                params={"subdir": "input"},
                timeout=30,
            )
        if not r.ok:
            raise RuntimeError(f"upload {f.name}: {r.status_code} {r.text}")
    print(f"   uploaded {len(files)} file(s)")

    print("3. signalUploadComplete...")
    request("POST", f"/workflows/{workflow_id}/signal/upload-complete", json={"run_id": run_id})
    print("   sent")

    print("4. Poll getWorkflow until COMPLETED or approval...")
    for _ in range(120):
        data = request("GET", f"/workflows/{workflow_id}")
        # status = (data.get("status") or "").replace("WorkflowExecutionStatus.", "")
        status = normalize_workflow_status((data.get("status") or ""))
        steps = data.get("steps") or []
        if status == "COMPLETED":
            print(f"   status={status} -> done")
            break
        if status == "FAILED":
            print(f"   status=FAILED result={data.get('result')}")
            return 1
        # Check if we're at approval (last step pending)
        if steps and (steps[-1].get("step_id") == "approval" or steps[-1].get("name") == "待用户批准"):
            print("   at approval step -> sending approve")
            request("POST", f"/workflows/{workflow_id}/signal/review", json={"approved": True, "run_id": run_id})
            time.sleep(2)
            continue
        time.sleep(2)
    else:
        print("   timeout waiting for completion")
        return 1

    data = request("GET", f"/workflows/{workflow_id}")
    # if data.get("status", "").replace("WorkflowExecutionStatus.", "") != "COMPLETED":
    if normalize_workflow_status(data.get("status", "")) != "COMPLETED":
        print("   workflow did not complete")
        return 1
    steps = data.get("steps") or []
    zip_step = next((s for s in steps if s.get("step_id") == "zip_folder" or s.get("name") == "zip_folder"), None)
    if zip_step and zip_step.get("output") and zip_step["output"].get("zip_file"):
        print(f"   zip_file={zip_step['output']['zip_file']}")
    print("\nOK: Fund Package E2E passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
