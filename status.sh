#!/usr/bin/env bash
set -eu

# Isolate this project from external Python environments
unset PYTHONPATH
unset PYTHONHOME
export PYTHONNOUSERSITE=1

cd -- "$(dirname -- "$0")"
exec python3 edge_control.py status "$@"
