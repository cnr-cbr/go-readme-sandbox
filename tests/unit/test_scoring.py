from __future__ import annotations

import unittest

from readme_go.model import Board, Stone
from readme_go.scoring import format_half_points, score_area


def board_from_rows(*rows: str) -> Board:
    cells = tuple(
        None if cell == "." else Stone.BLACK if cell == "B" else Stone.WHITE
        for row in rows
        for cell in row
    )
    return Board(size=len(rows), cells=cells)


class AreaScoringTests(unittest.TestCase):
    def test_empty_board_has_no_territory_and_white_receives_komi(self) -> None:
        score = score_area(Board.empty(3), komi_half_points=15)

        self.assertEqual(score.black_territory, 0)
        self.assertEqual(score.white_territory, 0)
        self.assertEqual(score.neutral_points, 9)
        self.assertEqual(score.black_total_half_points, 0)
        self.assertEqual(score.white_total_half_points, 15)
        self.assertEqual(score.result.sgf_value, "W+7.5")

    def test_supported_board_sizes_score_all_intersections(self) -> None:
        for size in (9, 13, 19):
            with self.subTest(size=size):
                score = score_area(
                    Board.empty(size),
                    komi_half_points=15,
                )

                self.assertEqual(score.neutral_points, size * size)
                self.assertEqual(score.result.sgf_value, "W+7.5")

    def test_region_bordered_only_by_black_is_black_territory(self) -> None:
        score = score_area(
            board_from_rows("BBB", "B.B", "BBB"),
            komi_half_points=0,
        )

        self.assertEqual(score.black_stones, 8)
        self.assertEqual(score.black_territory, 1)
        self.assertEqual(score.black_total_half_points, 18)

    def test_region_bordered_only_by_white_is_white_territory(self) -> None:
        score = score_area(
            board_from_rows("WWW", "W.W", "WWW"),
            komi_half_points=0,
        )

        self.assertEqual(score.white_stones, 8)
        self.assertEqual(score.white_territory, 1)
        self.assertEqual(score.white_total_half_points, 18)

    def test_region_touching_both_colors_is_neutral(self) -> None:
        score = score_area(
            board_from_rows("B.W", "BBB", "BBB"),
            komi_half_points=0,
        )

        self.assertEqual(score.neutral_points, 1)
        self.assertEqual(score.black_territory, 0)
        self.assertEqual(score.white_territory, 0)

    def test_region_touching_no_stones_is_neutral(self) -> None:
        score = score_area(Board.empty(5), komi_half_points=0)

        self.assertEqual(score.neutral_points, 25)
        self.assertEqual(score.black_territory, 0)
        self.assertEqual(score.white_territory, 0)

    def test_board_edge_does_not_neutralize_territory(self) -> None:
        score = score_area(
            board_from_rows(".BB", "BBB", "BBB"),
            komi_half_points=0,
        )

        self.assertEqual(score.black_territory, 1)
        self.assertEqual(score.neutral_points, 0)

    def test_remaining_stones_count_for_their_colors(self) -> None:
        score = score_area(
            board_from_rows("BBW", "BWW", "BBW"),
            komi_half_points=0,
        )

        self.assertEqual(score.black_stones, 5)
        self.assertEqual(score.white_stones, 4)
        self.assertEqual(score.black_total_half_points, 10)
        self.assertEqual(score.white_total_half_points, 8)

    def test_uncaptured_stone_remains_alive_and_affects_boundary(self) -> None:
        score = score_area(
            board_from_rows("BBB", "BWB", "B.B"),
            komi_half_points=0,
        )

        self.assertEqual(score.black_stones, 7)
        self.assertEqual(score.white_stones, 1)
        self.assertEqual(score.neutral_points, 1)
        self.assertEqual(score.black_territory, 0)

    def test_integer_komi_can_produce_jigo(self) -> None:
        score = score_area(
            board_from_rows("BBW", "BWW", "BBW"),
            komi_half_points=2,
        )

        self.assertIsNone(score.result.winner)
        self.assertEqual(score.result.margin_half_points, 0)
        self.assertEqual(score.result.sgf_value, "0")
        self.assertEqual(score.result.display_text, "Jigo")

    def test_half_point_formatting_is_exact_and_stable(self) -> None:
        self.assertEqual(format_half_points(0), "0")
        self.assertEqual(format_half_points(1), "0.5")
        self.assertEqual(format_half_points(2), "1")
        self.assertEqual(format_half_points(15), "7.5")


if __name__ == "__main__":
    unittest.main()
