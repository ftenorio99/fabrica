#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
case "${1:-}" in
  ''|--pacote|--legado) ;;
  *) echo "uso: $0 [--pacote|--legado]" >&2; exit 2 ;;
esac
if [[ ${1:-} != --legado ]]; then
  python3 -I "$script_dir/../codex/test-codex.py"
fi
if [[ ${1:-} != --pacote ]]; then
  timeout --kill-after=5s 90s python3 -I "$script_dir/../codex/test-exec-stage.py"
  timeout --kill-after=5s 90s python3 -I "$script_dir/../codex/test-normalize-result.py"
fi
