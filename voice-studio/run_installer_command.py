#!/usr/bin/env python3
"""Run one installer command while redirecting verbose output to a UTF-8 log."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--log", required=True)
    parser.add_argument("--cwd", default="")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("No command was provided.", file=sys.stderr)
        return 2

    log_path = Path(args.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8", errors="replace") as log:
        log.write("COMMAND: " + " ".join(command) + "\n\n")
        log.flush()
        child_env = os.environ.copy()
        child_env.setdefault("PYTHONUTF8", "1")
        child_env.setdefault("PYTHONIOENCODING", "utf-8")
        process = subprocess.Popen(
            command,
            cwd=args.cwd or None,
            env=child_env,
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        code = process.wait()
        log.write(f"\nEXIT_CODE: {code}\n")

    print(f"COMMAND_EXIT_CODE={code}")
    print(f"COMMAND_LOG={log_path}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
