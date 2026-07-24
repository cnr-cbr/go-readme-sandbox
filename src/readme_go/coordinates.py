from __future__ import annotations

from dataclasses import dataclass


SUPPORTED_BOARD_SIZES = frozenset({9, 13, 19})
GO_COLUMNS = tuple(letter for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if letter != "I")


class CoordinateError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Point:
    row: int
    column: int

    def __post_init__(self) -> None:
        if (
            isinstance(self.row, bool)
            or not isinstance(self.row, int)
            or self.row < 0
            or isinstance(self.column, bool)
            or not isinstance(self.column, int)
            or self.column < 0
        ):
            raise ValueError("point indices must be non-negative integers")


def _columns(size: int) -> tuple[str, ...]:
    if isinstance(size, bool) or size not in SUPPORTED_BOARD_SIZES:
        raise CoordinateError(f"unsupported board size: {size!r}")
    return GO_COLUMNS[:size]


def format_coordinate(point: Point, size: int) -> str:
    columns = _columns(size)
    if not isinstance(point, Point):
        raise CoordinateError("coordinate point is required")
    if point.row >= size or point.column >= size:
        raise CoordinateError("point is outside the board")
    return f"{columns[point.column]}{size - point.row}"


def parse_coordinate(value: str, size: int) -> Point:
    columns = _columns(size)
    if not isinstance(value, str) or len(value) < 2:
        raise CoordinateError("coordinate must be canonical text")

    column_text = value[0]
    row_text = value[1:]
    if column_text not in columns or not row_text.isascii() or not row_text.isdigit():
        raise CoordinateError("coordinate is not on the board")
    if len(row_text) > 1 and row_text.startswith("0"):
        raise CoordinateError("coordinate row is not canonical")

    row_number = int(row_text)
    if not 1 <= row_number <= size:
        raise CoordinateError("coordinate row is outside the board")

    point = Point(size - row_number, columns.index(column_text))
    if format_coordinate(point, size) != value:
        raise CoordinateError("coordinate is not canonical")
    return point


def normalize_coordinate(value: str, size: int) -> Point:
    if not isinstance(value, str):
        raise CoordinateError("coordinate must be text")
    return parse_coordinate(value.strip().upper(), size)
