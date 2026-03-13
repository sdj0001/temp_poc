#!/usr/bin/env bash
# Delete all runs (via API if backend is up), clear store, then start backend + worker.
# Frontend: run manually in another terminal: cd frontend && npm run dev
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"

API_BASE="${API_BASE:-http://localhost:8000}"
echo "=== Delete all runs (and clear store) ==="
python scripts/delete_all_runs_and_reboot.py --clear-store 2>/dev/null || true
# If backend is up, call cleanup API
curl -s -X POST "$API_BASE/workflows/cleanup" -H "Content-Type: application/json" -d '{"keep":0,"delete_running":true}' 2>/dev/null || true

echo ""
echo "=== Starting backend (port 8000) and worker in background ==="
# Start backend in background
uvicorn backend.main:app --host 0.0.0.0 --port 8000 &
BACKEND_PID=$!
sleep 2
# Start worker in background
python -m autofabric.worker &
WORKER_PID=$!
echo "Backend PID: $BACKEND_PID  Worker PID: $WORKER_PID"
echo ""
echo "To stop: kill $BACKEND_PID $WORKER_PID"
echo "Frontend: in another terminal run:  cd $PROJECT_DIR/frontend && npm run dev"
echo ""
