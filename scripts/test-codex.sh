#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 -I "$script_dir/../codex/test-codex.py"
timeout --kill-after=5s 90s python3 -I "$script_dir/../codex/test-exec-stage.py"
timeout --kill-after=5s 90s python3 -I "$script_dir/../codex/test-normalize-result.py"
