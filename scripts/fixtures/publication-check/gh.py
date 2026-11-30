#!/usr/bin/python3 -I
"""Imita somente leituras previstas e registra chamadas da suíte offline."""

import base64
import json
import os
import sys
from pathlib import Path

root = Path(os.environ["GH_CONFIG_DIR"])
data = json.loads((root / "responses.json").read_bytes())
args = sys.argv[1:]
with (root / "calls.jsonl").open("a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\n")
print("dado-neutro-8dad975cf8", file=sys.stderr)
if args == ["--version"]:
    print("gh version 2.105.0 (fixture)")
elif args == ["auth", "status"]:
    pass
elif args[:5] == ["api", "--hostname", "github.com", "--method", "GET"] and len(args) in (6, 8):
    entry = data[args[5]]
    if args[6:] != entry.get("flags", []):
        raise SystemExit(3)
    if "binary" in entry:
        sys.stdout.buffer.write(base64.b64decode(entry["binary"], validate=True))
    else:
        print(json.dumps(entry["value"], ensure_ascii=False))
else:
    raise SystemExit(4)
