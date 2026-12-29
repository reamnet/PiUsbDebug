#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
modules=()
for file in pi_bridge/test_*.py; do
    modules+=("pi_bridge.$(basename "$file" .py)")
done
"${PYTHON:-python3}" -m unittest "${modules[@]}"
for file in pi_bridge/web/*.js; do node --check "$file"; done
bash -n install-pi.sh
bash -n pi_bridge/gadget.sh
