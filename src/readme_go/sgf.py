from __future__ import annotations

from . import __version__
from .model import (
    GameRecord,
    GameStatus,
    ModelError,
    Move,
    Pass,
    Resign,
    Stone,
)
from .state import InvalidState, replay_game


class SgfError(ValueError):
    pass


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("]", "\\]")


def _coordinate(move: Move) -> str:
    return (
        chr(ord("a") + move.point.column)
        + chr(ord("a") + move.point.row)
    )


def _issue_comment(
    actor_login: str,
    issue_number: int | None,
    actor_id: int | None,
) -> str:
    return (
        f"@{actor_login} via GitHub issue #{issue_number} "
        f"(actor ID {actor_id})"
    )


def serialize_sgf(record: GameRecord, repository_owner: str) -> bytes:
    if not isinstance(record, GameRecord):
        raise SgfError("SGF serialization requires a game record")
    try:
        record.validate_owner_sources(repository_owner)
        replayed = replay_game(record)
    except (InvalidState, ModelError) as error:
        raise SgfError(str(error)) from error
    if replayed.status is GameStatus.ACTIVE or replayed.result is None:
        raise SgfError("only terminal games can be archived as SGF")

    root = (
        f"(;GM[1]FF[4]CA[UTF-8]AP[readme-go:{__version__}]"
        f"RU[{_escape(record.ruleset)}]"
        f"SZ[{record.board_size}]"
        f"KM[{_escape(record.komi)}]"
        f"RE[{replayed.result.sgf_value}]"
    )
    lines = [root]
    to_play = Stone.BLACK

    for accepted in record.moves:
        if isinstance(accepted.command, (Move, Pass)):
            color = "B" if to_play is Stone.BLACK else "W"
            coordinate = (
                _coordinate(accepted.command)
                if isinstance(accepted.command, Move)
                else ""
            )
            comment = _issue_comment(
                accepted.actor_login,
                accepted.issue_number,
                accepted.actor_id,
            )
            lines.append(
                f";{color}[{coordinate}]C[{_escape(comment)}]"
            )
            to_play = to_play.opponent
        elif isinstance(accepted.command, Resign):
            color = "Black" if to_play is Stone.BLACK else "White"
            comment = (
                f"Owner @{accepted.actor_login} resigned for {color}."
            )
            lines.append(f";C[{_escape(comment)}]")

    lines.append(")")
    return ("\n".join(lines) + "\n").encode("utf-8")
