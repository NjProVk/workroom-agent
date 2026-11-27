#!/usr/bin/env bash
# Pack Workroom Agent into dist/AgentSim-*-linux-*.tar.gz (same as build.bat on Windows).
set -euo pipefail
cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
PY=python3
[ -x .venv/bin/python ] && PY=.venv/bin/python
exec "$PY" packaging/build_release.py "$@"
