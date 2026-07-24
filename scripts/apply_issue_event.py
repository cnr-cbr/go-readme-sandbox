from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

from readme_go.application import process_issue_event


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Apply a GitHub issue event to README Go state"
    )
    parser.add_argument("--event", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=REPOSITORY_ROOT)
    arguments = parser.parse_args()

    try:
        event = json.loads(arguments.event.read_bytes())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        event = None
    result = process_issue_event(arguments.root, event)
    sys.stdout.buffer.write(result.to_json_bytes())
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
