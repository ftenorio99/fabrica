#!/usr/bin/env bash
set -eu
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 -B "$dir/fixtures/metrics-diagnostic/test_diagnostic.py"
