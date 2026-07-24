from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError

from readme_go.coordinates import Point
from readme_go.model import (
    AcceptedCommand,
    Board,
    CommandSource,
    GameRecord,
    ModelError,
    Move,
    Pass,
    Position,
    Resign,
    Stone,
    canonical_komi,
    require_public_board,
    validate_owner_source,
)


def issue_move(number: int, point: Point | None = None) -> AcceptedCommand:
    return AcceptedCommand(
        command=Move(point or Point(0, number - 1)),
        source=CommandSource.ISSUE,
        actor_login=f"player-{number}",
        actor_id=200_000_000 + number,
        issue_id=100_000_000 + number,
        issue_number=number,
    )


class BoardAndPositionTests(unittest.TestCase):
    def test_board_rejects_wrong_cell_count_and_values(self) -> None:
        with self.assertRaises(ModelError):
            Board(size=9, cells=(None,) * 80)
        with self.assertRaises(ModelError):
            Board(size=9, cells=(None,) * 80 + ("B",))

    def test_board_and_position_are_immutable(self) -> None:
        board = Board.empty(9)
        position = Position(board=board, to_play=Stone.BLACK)

        with self.assertRaises(TypeError):
            board.cells[0] = Stone.BLACK  # type: ignore[index]
        with self.assertRaises(FrozenInstanceError):
            position.to_play = Stone.WHITE  # type: ignore[misc]
        with self.assertRaises(ModelError):
            Position(board=board, to_play=Stone.BLACK, black_captures=-1)
        with self.assertRaises(ModelError):
            Position(board=board, to_play=Stone.BLACK, white_captures=True)

    def test_board_reads_row_major_points(self) -> None:
        cells = (Stone.BLACK, Stone.WHITE) + (None,) * 79
        board = Board(size=9, cells=cells)

        self.assertEqual(Stone.BLACK, board.at(Point(0, 0)))
        self.assertEqual(Stone.WHITE, board.at(Point(0, 1)))
        self.assertIsNone(board.at(Point(8, 8)))


class GameRecordTests(unittest.TestCase):
    def test_revision_is_derived_from_history_length(self) -> None:
        histories = (
            (),
            (issue_move(1),),
            (issue_move(1), issue_move(2), issue_move(3)),
        )

        for expected_revision, moves in zip((0, 1, 3), histories):
            with self.subTest(revision=expected_revision):
                game = GameRecord(
                    game_id=f"sandbox-{expected_revision}",
                    board_size=9,
                    komi="7.5",
                    moves=moves,
                )
                self.assertEqual(expected_revision, game.revision)

    def test_schema_supports_future_sizes_but_public_game_requires_9x9(self) -> None:
        require_public_board(
            GameRecord(game_id="sandbox-9", board_size=9, komi="7.5")
        )

        for size in (13, 19):
            with self.subTest(size=size):
                game = GameRecord(
                    game_id=f"sandbox-{size}",
                    board_size=size,
                    komi="7.5",
                )
                with self.assertRaises(ModelError):
                    require_public_board(game)

    def test_komi_accepts_only_canonical_integer_or_half_point_text(self) -> None:
        self.assertEqual(("7", 14), canonical_komi("7"))
        self.assertEqual(("7.5", 15), canonical_komi("7.5"))

        for value in ("7.0", "07.5", "-0.5", "+7.5", " 7.5", "7.50"):
            with self.subTest(value=value):
                with self.assertRaises(ModelError):
                    canonical_komi(value)

    def test_game_identifiers_rules_and_history_are_validated(self) -> None:
        with self.assertRaises(ModelError):
            GameRecord(game_id="has spaces", board_size=9, komi="7.5")
        with self.assertRaises(ModelError):
            GameRecord(
                game_id="sandbox",
                board_size=9,
                komi="7.5",
                ruleset="unknown",
            )
        with self.assertRaises(ModelError):
            GameRecord(
                game_id="sandbox",
                board_size=9,
                komi="7.5",
                moves=[issue_move(1)],  # type: ignore[arg-type]
            )


class AcceptedCommandTests(unittest.TestCase):
    def test_issue_move_and_pass_metadata_are_accepted(self) -> None:
        move = issue_move(1, Point(5, 3))
        passed = AcceptedCommand(
            command=Pass(),
            source=CommandSource.ISSUE,
            actor_login="passer",
            actor_id=200_000_002,
            issue_id=100_000_002,
            issue_number=2,
        )

        self.assertEqual(Point(5, 3), move.command.point)
        self.assertIsInstance(passed.command, Pass)

    def test_owner_resignation_metadata_and_owner_match_are_accepted(self) -> None:
        record = AcceptedCommand(
            command=Resign(),
            source=CommandSource.OWNER,
            actor_login="cnr-cbr",
        )

        validate_owner_source(record, "cnr-cbr")

    def test_invalid_source_and_command_combinations_are_rejected(self) -> None:
        invalid = (
            {
                "command": Resign(),
                "source": CommandSource.ISSUE,
                "actor_login": "visitor",
                "actor_id": 1,
                "issue_id": 1,
                "issue_number": 1,
            },
            {
                "command": Move(Point(0, 0)),
                "source": CommandSource.OWNER,
                "actor_login": "cnr-cbr",
            },
            {
                "command": Pass(),
                "source": CommandSource.OWNER,
                "actor_login": "cnr-cbr",
            },
            {
                "command": Resign(),
                "source": CommandSource.OWNER,
                "actor_login": "cnr-cbr",
                "actor_id": 1,
            },
        )

        for fields in invalid:
            with self.subTest(fields=fields):
                with self.assertRaises(ModelError):
                    AcceptedCommand(**fields)

    def test_issue_identifiers_must_be_positive_integers(self) -> None:
        for field, value in (
            ("actor_id", 0),
            ("issue_id", -1),
            ("issue_number", True),
        ):
            fields = {
                "command": Pass(),
                "source": CommandSource.ISSUE,
                "actor_login": "visitor",
                "actor_id": 1,
                "issue_id": 1,
                "issue_number": 1,
            }
            fields[field] = value
            with self.subTest(field=field, value=value):
                with self.assertRaises(ModelError):
                    AcceptedCommand(**fields)

    def test_wrong_owner_and_unsafe_actor_login_are_rejected(self) -> None:
        record = AcceptedCommand(
            command=Resign(),
            source=CommandSource.OWNER,
            actor_login="someone-else",
        )
        with self.assertRaises(ModelError):
            validate_owner_source(record, "cnr-cbr")

        for login in ("", "line\nbreak", "\ud800", "x" * 101):
            with self.subTest(login=repr(login)):
                with self.assertRaises(ModelError):
                    AcceptedCommand(
                        command=Resign(),
                        source=CommandSource.OWNER,
                        actor_login=login,
                    )


if __name__ == "__main__":
    unittest.main()
