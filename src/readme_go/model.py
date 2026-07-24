from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from enum import Enum

from .coordinates import Point


SCHEMA_VERSION = 1
RULESET = "readme-go-area-psk-v1"
STATE_BOARD_SIZES = frozenset({9, 13, 19})
GAME_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}\Z")
KOMI_PATTERN = re.compile(r"(?:0|[1-9][0-9]*)(?:\.5)?\Z")


class ModelError(ValueError):
    pass


class Stone(str, Enum):
    BLACK = "B"
    WHITE = "W"

    @property
    def opponent(self) -> Stone:
        return Stone.WHITE if self is Stone.BLACK else Stone.BLACK


class GameStatus(str, Enum):
    ACTIVE = "active"
    FINISHED = "finished"
    RESIGNED = "resigned"


class CommandSource(str, Enum):
    ISSUE = "issue"
    OWNER = "owner"


@dataclass(frozen=True, slots=True)
class Board:
    size: int
    cells: tuple[Stone | None, ...]

    def __post_init__(self) -> None:
        if isinstance(self.size, bool) or not isinstance(self.size, int) or self.size < 1:
            raise ModelError("board size must be a positive integer")
        if not isinstance(self.cells, tuple) or len(self.cells) != self.size * self.size:
            raise ModelError("board cell count does not match its size")
        if any(cell is not None and not isinstance(cell, Stone) for cell in self.cells):
            raise ModelError("board cells must be stones or empty")

    @classmethod
    def empty(cls, size: int) -> Board:
        return cls(size=size, cells=(None,) * (size * size))

    def at(self, point: Point) -> Stone | None:
        if point.row >= self.size or point.column >= self.size:
            raise ModelError("point is outside the board")
        return self.cells[point.row * self.size + point.column]


def position_key(board: Board) -> str:
    if not isinstance(board, Board):
        raise ModelError("position key requires a board")
    stones = "".join("." if cell is None else cell.value for cell in board.cells)
    return f"{board.size}:{stones}"


@dataclass(frozen=True, slots=True)
class Position:
    board: Board
    to_play: Stone
    black_captures: int = 0
    white_captures: int = 0
    consecutive_passes: int = 0
    last_move: Point | None = None
    seen_position_keys: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if not isinstance(self.board, Board):
            raise ModelError("position requires a board")
        if not isinstance(self.to_play, Stone):
            raise ModelError("position requires a player to move")
        for value in (self.black_captures, self.white_captures):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ModelError("capture totals must be non-negative integers")
        if (
            isinstance(self.consecutive_passes, bool)
            or not isinstance(self.consecutive_passes, int)
            or self.consecutive_passes < 0
        ):
            raise ModelError("consecutive passes must be a non-negative integer")
        if self.last_move is not None and (
            not isinstance(self.last_move, Point)
            or self.last_move.row >= self.board.size
            or self.last_move.column >= self.board.size
        ):
            raise ModelError("last move must be on the board")
        if not isinstance(self.seen_position_keys, frozenset) or any(
            not isinstance(key, str) for key in self.seen_position_keys
        ):
            raise ModelError("seen position keys must be immutable text")

        current_key = position_key(self.board)
        if not self.seen_position_keys:
            object.__setattr__(self, "seen_position_keys", frozenset({current_key}))
        elif current_key not in self.seen_position_keys:
            raise ModelError("seen position keys must include the current board")


@dataclass(frozen=True, slots=True)
class Move:
    point: Point

    def __post_init__(self) -> None:
        if not isinstance(self.point, Point):
            raise ModelError("move requires a point")


@dataclass(frozen=True, slots=True)
class Pass:
    pass


@dataclass(frozen=True, slots=True)
class Resign:
    pass


Command = Move | Pass | Resign


def _valid_actor_login(value: str) -> bool:
    if not isinstance(value, str) or not 1 <= len(value) <= 100:
        return False
    for character in value:
        codepoint = ord(character)
        if 0xD800 <= codepoint <= 0xDFFF:
            return False
        if unicodedata.category(character) == "Cc":
            return False
    return True


def _positive_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


@dataclass(frozen=True, slots=True)
class AcceptedCommand:
    command: Command
    source: CommandSource
    actor_login: str
    actor_id: int | None = None
    issue_id: int | None = None
    issue_number: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.command, (Move, Pass, Resign)):
            raise ModelError("unsupported command")
        if not isinstance(self.source, CommandSource):
            raise ModelError("unsupported command source")
        if not _valid_actor_login(self.actor_login):
            raise ModelError("invalid actor login")

        identifiers = (self.actor_id, self.issue_id, self.issue_number)
        if self.source is CommandSource.ISSUE:
            if isinstance(self.command, Resign):
                raise ModelError("issue source cannot resign")
            if not all(_positive_integer(value) for value in identifiers):
                raise ModelError("issue source requires positive identifiers")
            return

        if not isinstance(self.command, Resign):
            raise ModelError("owner source permits resignation only")
        if any(value is not None for value in identifiers):
            raise ModelError("owner source forbids issue identifiers")


def validate_owner_source(record: AcceptedCommand, repository_owner: str) -> None:
    if record.source is not CommandSource.OWNER:
        raise ModelError("record is not owner-sourced")
    if record.actor_login != repository_owner:
        raise ModelError("owner actor does not match repository owner")


def canonical_komi(value: str) -> tuple[str, int]:
    if not isinstance(value, str) or KOMI_PATTERN.fullmatch(value) is None:
        raise ModelError("komi must be canonical integer or half-point text")
    whole, separator, fraction = value.partition(".")
    half_points = int(whole) * 2 + (1 if separator and fraction == "5" else 0)
    return value, half_points


@dataclass(frozen=True, slots=True)
class GameRecord:
    game_id: str
    board_size: int
    komi: str
    moves: tuple[AcceptedCommand, ...] = ()
    schema_version: int = SCHEMA_VERSION
    ruleset: str = RULESET

    def __post_init__(self) -> None:
        if self.schema_version != SCHEMA_VERSION:
            raise ModelError("unsupported schema version")
        if self.ruleset != RULESET:
            raise ModelError("unsupported ruleset")
        if not isinstance(self.game_id, str) or GAME_ID_PATTERN.fullmatch(self.game_id) is None:
            raise ModelError("invalid game identifier")
        if isinstance(self.board_size, bool) or self.board_size not in STATE_BOARD_SIZES:
            raise ModelError("unsupported state board size")
        canonical_komi(self.komi)
        if not isinstance(self.moves, tuple) or any(
            not isinstance(move, AcceptedCommand) for move in self.moves
        ):
            raise ModelError("moves must be an immutable accepted-command history")

    @property
    def revision(self) -> int:
        return len(self.moves)

    @property
    def komi_half_points(self) -> int:
        return canonical_komi(self.komi)[1]

    def validate_owner_sources(self, repository_owner: str) -> None:
        for move in self.moves:
            if move.source is CommandSource.OWNER:
                validate_owner_source(move, repository_owner)


def require_public_board(game: GameRecord) -> GameRecord:
    if not isinstance(game, GameRecord) or game.board_size != 9:
        raise ModelError("public v0 game must use a 9x9 board")
    return game
