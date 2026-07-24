from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from .coordinates import CoordinateError, format_coordinate, parse_coordinate
from .model import (
    AcceptedCommand,
    Board,
    CommandSource,
    GameRecord,
    GameStatus,
    ModelError,
    Move,
    Pass,
    Position,
    Resign,
    Stone,
)
from .rules import AcceptedMove, RejectedMove, apply_move, apply_pass


class InvalidState(ValueError):
    pass


TOP_LEVEL_FIELDS = frozenset(
    {
        "schema_version",
        "game_id",
        "ruleset",
        "board_size",
        "komi",
        "moves",
    }
)
ISSUE_MOVE_FIELDS = frozenset(
    {
        "command",
        "coordinate",
        "source",
        "actor_login",
        "actor_id",
        "issue_id",
        "issue_number",
    }
)
ISSUE_PASS_FIELDS = ISSUE_MOVE_FIELDS - {"coordinate"}
OWNER_RESIGN_FIELDS = frozenset({"command", "source", "actor_login"})


@dataclass(frozen=True, slots=True)
class ReplayedGame:
    record: GameRecord
    position: Position
    status: GameStatus
    last_action: AcceptedCommand | None

    @property
    def revision(self) -> int:
        return self.record.revision


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise InvalidState(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def _require_exact_fields(
    value: object,
    expected: frozenset[str],
    context: str,
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvalidState(f"{context} must be an object")
    actual = frozenset(value)
    if actual != expected:
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        details = []
        if missing:
            details.append(f"missing {', '.join(missing)}")
        if unknown:
            details.append(f"unknown {', '.join(unknown)}")
        raise InvalidState(f"{context} has invalid fields: {'; '.join(details)}")
    return value


def _parse_command(value: object, board_size: int) -> AcceptedCommand:
    if not isinstance(value, dict):
        raise InvalidState("move record must be an object")

    command_name = value.get("command")
    source_name = value.get("source")
    if command_name == "move" and source_name == "issue":
        fields = ISSUE_MOVE_FIELDS
    elif command_name == "pass" and source_name == "issue":
        fields = ISSUE_PASS_FIELDS
    elif command_name == "resign" and source_name == "owner":
        fields = OWNER_RESIGN_FIELDS
    else:
        raise InvalidState("unsupported command and source combination")

    record = _require_exact_fields(value, fields, "move record")
    try:
        source = CommandSource(source_name)
        if command_name == "move":
            command = Move(parse_coordinate(record["coordinate"], board_size))
        elif command_name == "pass":
            command = Pass()
        else:
            command = Resign()

        return AcceptedCommand(
            command=command,
            source=source,
            actor_login=record["actor_login"],
            actor_id=record.get("actor_id"),
            issue_id=record.get("issue_id"),
            issue_number=record.get("issue_number"),
        )
    except (CoordinateError, ModelError, TypeError, ValueError) as error:
        raise InvalidState(str(error)) from error


def _validate_issue_ids(record: GameRecord) -> None:
    seen: set[int] = set()
    for accepted in record.moves:
        if accepted.source is not CommandSource.ISSUE:
            continue
        if accepted.issue_id is None:
            raise InvalidState("issue command is missing an issue identifier")
        if accepted.issue_id in seen:
            raise InvalidState("duplicate issue identifier")
        seen.add(accepted.issue_id)


def replay_game(record: GameRecord) -> ReplayedGame:
    if not isinstance(record, GameRecord):
        raise InvalidState("replay requires a game record")

    _validate_issue_ids(record)
    position = Position(board=Board.empty(record.board_size), to_play=Stone.BLACK)
    last_action: AcceptedCommand | None = None

    for accepted in record.moves:
        if isinstance(accepted.command, Move):
            result = apply_move(position, accepted.command)
            if isinstance(result, RejectedMove):
                raise InvalidState(
                    f"illegal historical move: {result.code.value}"
                )
            if not isinstance(result, AcceptedMove):
                raise InvalidState("move replay returned an unsupported result")
            position = result.position
        elif isinstance(accepted.command, Pass):
            if position.consecutive_passes:
                raise InvalidState("two-pass completion is not supported in this phase")
            position = apply_pass(position).position
        else:
            raise InvalidState("resignation outcomes are not supported in this phase")
        last_action = accepted

    return ReplayedGame(
        record=record,
        position=position,
        status=GameStatus.ACTIVE,
        last_action=last_action,
    )


def parse_game_state(
    data: str | bytes,
    repository_owner: str,
) -> GameRecord:
    if isinstance(data, bytes):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as error:
            raise InvalidState("state must be UTF-8") from error
    elif isinstance(data, str):
        text = data
    else:
        raise InvalidState("state must be text or bytes")

    try:
        document = json.loads(text, object_pairs_hook=_unique_object)
    except InvalidState:
        raise
    except (json.JSONDecodeError, TypeError, ValueError) as error:
        raise InvalidState("state must be valid JSON") from error

    top = _require_exact_fields(document, TOP_LEVEL_FIELDS, "state")
    if not isinstance(top["moves"], list):
        raise InvalidState("moves must be an array")

    try:
        board_size = top["board_size"]
        if isinstance(board_size, bool) or not isinstance(board_size, int):
            raise ModelError("board size must be an integer")
        commands = tuple(
            _parse_command(value, board_size)
            for value in top["moves"]
        )
        schema_version = top["schema_version"]
        if isinstance(schema_version, bool) or not isinstance(schema_version, int):
            raise ModelError("schema version must be an integer")
        record = GameRecord(
            schema_version=schema_version,
            game_id=top["game_id"],
            ruleset=top["ruleset"],
            board_size=board_size,
            komi=top["komi"],
            moves=commands,
        )
        record.validate_owner_sources(repository_owner)
    except (ModelError, TypeError, ValueError) as error:
        raise InvalidState(str(error)) from error

    replay_game(record)
    return record


def load_game_state(path: str | Path, repository_owner: str) -> GameRecord:
    try:
        data = Path(path).read_bytes()
    except OSError as error:
        raise InvalidState(f"unable to read state: {error}") from error
    return parse_game_state(data, repository_owner)


def _serialize_command(
    accepted: AcceptedCommand,
    board_size: int,
) -> dict[str, object]:
    if isinstance(accepted.command, Move):
        command: dict[str, object] = {
            "command": "move",
            "coordinate": format_coordinate(accepted.command.point, board_size),
            "source": accepted.source.value,
            "actor_login": accepted.actor_login,
        }
    elif isinstance(accepted.command, Pass):
        command = {
            "command": "pass",
            "source": accepted.source.value,
            "actor_login": accepted.actor_login,
        }
    else:
        command = {
            "command": "resign",
            "source": accepted.source.value,
            "actor_login": accepted.actor_login,
        }

    if accepted.source is CommandSource.ISSUE:
        command["actor_id"] = accepted.actor_id
        command["issue_id"] = accepted.issue_id
        command["issue_number"] = accepted.issue_number
    return command


def serialize_game_state(
    record: GameRecord,
    repository_owner: str,
) -> bytes:
    if not isinstance(record, GameRecord):
        raise InvalidState("serialization requires a game record")
    try:
        record.validate_owner_sources(repository_owner)
    except ModelError as error:
        raise InvalidState(str(error)) from error
    replay_game(record)

    document = {
        "schema_version": record.schema_version,
        "game_id": record.game_id,
        "ruleset": record.ruleset,
        "board_size": record.board_size,
        "komi": record.komi,
        "moves": [
            _serialize_command(accepted, record.board_size)
            for accepted in record.moves
        ],
    }
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
