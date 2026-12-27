#!/usr/bin/env python3
"""Sandbox entrypoint for predicted-forex-week-01.

The grader runs this offline, twice, and expects byte-identical
output: copy the bind receipt PREDICTED.json (mounted at
/bot/PREDICTED.json in the sandbox, beside this file locally) to
/output/PREDICTED.json. The live trading bot is bot.py; it runs on
the entrant's own machine, never in the sandbox, and no secret is
read here.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def find_bind_file() -> Path:
    candidates = [Path("/bot/PREDICTED.json"),
                  Path(__file__).resolve().parent / "PREDICTED.json",
                  Path.cwd() / "PREDICTED.json"]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("PREDICTED.json not found in /bot or beside main.py")


def main() -> int:
    source = find_bind_file()
    out_dir = Path(os.environ.get("OUTPUT_DIR", "/output"))
    out_dir.mkdir(parents=True, exist_ok=True)
    data = source.read_bytes()
    (out_dir / "PREDICTED.json").write_bytes(data)
    print(f"copied {source} -> {out_dir / 'PREDICTED.json'} ({len(data)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
