from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping


GO_COLUMNS = tuple(
    letter for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if letter != "I"
)


class BoardSpecError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class BoardSpec:
    size: int
    cell_size: int
    star_points: frozenset[tuple[int, int]]

    @property
    def columns(self) -> tuple[str, ...]:
        return GO_COLUMNS[: self.size]

    @property
    def pixel_size(self) -> int:
        return self.size * self.cell_size


def _stars(*coordinates: tuple[int, int]) -> frozenset[tuple[int, int]]:
    return frozenset(coordinates)


BOARD_SPECS: Mapping[int, BoardSpec] = MappingProxyType(
    {
        9: BoardSpec(
            size=9,
            cell_size=30,
            star_points=_stars(
                (2, 2),
                (2, 6),
                (4, 4),
                (6, 2),
                (6, 6),
            ),
        ),
        13: BoardSpec(
            size=13,
            cell_size=24,
            star_points=_stars(
                (3, 3),
                (3, 6),
                (3, 9),
                (6, 3),
                (6, 6),
                (6, 9),
                (9, 3),
                (9, 6),
                (9, 9),
            ),
        ),
        19: BoardSpec(
            size=19,
            cell_size=24,
            star_points=_stars(
                (3, 3),
                (3, 9),
                (3, 15),
                (9, 3),
                (9, 9),
                (9, 15),
                (15, 3),
                (15, 9),
                (15, 15),
            ),
        ),
    }
)
SUPPORTED_BOARD_SIZES = frozenset(BOARD_SPECS)


def board_spec(size: int) -> BoardSpec:
    if isinstance(size, bool):
        raise BoardSpecError(f"unsupported board size: {size!r}")
    try:
        return BOARD_SPECS[size]
    except (KeyError, TypeError) as error:
        raise BoardSpecError(f"unsupported board size: {size!r}") from error
