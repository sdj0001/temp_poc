#!/usr/bin/env bash
# Run FastAPI backend. From temporal/ directory: ./run_backend.sh
cd "$(dirname "$0")"
export PYTHONPATH="${PYTHONPATH:+$PYTHONPATH:}$(pwd)"
.venv/bin/uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
