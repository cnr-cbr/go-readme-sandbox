from __future__ import annotations

from pathlib import Path
import unittest

from readme_go.coordinates import Point
from readme_go.model import (
    AcceptedCommand,
    CommandSource,
    GameRecord,
    Move,
    Pass,
    Resign,
)
from readme_go.sgf import serialize_sgf


OWNER = "cnr-cbr"
SNAPSHOT_ROOT = Path(__file__).parent / "snapshots"


def issue(
    command: Move | Pass,
    number: int,
    login: str,
    actor_id: int,
) -> AcceptedCommand:
    return AcceptedCommand(
        command=command,
        source=CommandSource.ISSUE,
        actor_login=login,
        actor_id=actor_id,
        issue_id=10_000 + number,
        issue_number=number,
    )


class SgfTests(unittest.TestCase):
    def test_moves_and_passes_have_correct_colors_coordinates_and_comments(self) -> None:
        record = GameRecord(
            game_id="sgf-scored",
            board_size=9,
            komi="7.5",
            moves=(
                issue(Move(Point(row=5, column=3)), 1, "black", 101),
                issue(Move(Point(row=5, column=4)), 2, "white", 202),
                issue(Pass(), 3, "black", 101),
                issue(Pass(), 4, "white", 202),
            ),
        )

        actual = serialize_sgf(record, OWNER)

        self.assertEqual(
            actual,
            (SNAPSHOT_ROOT / "scored-game.sgf").read_bytes(),
        )

    def test_scored_finish_uses_exact_result_value(self) -> None:
        record = GameRecord(
            game_id="sgf-empty",
            board_size=9,
            komi="7.5",
            moves=(
                issue(Pass(), 1, "first", 101),
                issue(Pass(), 2, "second", 202),
            ),
        )

        self.assertIn(b"RE[W+7.5]", serialize_sgf(record, OWNER))

    def test_supported_board_sizes_are_recorded_in_terminal_sgf(self) -> None:
        for size in (9, 13, 19):
            with self.subTest(size=size):
                record = GameRecord(
                    game_id=f"sgf-{size}",
                    board_size=size,
                    komi="7.5",
                    moves=(
                        issue(Pass(), 1, "first", 101),
                        issue(Pass(), 2, "second", 202),
                    ),
                )

                serialized = serialize_sgf(record, OWNER)

                self.assertIn(f"SZ[{size}]".encode(), serialized)
                self.assertIn(b"RE[W+7.5]", serialized)

    def test_resignation_has_result_and_explanatory_comment(self) -> None:
        record = GameRecord(
            game_id="sgf-resigned",
            board_size=9,
            komi="7.5",
            moves=(
                AcceptedCommand(
                    command=Resign(),
                    source=CommandSource.OWNER,
                    actor_login=OWNER,
                ),
            ),
        )

        actual = serialize_sgf(record, OWNER)

        self.assertEqual(
            actual,
            (SNAPSHOT_ROOT / "resigned-game.sgf").read_bytes(),
        )

    def test_sgf_metacharacters_are_escaped_in_attribution(self) -> None:
        record = GameRecord(
            game_id="sgf-escaping",
            board_size=9,
            komi="7.5",
            moves=(
                issue(Pass(), 1, r"odd]\name", 101),
                issue(Pass(), 2, "other", 202),
            ),
        )

        actual = serialize_sgf(record, OWNER).decode("utf-8")

        self.assertIn(r"C[@odd\]\\name via GitHub issue #1", actual)


if __name__ == "__main__":
    unittest.main()
