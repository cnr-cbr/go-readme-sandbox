from __future__ import annotations

import unittest

from readme_go.coordinates import Point
from readme_go.model import Board, Move, Position, Stone
from readme_go.rules import (
    AcceptedMove,
    RejectedMove,
    RejectionCode,
    RulesError,
    apply_move,
    connected_group,
    liberties,
)


def make_board(*rows: str) -> Board:
    size = len(rows)
    if size == 0 or any(len(row) != size for row in rows):
        raise ValueError("diagram must be a non-empty square")
    values = {".": None, "B": Stone.BLACK, "W": Stone.WHITE}
    return Board(size=size, cells=tuple(values[cell] for row in rows for cell in row))


class GroupAndLibertyTests(unittest.TestCase):
    def test_single_center_stone_has_four_liberties(self) -> None:
        board = make_board(".....", ".....", "..B..", ".....", ".....")
        group = connected_group(board, Point(2, 2))

        self.assertEqual(frozenset({Point(2, 2)}), group)
        self.assertEqual(
            frozenset(
                {Point(1, 2), Point(2, 1), Point(2, 3), Point(3, 2)}
            ),
            liberties(board, group),
        )

    def test_single_edge_stone_has_three_liberties(self) -> None:
        board = make_board("..B..", ".....", ".....", ".....", ".....")
        group = connected_group(board, Point(0, 2))

        self.assertEqual(
            frozenset({Point(0, 1), Point(0, 3), Point(1, 2)}),
            liberties(board, group),
        )

    def test_single_corner_stone_has_two_liberties(self) -> None:
        board = make_board("B....", ".....", ".....", ".....", ".....")
        group = connected_group(board, Point(0, 0))

        self.assertEqual(
            frozenset({Point(0, 1), Point(1, 0)}),
            liberties(board, group),
        )

    def test_orthogonal_chain_is_one_group(self) -> None:
        board = make_board(".....", ".....", ".BB..", "..B..", ".....")

        self.assertEqual(
            frozenset({Point(2, 1), Point(2, 2), Point(3, 2)}),
            connected_group(board, Point(2, 1)),
        )

    def test_diagonal_stones_are_separate_groups(self) -> None:
        board = make_board(".....", ".B...", "..B..", ".....", ".....")

        self.assertEqual(
            frozenset({Point(1, 1)}),
            connected_group(board, Point(1, 1)),
        )
        self.assertEqual(
            frozenset({Point(2, 2)}),
            connected_group(board, Point(2, 2)),
        )

    def test_shared_liberties_are_counted_once(self) -> None:
        board = make_board(".....", ".....", ".BB..", ".....", ".....")
        group = connected_group(board, Point(2, 1))

        self.assertEqual(
            frozenset(
                {
                    Point(1, 1),
                    Point(1, 2),
                    Point(2, 0),
                    Point(2, 3),
                    Point(3, 1),
                    Point(3, 2),
                }
            ),
            liberties(board, group),
        )

    def test_neighboring_play_changes_exact_liberties(self) -> None:
        before = make_board(".....", ".....", "..B..", ".....", ".....")
        after = make_board(".....", "..W..", "..B..", ".....", ".....")

        before_group = connected_group(before, Point(2, 2))
        after_group = connected_group(after, Point(2, 2))
        self.assertEqual(4, len(liberties(before, before_group)))
        self.assertEqual(
            frozenset({Point(2, 1), Point(2, 3), Point(3, 2)}),
            liberties(after, after_group),
        )

    def test_group_lookup_requires_an_occupied_point(self) -> None:
        board = Board.empty(5)

        with self.assertRaises(RulesError):
            connected_group(board, Point(2, 2))


