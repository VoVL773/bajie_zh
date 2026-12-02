#!/usr/bin/env bash
set -euo pipefail
ulimit -c 0
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ ! -x "$project_root/.isaac-venv/bin/python" ]]; then
  printf 'Isaac Sim environment is missing. See README.md.\n' >&2
  exit 1
fi
# Isolate Isaac dependencies from host ROS and Python packages.
unset PYTHONPATH AMENT_PREFIX_PATH COLCON_PREFIX_PATH ROS_DISTRO ROS_VERSION
unset ROS_PYTHON_VERSION ROS_LOCALHOST_ONLY CMAKE_PREFIX_PATH
unset LD_LIBRARY_PATH
runtime_root="$(cd -- "$project_root/.isaac-venv" && pwd -P)"
exec "$runtime_root/bin/python" "$project_root/scripts/run_isaac.py" "$@"
