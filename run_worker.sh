#!/usr/bin/env bash
# Run Temporal worker. From temporal/ directory: ./run_worker.sh
cd "$(dirname "$0")"
export PYTHONPATH="${PYTHONPATH:+$PYTHONPATH:}$(pwd)"
.venv/bin/python -m autofabric.worker
