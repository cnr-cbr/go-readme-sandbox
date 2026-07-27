from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping

from .model import GameRecord, GameStatus
from .sgf import serialize_sgf
from .state import replay_game, serialize_game_state


class ArchiveErrorCode(str, Enum):
    ACTIVE_GAME = "active_game"
    REUSED_GAME_ID = "reused_game_id"
    ARCHIVE_MISMATCH = "archive_mismatch"


class ArchiveError(ValueError):
    def __init__(self, code: ArchiveErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class TerminalArchive:
    game_id: str
    current_json: bytes
    sgf: bytes

    @property
    def files(self) -> dict[str, bytes]:
        archive_root = f"game/archive/{self.game_id}"
        return {
            "game/current.json": self.current_json,
            f"{archive_root}.json": self.current_json,
            f"{archive_root}.sgf": self.sgf,
        }


def build_terminal_archive(
    record: GameRecord,
    repository_owner: str,
) -> TerminalArchive:
    replayed = replay_game(record)
    if replayed.status is GameStatus.ACTIVE:
        raise ArchiveError(
            ArchiveErrorCode.ACTIVE_GAME,
            "active game cannot be archived",
        )
    current_json = serialize_game_state(record, repository_owner)
    return TerminalArchive(
        game_id=record.game_id,
        current_json=current_json,
        sgf=serialize_sgf(record, repository_owner),
    )


def start_new_game(
    current: GameRecord,
    game_id: str,
    repository_owner: str,
    existing_files: Mapping[str, bytes],
) -> GameRecord:
    replayed = replay_game(current)
    if replayed.status is GameStatus.ACTIVE:
        raise ArchiveError(
            ArchiveErrorCode.ACTIVE_GAME,
            "active game cannot be replaced",
        )

    requested_root = f"game/archive/{game_id}"
    if (
        game_id == current.game_id
        or f"{requested_root}.json" in existing_files
        or f"{requested_root}.sgf" in existing_files
    ):
        raise ArchiveError(
            ArchiveErrorCode.REUSED_GAME_ID,
            "game identifier has already been used",
        )

    expected = build_terminal_archive(current, repository_owner).files
    current_root = f"game/archive/{current.game_id}"
    for path in (f"{current_root}.json", f"{current_root}.sgf"):
        if existing_files.get(path) != expected[path]:
            raise ArchiveError(
                ArchiveErrorCode.ARCHIVE_MISMATCH,
                "terminal archive is missing or does not match current state",
            )

    return GameRecord(
        game_id=game_id,
        board_size=current.board_size,
        komi=current.komi,
        schema_version=current.schema_version,
        ruleset=current.ruleset,
    )
