from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import subprocess
import sys
import unittest

from readme_go.coordinates import Point
from readme_go.model import (
    AcceptedCommand,
    Board,
    CommandSource,
    GameRecord,
    Move,
    Pass,
    Position,
    Stone,
    position_key,
)
from readme_go.rules import (
    AcceptedMove,
    AcceptedPass,
    RejectedMove,
    RejectionCode,
    apply_move,
    apply_pass,
)


def board_from_rows(*rows: str) -> Board:
    cells = tuple(
        None if cell == "." else Stone.BLACK if cell == "B" else Stone.WHITE
        for row in rows
        for cell in row
    )
    return Board(size=len(rows), cells=cells)


def ko_position() -> Position:
    return Position(
        board=board_from_rows(
            ".....",
            "..BW.",
            ".BW.W",
            "..BW.",
            ".....",
        ),
        to_play=Stone.BLACK,
    )


class PositionalSuperkoTests(unittest.TestCase):
    def test_immediate_ko_recapture_is_rejected(self) -> None:
        before_capture = ko_position()

        capture = apply_move(before_capture, Move(Point(row=2, column=3)))

        self.assertIsInstance(capture, AcceptedMove)
        recapture = apply_move(capture.position, Move(Point(row=2, column=2)))
        self.assertEqual(
            recapture,
            RejectedMove(
                code=RejectionCode.SUPERKO,
                position=capture.position,
            ),
        )

    def test_ko_recapture_is_accepted_when_other_play_changes_board(self) -> None:
        capture = apply_move(ko_position(), Move(Point(row=2, column=3)))
        self.assertIsInstance(capture, AcceptedMove)
        threat = apply_move(capture.position, Move(Point(row=0, column=0)))
        self.assertIsInstance(threat, AcceptedMove)
        reply = apply_move(threat.position, Move(Point(row=0, column=1)))
        self.assertIsInstance(reply, AcceptedMove)

        recapture = apply_move(reply.position, Move(Point(row=2, column=2)))

        self.assertIsInstance(recapture, AcceptedMove)
        self.assertEqual(recapture.captured, (Point(row=2, column=3),))

    def test_candidate_matching_an_older_position_is_rejected(self) -> None:
        initial = Position(board=Board.empty(5), to_play=Stone.BLACK)
        preview = apply_move(initial, Move(Point(row=2, column=2)))
        self.assertIsInstance(preview, AcceptedMove)
        blocked = replace(
            initial,
            seen_position_keys=initial.seen_position_keys
            | {position_key(preview.position.board)},
        )

        result = apply_move(blocked, Move(Point(row=2, column=2)))

        self.assertEqual(
            result,
            RejectedMove(code=RejectionCode.SUPERKO, position=blocked),
        )

    def test_synthetic_longer_cycle_rejects_final_repeating_placement(self) -> None:
        state = Position(board=Board.empty(5), to_play=Stone.BLACK)
        for point in (
            Point(row=0, column=0),
            Point(row=4, column=4),
            Point(row=0, column=4),
            Point(row=4, column=0),
        ):
            result = apply_move(state, Move(point))
            self.assertIsInstance(result, AcceptedMove)
            state = result.position

        current_only = replace(
            state,
            seen_position_keys=frozenset({position_key(state.board)}),
        )
        preview = apply_move(current_only, Move(Point(row=2, column=2)))
        self.assertIsInstance(preview, AcceptedMove)
        cycle = replace(
            state,
            seen_position_keys=state.seen_position_keys
            | {position_key(preview.position.board)},
        )

        result = apply_move(cycle, Move(Point(row=2, column=2)))

        self.assertEqual(
            result,
            RejectedMove(code=RejectionCode.SUPERKO, position=cycle),
        )

    def test_rejected_repetition_preserves_position_and_history(self) -> None:
        capture = apply_move(ko_position(), Move(Point(row=2, column=3)))
        self.assertIsInstance(capture, AcceptedMove)

        result = apply_move(capture.position, Move(Point(row=2, column=2)))

        self.assertIsInstance(result, RejectedMove)
        self.assertIs(result.position, capture.position)
        self.assertEqual(
            result.position.seen_position_keys,
            capture.position.seen_position_keys,
        )

    def test_pass_keeps_positional_history(self) -> None:
        state = Position(board=Board.empty(5), to_play=Stone.BLACK)

        result = apply_pass(state)

        self.assertIsInstance(result, AcceptedPass)
        self.assertEqual(result.position.board, state.board)
        self.assertEqual(
            result.position.seen_position_keys,
            state.seen_position_keys,
        )
        self.assertEqual(result.position.consecutive_passes, 1)
        self.assertEqual(result.position.to_play, Stone.WHITE)


class PositionKeyTests(unittest.TestCase):
    def test_equal_boards_have_equal_keys_in_separate_processes(self) -> None:
        repository = Path(__file__).resolve().parents[2]
        script = (
            "import sys;"
            "sys.path.insert(0, 'src');"
            "from readme_go.model import Board, position_key;"
            "print(position_key(Board.empty(9)))"
        )

        first = subprocess.check_output(
            [sys.executable, "-c", script],
            cwd=repository,
            text=True,
        )
        second = subprocess.check_output(
            [sys.executable, "-c", script],
            cwd=repository,
            text=True,
        )

        self.assertEqual(first, second)
        self.assertEqual(first.rstrip(), "9:" + "." * 81)

    def test_nonboard_metadata_does_not_change_key(self) -> None:
        board = board_from_rows(
            ".....",
            ".....",
            "..B..",
            ".....",
            ".....",
        )
        first = Position(board=board, to_play=Stone.WHITE)
        second = Position(
            board=board,
            to_play=Stone.BLACK,
            black_captures=4,
            white_captures=3,
            consecutive_passes=1,
            last_move=Point(row=2, column=2),
        )
        initial_record = GameRecord(
            game_id="key-test",
            board_size=9,
            komi="7.5",
        )
        revised_record = GameRecord(
            game_id="key-test",
            board_size=9,
            komi="7.5",
            moves=(
                AcceptedCommand(
                    command=Pass(),
                    source=CommandSource.ISSUE,
                    actor_login="player",
                    actor_id=1,
                    issue_id=1,
                    issue_number=1,
                ),
            ),
        )

        self.assertNotEqual(initial_record.revision, revised_record.revision)
        self.assertEqual(position_key(first.board), position_key(second.board))

    def test_board_size_or_cell_change_changes_key(self) -> None:
        empty_five = Board.empty(5)
        changed = board_from_rows(
            ".....",
            ".....",
            "..B..",
            ".....",
            ".....",
        )

        self.assertNotEqual(position_key(empty_five), position_key(changed))
        self.assertNotEqual(position_key(empty_five), position_key(Board.empty(9)))


if __name__ == "__main__":
    unittest.main()
