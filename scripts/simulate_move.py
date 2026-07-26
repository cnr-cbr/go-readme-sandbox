from __future__ import annotations

import argparse
from pathlib import Path
import sys


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

from readme_go.application import process_issue_event
from readme_go.config import load_project_config


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Apply a synthetic move or pass to README Go locally"
    )
    parser.add_argument("--command", required=True)
    parser.add_argument("--game", required=True)
    parser.add_argument("--revision", type=int, required=True)
    parser.add_argument("--issue-id", type=int, required=True)
    parser.add_argument("--issue-number", type=int, required=True)
    parser.add_argument("--actor-id", type=int, required=True)
    parser.add_argument("--actor-login", required=True)
    parser.add_argument("--root", type=Path, default=REPOSITORY_ROOT)
    arguments = parser.parse_args()

    config = load_project_config(arguments.root / "readme-go.toml")
    title = (
        "[README Go] Pass"
        if arguments.command == "pass"
        else (
            "[README Go] Move "
            f"{arguments.command.removeprefix('move ')}"
        )
    )
    body = (
        "<!-- README_GO_COMMAND_V1 -->\n"
        f"command: {arguments.command}\n"
        f"game: {arguments.game}\n"
        f"revision: {arguments.revision}\n"
        "<!-- /README_GO_COMMAND_V1 -->\n\n"
        "Synthetic local issue command."
    )
    event = {
        "repository": {"full_name": config.repository},
        "issue": {
            "id": arguments.issue_id,
            "number": arguments.issue_number,
            "title": title,
            "body": body,
            "user": {
                "id": arguments.actor_id,
                "login": arguments.actor_login,
            },
        },
    }
    result = process_issue_event(arguments.root, event)
    sys.stdout.buffer.write(result.to_json_bytes())
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
