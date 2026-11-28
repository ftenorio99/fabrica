#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 -I "$script_dir/../codex/test-codex.py"
python3 -I "$script_dir/../codex/test-exec-stage.py"
