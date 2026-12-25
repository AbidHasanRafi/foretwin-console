#!/usr/bin/env bash
# Install (first run only) and start the ForeTwin web console.
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/foretwin-console ]; then
  echo "Installing, first run only ..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --disable-pip-version-check -e .
fi
exec .venv/bin/foretwin-console web "$@"
