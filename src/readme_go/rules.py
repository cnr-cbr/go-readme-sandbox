from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable

from .coordinates import Point
from .model import Board, Move, Position, Stone, position_key


class RulesError(ValueError):
    pass


class RejectionCode(str, Enum):
    INVALID_COORDINATE = "invalid_coordinate"
    OCCUPIED = "occupied"
    SUICIDE = "suicide"
    SUPERKO = "superko"


@dataclass(frozen=True, slots=True)
class AcceptedMove:
    position: Position
    captured: tuple[Point, ...]


@dataclass(frozen=True, slots=True)
class RejectedMove:
    code: RejectionCode
    position: Position


@dataclass(frozen=True, slots=True)
class AcceptedPass:
    position: Position


MoveResult = AcceptedMove | RejectedMove


def _contains(board: Board, point: Point) -> bool:
    return point.row < board.size and point.column < board.size


def _neighbors(board: Board, point: Point) -> tuple[Point, ...]:
    candidates = (
        (point.row - 1, point.column),
        (point.row, point.column - 1),
        (point.row, point.column + 1),
        (point.row + 1, point.column),
    )
    return tuple(
        Point(row, column)
        for row, column in candidates
        if 0 <= row < board.size and 0 <= column < board.size
    )


def connected_group(board: Board, point: Point) -> frozenset[Point]:
    if not _contains(board, point):
        raise RulesError("group point is outside the board")
    color = board.at(point)
    if color is None:
        raise RulesError("group point is empty")

    group = {point}
    pending = [point]
    while pending:
        current = pending.pop()
        for neighbor in _neighbors(board, current):
            if neighbor not in group and board.at(neighbor) is color:
                group.add(neighbor)
                pending.append(neighbor)
    return frozenset(group)


def liberties(board: Board, group: Iterable[Point]) -> frozenset[Point]:
    points = frozenset(group)
    if not points:
        raise RulesError("group cannot be empty")

    first = next(iter(points))
    if not _contains(board, first):
        raise RulesError("group point is outside the board")
    color = board.at(first)
    if color is None:
        raise RulesError("group point is empty")
    if any(not _contains(board, point) or board.at(point) is not color for point in points):
        raise RulesError("group must contain one stone color")

    return frozenset(
        neighbor
        for point in points
        for neighbor in _neighbors(board, point)
        if board.at(neighbor) is None
    )


def _updated_board(
    board: Board,
    replacements: dict[Point, Stone | None],
) -> Board:
    cells = list(board.cells)
    for point, value in replacements.items():
        cells[point.row * board.size + point.column] = value
    return Board(size=board.size, cells=tuple(cells))


def apply_move(position: Position, move: Move) -> MoveResult:
    if not isinstance(position, Position) or not isinstance(move, Move):
        raise RulesError("placement requires a position and move")
    if not _contains(position.board, move.point):
        return RejectedMove(RejectionCode.INVALID_COORDINATE, position)
    if position.board.at(move.point) is not None:
        return RejectedMove(RejectionCode.OCCUPIED, position)

    placed = _updated_board(position.board, {move.point: position.to_play})
    opponent = position.to_play.opponent
    captured: set[Point] = set()
    inspected: set[Point] = set()

    for neighbor in _neighbors(placed, move.point):
        if neighbor in inspected or placed.at(neighbor) is not opponent:
            continue
        group = connected_group(placed, neighbor)
        inspected.update(group)
        if not liberties(placed, group):
            captured.update(group)

    resulting_board = placed
    if captured:
        resulting_board = _updated_board(
            placed,
            {point: None for point in captured},
        )

    own_group = connected_group(resulting_board, move.point)
    if not liberties(resulting_board, own_group):
        return RejectedMove(RejectionCode.SUICIDE, position)

    resulting_key = position_key(resulting_board)
    if resulting_key in position.seen_position_keys:
        return RejectedMove(RejectionCode.SUPERKO, position)

    captured_count = len(captured)
    black_captures = position.black_captures
    white_captures = position.white_captures
    if position.to_play is Stone.BLACK:
        black_captures += captured_count
    else:
        white_captures += captured_count

    next_position = Position(
        board=resulting_board,
        to_play=opponent,
        black_captures=black_captures,
        white_captures=white_captures,
        consecutive_passes=0,
        last_move=move.point,
        seen_position_keys=position.seen_position_keys | {resulting_key},
    )
    ordered_captures = tuple(sorted(captured, key=lambda point: (point.row, point.column)))
    return AcceptedMove(position=next_position, captured=ordered_captures)


def apply_pass(position: Position) -> AcceptedPass:
    if not isinstance(position, Position):
        raise RulesError("pass requires a position")
    return AcceptedPass(
        position=Position(
            board=position.board,
            to_play=position.to_play.opponent,
            black_captures=position.black_captures,
            white_captures=position.white_captures,
            consecutive_passes=position.consecutive_passes + 1,
            last_move=position.last_move,
            seen_position_keys=position.seen_position_keys,
        )
    )
