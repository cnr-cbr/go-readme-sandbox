from __future__ import annotations

import unittest

from readme_go.board_spec import (
    BoardSpecError,
    board_spec,
)


class BoardSpecificationTests(unittest.TestCase):
    def test_supported_sizes_define_dimensions_columns_and_stars(self) -> None:
        expected = {
            9: (30, 270, 9, 5),
            13: (24, 312, 13, 5),
            19: (24, 456, 19, 9),
        }

        for size, values in expected.items():
            with self.subTest(size=size):
                cell_size, pixel_size, column_count, star_count = values
                spec = board_spec(size)

                self.assertEqual(spec.cell_size, cell_size)
                self.assertEqual(spec.pixel_size, pixel_size)
                self.assertEqual(len(spec.columns), column_count)
                self.assertNotIn("I", spec.columns)
                self.assertEqual(len(spec.star_points), star_count)
                self.assertTrue(
                    all(
                        0 <= row < size and 0 <= column < size
                        for row, column in spec.star_points
                    )
                )

    def test_star_points_match_supported_board_layouts(self) -> None:
        expected = {
            9: {(2, 2), (2, 6), (4, 4), (6, 2), (6, 6)},
            13: {(3, 3), (3, 9), (6, 6), (9, 3), (9, 9)},
            19: {
                (3, 3),
                (3, 9),
                (3, 15),
                (9, 3),
                (9, 9),
                (9, 15),
                (15, 3),
                (15, 9),
                (15, 15),
            },
        }

        for size, star_points in expected.items():
            with self.subTest(size=size):
                self.assertEqual(
                    board_spec(size).star_points,
                    frozenset(star_points),
                )

    def test_unknown_or_boolean_sizes_are_rejected(self) -> None:
        for size in (True, 8, 11, 20, "9"):
            with self.subTest(size=size):
                with self.assertRaises(BoardSpecError):
                    board_spec(size)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