class CaptureTests(unittest.TestCase):
    def test_capture_single_center_stone(self) -> None:
        position = Position(
            board=make_board(".....", "..B..", ".BW..", "..B..", "....."),
            to_play=Stone.BLACK,
            black_captures=2,
            white_captures=4,
        )

        result = apply_move(position, Move(Point(2, 3)))

        self.assertIsInstance(result, AcceptedMove)
        assert isinstance(result, AcceptedMove)
        self.assertIsNone(result.position.board.at(Point(2, 2)))
        self.assertEqual(Stone.BLACK, result.position.board.at(Point(2, 3)))
        self.assertEqual((Point(2, 2),), result.captured)
        self.assertEqual(3, result.position.black_captures)
        self.assertEqual(4, result.position.white_captures)

    def test_capture_multi_stone_chain(self) -> None:
        position = Position(
            board=make_board(".....", ".BB..", "BWW..", ".BB..", "....."),
            to_play=Stone.BLACK,
        )

        result = apply_move(position, Move(Point(2, 3)))

        self.assertIsInstance(result, AcceptedMove)
        assert isinstance(result, AcceptedMove)
        self.assertEqual((Point(2, 1), Point(2, 2)), result.captured)
        self.assertIsNone(result.position.board.at(Point(2, 1)))
        self.assertIsNone(result.position.board.at(Point(2, 2)))
        self.assertEqual(2, result.position.black_captures)

    def test_one_move_captures_two_distinct_groups(self) -> None:
        position = Position(
            board=make_board(".....", ".B.B.", "BW.WB", ".B.B.", "....."),
            to_play=Stone.BLACK,
        )

        result = apply_move(position, Move(Point(2, 2)))

        self.assertIsInstance(result, AcceptedMove)
        assert isinstance(result, AcceptedMove)
        self.assertEqual((Point(2, 1), Point(2, 3)), result.captured)
        self.assertEqual(2, result.position.black_captures)

    def test_adjacent_references_to_one_group_are_counted_once(self) -> None:
        position = Position(
            board=make_board(".BB..", "BWWB.", "BW...", ".B...", "....."),
            to_play=Stone.BLACK,
        )

        result = apply_move(position, Move(Point(2, 2)))

        self.assertIsInstance(result, AcceptedMove)
        assert isinstance(result, AcceptedMove)
        self.assertEqual(
            (Point(1, 1), Point(1, 2), Point(2, 1)),
            result.captured,
        )
        self.assertEqual(3, result.position.black_captures)

    def test_white_capture_updates_white_total(self) -> None:
        position = Position(
            board=make_board(".....", "..W..", ".WB..", "..W..", "....."),
            to_play=Stone.WHITE,
            black_captures=4,
            white_captures=1,
        )

        result = apply_move(position, Move(Point(2, 3)))

        self.assertIsInstance(result, AcceptedMove)
        assert isinstance(result, AcceptedMove)
        self.assertEqual((Point(2, 2),), result.captured)
        self.assertEqual(4, result.position.black_captures)
        self.assertEqual(2, result.position.white_captures)

    def test_corner_and_edge_captures(self) -> None:
        cases = (
            (
                make_board("W....", "B....", ".....", ".....", "....."),
                Point(0, 1),
                Point(0, 0),
            ),
            (
                make_board(".BW..", "..B..", ".....", ".....", "....."),
                Point(0, 3),
                Point(0, 2),
            ),
        )

        for board, move, captured in cases:
            with self.subTest(move=move):
                result = apply_move(
                    Position(board=board, to_play=Stone.BLACK),
                    Move(move),
                )
                self.assertIsInstance(result, AcceptedMove)
                assert isinstance(result, AcceptedMove)
                self.assertEqual((captured,), result.captured)
                self.assertIsNone(result.position.board.at(captured))

    def test_adjacent_group_with_a_liberty_remains(self) -> None:
        position = Position(
            board=make_board(".....", "..B..", ".BW..", ".....", "....."),
            to_play=Stone.BLACK,
        )

        result = apply_move(position, Move(Point(2, 3)))

        self.assertIsInstance(result, AcceptedMove)
        assert isinstance(result, AcceptedMove)
        self.assertEqual((), result.captured)
        self.assertEqual(Stone.WHITE, result.position.board.at(Point(2, 2)))


class SuicideTests(unittest.TestCase):
    def test_surrounded_placement_without_capture_is_rejected(self) -> None:
        position = Position(
            board=make_board(".....", "..W..", ".W.W.", "..W..", "....."),
            to_play=Stone.BLACK,
        )

        result = apply_move(position, Move(Point(2, 2)))

        self.assertEqual(
            RejectedMove(code=RejectionCode.SUICIDE, position=position),
            result,
        )
        self.assertIs(position, result.position)

    def test_surrounded_placement_that_captures_first_is_accepted(self) -> None:
        position = Position(
            board=make_board("..B..", ".BWB.", "BW.WB", ".BWB.", "..B.."),
            to_play=Stone.BLACK,
        )

        result = apply_move(position, Move(Point(2, 2)))

        self.assertIsInstance(result, AcceptedMove)
        assert isinstance(result, AcceptedMove)
        self.assertEqual(
            (Point(1, 2), Point(2, 1), Point(2, 3), Point(3, 2)),
            result.captured,
        )
        self.assertEqual(4, result.position.black_captures)
        self.assertGreater(
            len(
                liberties(
                    result.position.board,
                    connected_group(result.position.board, Point(2, 2)),
                )
            ),
            0,
        )

    def test_connecting_own_stones_without_liberties_is_rejected(self) -> None:
        position = Position(
            board=make_board(".....", ".WWW.", "WB.BW", ".WWW.", "....."),
            to_play=Stone.BLACK,
        )

        result = apply_move(position, Move(Point(2, 2)))

        self.assertEqual(RejectionCode.SUICIDE, result.code)
        self.assertIs(position, result.position)


class TransitionTests(unittest.TestCase):
    def test_occupied_point_is_rejected_without_state_change(self) -> None:
        position = Position(
            board=make_board(".....", ".....", "..B..", ".....", "....."),
            to_play=Stone.WHITE,
            black_captures=3,
            white_captures=2,
        )

        result = apply_move(position, Move(Point(2, 2)))

        self.assertEqual(RejectionCode.OCCUPIED, result.code)
        self.assertIs(position, result.position)

    def test_accepted_play_alternates_turn_and_preserves_input(self) -> None:
        position = Position(board=Board.empty(5), to_play=Stone.BLACK)

        result = apply_move(position, Move(Point(2, 2)))

        self.assertIsInstance(result, AcceptedMove)
        assert isinstance(result, AcceptedMove)
        self.assertEqual(Stone.WHITE, result.position.to_play)
        self.assertEqual(Stone.BLACK, result.position.board.at(Point(2, 2)))
        self.assertIsNone(position.board.at(Point(2, 2)))
        self.assertIsNot(position, result.position)

    def test_rejected_play_preserves_every_position_field(self) -> None:
        position = Position(
            board=make_board(".....", "..W..", ".W.W.", "..W..", "....."),
            to_play=Stone.BLACK,
            black_captures=7,
            white_captures=6,
        )

        result = apply_move(position, Move(Point(2, 2)))

        self.assertIsInstance(result, RejectedMove)
        self.assertIs(position, result.position)
        self.assertEqual(Stone.BLACK, result.position.to_play)
        self.assertEqual(7, result.position.black_captures)
        self.assertEqual(6, result.position.white_captures)

    def test_out_of_board_point_has_structured_rejection(self) -> None:
        position = Position(board=Board.empty(5), to_play=Stone.BLACK)

        result = apply_move(position, Move(Point(5, 0)))

        self.assertEqual(RejectionCode.INVALID_COORDINATE, result.code)
        self.assertIs(position, result.position)


if __name__ == "__main__":
    unittest.main()
