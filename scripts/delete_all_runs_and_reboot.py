#!/usr/bin/env python3
"""
Delete all workflow runs (Temporal + optional store), then print reboot instructions.
Usage:
  API_BASE=http://localhost:8000 python scripts/delete_all_runs_and_reboot.py
  API_BASE=http://localhost:8000 python scripts/delete_all_runs_and_reboot.py --clear-store
"""
import argparse
import os
import sys

API_BASE = os.environ.get("API_BASE", "http://localhost:8000").rstrip("/")


def main():
    ap = argparse.ArgumentParser(description="Delete all runs and optionally clear store; then reboot stack.")
    ap.add_argument("--clear-store", action="store_true", help="Remove store/workflow-runs, store/runs, store/workflows run data")
    ap.add_argument("--no-api", action="store_true", help="Skip API cleanup (e.g. backend not running); only clear store if --clear-store")
    args = ap.parse_args()

    if not args.no_api:
        try:
            import urllib.request
            import json
            req = urllib.request.Request(
                f"{API_BASE}/workflows/cleanup",
                data=json.dumps({"keep": 0, "delete_running": True}).encode("utf-8"),
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            print("Cleanup API response:", data)
            print("Deleted workflow runs:", data.get("deleted_count", 0))
        except Exception as e:
            print("Cleanup API failed (is backend running?):", e, file=sys.stderr)
            if not args.clear_store:
                sys.exit(1)

    if args.clear_store:
        base = os.environ.get("AUTOFABRIC_BASE") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        store = os.path.join(base, "store")
        for sub in ("workflow-runs", "runs", "workflows"):
            path = os.path.join(store, sub)
            if os.path.isdir(path):
                import shutil
                shutil.rmtree(path, ignore_errors=True)
                os.makedirs(path, exist_ok=True)
                print("Cleared", path)

    print()
    print("Next: reboot the full stack")
    print("  1) Stop backend (Ctrl+C if running in terminal)")
    print("  2) Stop worker (Ctrl+C)")
    print("  3) Stop frontend dev server if running (Ctrl+C)")
    print("  4) Start Temporal (if not running): e.g. docker run -d -p 7233:7233 temporalio/auto-setup")
    print("  5) Start backend:  cd <project> && uvicorn backend.main:app --host 0.0.0.0 --port 8000")
    print("  6) Start worker:   cd <project> && python -m autofabric.worker")
    print("  7) Start frontend: cd <project>/frontend && npm run dev")
    print()
    print("Or run backend and worker in separate terminals, then open frontend in browser.")


if __name__ == "__main__":
    main()
