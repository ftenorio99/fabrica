#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "$0")" && pwd)"
exec python3 -I "$script_dir/fixtures/publication-check/test_publication.py" "$@"
