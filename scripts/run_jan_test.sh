#!/usr/bin/env bash
# Run the Fund Package workflow with input/Jan sample files.
# Requires: Temporal server, Worker, and Backend (port 8000) running.
set -e
BASE="$(cd "$(dirname "$0")/.." && pwd)"
INPUT_DIR="$BASE/input/Jan"
WORK_DIR="$BASE/work/jan_test_$(date +%s)"
echo "Starting workflow: input_dir=$INPUT_DIR work_dir=$WORK_DIR"
curl -s -X POST http://localhost:8000/workflows/start \
  -H "Content-Type: application/json" \
  -d "{\"input_dir\":\"$INPUT_DIR\",\"work_dir\":\"$WORK_DIR\",\"expected_file_count\":4}" \
  | tee /tmp/autofabric_start.json
echo ""
if grep -q workflow_id /tmp/autofabric_start.json 2>/dev/null; then
  ID=$(sed -n 's/.*"workflow_id":"\([^"]*\)".*/\1/p' /tmp/autofabric_start.json)
  echo "Workflow started. View in UI: http://localhost:5173/ then open workflow $ID"
  echo "Or: curl -s http://localhost:8000/workflows/$ID | jq ."
else
  echo "Start failed. Is Temporal + Worker + Backend running?"
  exit 1
fi
