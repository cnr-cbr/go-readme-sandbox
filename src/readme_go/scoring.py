from __future__ import annotations

from dataclasses import dataclass

from .coordinates import Point
from .model import Board, Stone


class ScoringError(ValueError):
    pass


def format_half_points(value: int) -> str:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ScoringError("half-points must be a non-negative integer")
    whole, half = divmod(value, 2)
    return f"{whole}.5" if half else str(whole)


@dataclass(frozen=True, slots=True)
class GameResult:
    winner: Stone | None
    margin_half_points: int | None
    by_resignation: bool = False

    def __post_init__(self) -> None:
        if self.winner is not None and not isinstance(self.winner, Stone):
            raise ScoringError("winner must be a stone color or jigo")
        if self.by_resignation:
            if self.winner is None or self.margin_half_points is not None:
                raise ScoringError("resignation requires a winner and no margin")
            return
        if (
            isinstance(self.margin_half_points, bool)
            or not isinstance(self.margin_half_points, int)
            or self.margin_half_points < 0
        ):
            raise ScoringError("scored result requires a non-negative margin")
        if (self.winner is None) != (self.margin_half_points == 0):
            raise ScoringError("only a zero-margin result is jigo")

    @classmethod
    def scored(
        cls,
        black_total_half_points: int,
        white_total_half_points: int,
    ) -> GameResult:
        difference = black_total_half_points - white_total_half_points
        if difference == 0:
            return cls(winner=None, margin_half_points=0)
        winner = Stone.BLACK if difference > 0 else Stone.WHITE
        return cls(winner=winner, margin_half_points=abs(difference))

    @classmethod
    def resignation(cls, winner: Stone) -> GameResult:
        return cls(winner=winner, margin_half_points=None, by_resignation=True)

    @property
    def sgf_value(self) -> str:
        if self.winner is None:
            return "0"
        prefix = "B" if self.winner is Stone.BLACK else "W"
        if self.by_resignation:
            return f"{prefix}+R"
        margin = self.margin_half_points
        if margin is None:
            raise ScoringError("scored winner is missing a margin")
        return f"{prefix}+{format_half_points(margin)}"

    @property
    def display_text(self) -> str:
        if self.winner is None:
            return "Jigo"
        color = "Black" if self.winner is Stone.BLACK else "White"
        if self.by_resignation:
            return f"{color} wins by resignation"
        margin = self.margin_half_points
        if margin is None:
            raise ScoringError("scored winner is missing a margin")
        unit = "point" if margin == 2 else "points"
        return f"{color} wins by {format_half_points(margin)} {unit}"


@dataclass(frozen=True, slots=True)
class AreaScore:
    black_stones: int
    white_stones: int
    black_territory: int
    white_territory: int
    neutral_points: int
    komi_half_points: int

    def __post_init__(self) -> None:
        values = (
            self.black_stones,
            self.white_stones,
            self.black_territory,
            self.white_territory,
            self.neutral_points,
            self.komi_half_points,
        )
        if any(
            isinstance(value, bool)
            or not isinstance(value, int)
            or value < 0
            for value in values
        ):
            raise ScoringError("score components must be non-negative integers")

    @property
    def black_total_half_points(self) -> int:
        return 2 * (self.black_stones + self.black_territory)

    @property
    def white_total_half_points(self) -> int:
        return (
            2 * (self.white_stones + self.white_territory)
            + self.komi_half_points
        )

    @property
    def result(self) -> GameResult:
        return GameResult.scored(
            self.black_total_half_points,
            self.white_total_half_points,
        )


def _neighbors(board: Board, point: Point) -> tuple[Point, ...]:
    candidates = (
        (point.row - 1, point.column),
        (point.row, point.column - 1),
        (point.row, point.column + 1),
        (point.row + 1, point.column),
    )
    return tuple(
        Point(row=row, column=column)
        for row, column in candidates
        if 0 <= row < board.size and 0 <= column < board.size
    )


def score_area(board: Board, komi_half_points: int) -> AreaScore:
    if not isinstance(board, Board):
        raise ScoringError("area scoring requires a board")
    if (
        isinstance(komi_half_points, bool)
        or not isinstance(komi_half_points, int)
        or komi_half_points < 0
    ):
        raise ScoringError("komi must be a non-negative half-point integer")

    black_stones = sum(cell is Stone.BLACK for cell in board.cells)
    white_stones = sum(cell is Stone.WHITE for cell in board.cells)
    unvisited = {
        Point(row=row, column=column)
        for row in range(board.size)
        for column in range(board.size)
        if board.at(Point(row=row, column=column)) is None
    }
    black_territory = 0
    white_territory = 0
    neutral_points = 0

    while unvisited:
        start = next(iter(unvisited))
        unvisited.remove(start)
        region = {start}
        pending = [start]
        boundary: set[Stone] = set()

        while pending:
            current = pending.pop()
            for neighbor in _neighbors(board, current):
                cell = board.at(neighbor)
                if cell is None:
                    if neighbor in unvisited:
                        unvisited.remove(neighbor)
                        region.add(neighbor)
                        pending.append(neighbor)
                else:
                    boundary.add(cell)

        if boundary == {Stone.BLACK}:
            black_territory += len(region)
        elif boundary == {Stone.WHITE}:
            white_territory += len(region)
        else:
            neutral_points += len(region)

    return AreaScore(
        black_stones=black_stones,
        white_stones=white_stones,
        black_territory=black_territory,
        white_territory=white_territory,
        neutral_points=neutral_points,
        komi_half_points=komi_half_points,
    )
