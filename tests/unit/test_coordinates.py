from __future__ import annotations

import unittest

from readme_go.coordinates import (
    CoordinateError,
    Point,
    format_coordinate,
    normalize_coordinate,
    parse_coordinate,
)


class CoordinateTests(unittest.TestCase):
    def test_every_9x9_point_round_trips(self) -> None:
        for row in range(9):
            for column in range(9):
                with self.subTest(row=row, column=column):
                    point = Point(row, column)
                    self.assertEqual(
                        point,
                        parse_coordinate(format_coordinate(point, 9), 9),
                    )

    def test_9x9_boundaries_map_to_row_major_indices(self) -> None:
        self.assertEqual(Point(0, 0), parse_coordinate("A9", 9))
        self.assertEqual(Point(8, 0), parse_coordinate("A1", 9))
        self.assertEqual(Point(8, 8), parse_coordinate("J1", 9))

    def test_i_and_out_of_range_coordinates_are_rejected(self) -> None:
        invalid = ("I9", "A0", "A10", "K9", "J10", "", "99")

        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(CoordinateError):
                    parse_coordinate(value, 9)

    def test_local_input_is_normalized(self) -> None:
        self.assertEqual(Point(5, 3), normalize_coordinate("  d4  ", 9))
        self.assertEqual("D4", format_coordinate(Point(5, 3), 9))

    def test_strict_parser_rejects_noncanonical_public_input(self) -> None:
        for value in ("d4", " D4", "D4 ", "d04"):
            with self.subTest(value=value):
                with self.assertRaises(CoordinateError):
                    parse_coordinate(value, 9)

    def test_13x13_and_19x19_boundaries_and_round_trips(self) -> None:
        boundaries = {
            13: (("A13", Point(0, 0)), ("N1", Point(12, 12))),
            19: (("A19", Point(0, 0)), ("T1", Point(18, 18))),
        }

        for size, expected in boundaries.items():
            for coordinate, point in expected:
                with self.subTest(size=size, coordinate=coordinate):
                    self.assertEqual(point, parse_coordinate(coordinate, size))
                    self.assertEqual(coordinate, format_coordinate(point, size))

            for row in range(size):
                for column in range(size):
                    point = Point(row, column)
                    self.assertEqual(
                        point,
                        parse_coordinate(format_coordinate(point, size), size),
                    )

    def test_point_and_board_size_boundaries_are_enforced(self) -> None:
        with self.assertRaises(ValueError):
            Point(-1, 0)
        with self.assertRaises(ValueError):
            Point(0, -1)
        with self.assertRaises(CoordinateError):
            format_coordinate(Point(9, 0), 9)
        with self.assertRaises(CoordinateError):
            parse_coordinate("A9", 8)


if __name__ == "__main__":
    unittest.main()
