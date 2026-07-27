from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .application import process_issue_event
from .config import ConfigError, load_project_config
from .model import Stone
from .operations import (
    Installation,
    OperationError,
    initialize_installation,
    new_game,
    resign_game,
    set_accepting_moves,
    validate_installation,
)
from .rendering import (
    RenderingError,
    build_render_plan,
    stale_render_paths,
    write_render_plan,
)


def _write_document(document: dict[str, object]) -> None:
    content = (
        json.dumps(
            document,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    )
    sys.stdout.write(content)


def _installation_document(
    code: str,
    installation: Installation,
) -> dict[str, object]:
    return {
        "outcome": "accepted",
        "code": code,
        "game_id": installation.record.game_id,
        "revision": installation.record.revision,
        "status": installation.game.status.value,
    }


def _read_event(path: Path) -> object:
    try:
        return json.loads(path.read_bytes())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _simulate_event(arguments: argparse.Namespace) -> object:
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
        f"game: {arguments.game_id}\n"
        f"revision: {arguments.revision}\n"
        "<!-- /README_GO_COMMAND_V1 -->\n\n"
        "Synthetic local issue command."
    )
    return {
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


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="readme-go",
        description="Manage a README Go installation",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="repository root (default: current directory)",
    )
    commands = parser.add_subparsers(dest="operation", required=True)

    initialize = commands.add_parser("initialize")
    initialize.add_argument("--game-id", required=True)
    initialize.add_argument(
        "--board-size",
        type=int,
        choices=(9, 13, 19),
    )
    initialize.add_argument("--komi")

    render = commands.add_parser("render")
    render_mode = render.add_mutually_exclusive_group(required=True)
    render_mode.add_argument("--check", action="store_true")
    render_mode.add_argument("--write", action="store_true")

    commands.add_parser("validate")

    play = commands.add_parser("play")
    play.add_argument("--event", type=Path, required=True)

    simulate = commands.add_parser("simulate")
    simulate.add_argument("--command", required=True)
    simulate.add_argument("--game-id", required=True)
    simulate.add_argument("--revision", type=int, required=True)
    simulate.add_argument("--issue-id", type=int, required=True)
    simulate.add_argument("--issue-number", type=int, required=True)
    simulate.add_argument("--actor-id", type=int, required=True)
    simulate.add_argument("--actor-login", required=True)

    commands.add_parser("pause")
    commands.add_parser("resume")

    resign = commands.add_parser("resign")
    resign.add_argument("--game-id", required=True)
    resign.add_argument(
        "--confirm-color",
        choices=("black", "white"),
        required=True,
    )

    fresh = commands.add_parser("new-game")
    fresh.add_argument("--game-id", required=True)
    return parser


def _run(arguments: argparse.Namespace) -> tuple[int, dict[str, object]]:
    operation = arguments.operation
    root = arguments.root

    if operation == "play":
        result = process_issue_event(
            root,
            _read_event(arguments.event),
        )
        return result.exit_code, result.to_document()
    if operation == "simulate":
        result = process_issue_event(
            root,
            _simulate_event(arguments),
        )
        return result.exit_code, result.to_document()
    if operation == "initialize":
        installation = initialize_installation(
            root,
            arguments.game_id,
            board_size=arguments.board_size,
            komi=arguments.komi,
        )
        return 0, _installation_document(
            "initialized",
            installation,
        )
    if operation == "render":
        plan = build_render_plan(root)
        stale = stale_render_paths(root, plan)
        if arguments.check:
            if stale:
                return 1, {
                    "outcome": "error",
                    "code": "stale_render",
                    "paths": list(stale),
                }
            return 0, {
                "outcome": "accepted",
                "code": "render_current",
            }
        write_render_plan(root, plan)
        return 0, {
            "outcome": "accepted",
            "code": "rendered",
        }
    if operation == "validate":
        installation = validate_installation(root)
        return 0, _installation_document(
            "valid",
            installation,
        )
    if operation in {"pause", "resume"}:
        accepting_moves = operation == "resume"
        installation = set_accepting_moves(
            root,
            accepting_moves,
        )
        return 0, _installation_document(
            "resumed" if accepting_moves else "paused",
            installation,
        )
    if operation == "resign":
        color = (
            Stone.BLACK
            if arguments.confirm_color == "black"
            else Stone.WHITE
        )
        installation = resign_game(
            root,
            game_id=arguments.game_id,
            confirm_color=color,
        )
        return 0, _installation_document(
            "resigned",
            installation,
        )
    if operation == "new-game":
        installation = new_game(root, arguments.game_id)
        return 0, _installation_document(
            "new_game",
            installation,
        )
    raise OperationError("unsupported_operation")


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        exit_code, document = _run(arguments)
    except OperationError as error:
        exit_code = 1
        document = {
            "outcome": "error",
            "code": error.code,
        }
    except (ConfigError, RenderingError, ValueError):
        exit_code = 1
        document = {
            "outcome": "error",
            "code": "invalid_installation",
        }
    except Exception:
        exit_code = 1
        document = {
            "outcome": "error",
            "code": "internal_error",
        }
    _write_document(document)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
