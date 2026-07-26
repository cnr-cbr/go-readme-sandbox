from __future__ import annotations

import unittest

from readme_go.archive import (
    ArchiveError,
    ArchiveErrorCode,
    build_terminal_archive,
    start_new_game,
)
from readme_go.model import (
    AcceptedCommand,
    CommandSource,
    GameRecord,
    Pass,
    Resign,
)
from readme_go.state import serialize_game_state


OWNER = "cnr-cbr"


def passed(number: int, actor_id: int) -> AcceptedCommand:
    return AcceptedCommand(
        command=Pass(),
        source=CommandSource.ISSUE,
        actor_login=f"player-{number}",
        actor_id=actor_id,
        issue_id=1_000 + number,
        issue_number=number,
    )


def finished_game() -> GameRecord:
    return GameRecord(
        game_id="finished-001",
        board_size=9,
        komi="7.5",
        moves=(passed(1, 101), passed(2, 202)),
    )


def resigned_game() -> GameRecord:
    return GameRecord(
        game_id="resigned-001",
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


class TerminalArchiveTests(unittest.TestCase):
    def test_finish_plan_has_byte_identical_current_and_archive_json(self) -> None:
        record = finished_game()

        plan = build_terminal_archive(record, OWNER)

        expected = serialize_game_state(record, OWNER)
        self.assertEqual(plan.files["game/current.json"], expected)
        self.assertEqual(
            plan.files["game/archive/finished-001.json"],
            expected,
        )

    def test_resignation_plan_contains_current_json_archive_json_and_sgf(self) -> None:
        plan = build_terminal_archive(resigned_game(), OWNER)

        self.assertEqual(
            set(plan.files),
            {
                "game/current.json",
                "game/archive/resigned-001.json",
                "game/archive/resigned-001.sgf",
            },
        )
        self.assertIn(b"RE[W+R]", plan.files["game/archive/resigned-001.sgf"])

    def test_terminal_archive_supports_each_board_size(self) -> None:
        for size in (9, 13, 19):
            with self.subTest(size=size):
                record = GameRecord(
                    game_id=f"finished-{size}",
                    board_size=size,
                    komi="7.5",
                    moves=(passed(1, 101), passed(2, 202)),
                )

                plan = build_terminal_archive(record, OWNER)

                self.assertIn(
                    f"SZ[{size}]".encode(),
                    plan.sgf,
                )
                self.assertIn(
                    f'"board_size": {size}'.encode(),
                    plan.current_json,
                )


class NewGameTests(unittest.TestCase):
    def test_active_game_cannot_be_replaced(self) -> None:
        current = GameRecord(
            game_id="active-001",
            board_size=9,
            komi="7.5",
        )

        with self.assertRaises(ArchiveError) as raised:
            start_new_game(current, "new-001", OWNER, {})

        self.assertEqual(raised.exception.code, ArchiveErrorCode.ACTIVE_GAME)

    def test_archived_game_id_cannot_be_reused(self) -> None:
        current = finished_game()
        archives = build_terminal_archive(current, OWNER).files

        with self.assertRaises(ArchiveError) as raised:
            start_new_game(current, current.game_id, OWNER, archives)

        self.assertEqual(raised.exception.code, ArchiveErrorCode.REUSED_GAME_ID)

    def test_verified_terminal_archive_allows_fresh_revision_zero_game(self) -> None:
        current = finished_game()
        archives = build_terminal_archive(current, OWNER).files

        new_game = start_new_game(current, "new-001", OWNER, archives)

        self.assertEqual(new_game.game_id, "new-001")
        self.assertEqual(new_game.board_size, current.board_size)
        self.assertEqual(new_game.komi, current.komi)
        self.assertEqual(new_game.revision, 0)

    def test_missing_or_changed_terminal_archive_is_rejected(self) -> None:
        current = finished_game()
        complete = build_terminal_archive(current, OWNER).files
        missing = dict(complete)
        del missing["game/archive/finished-001.sgf"]
        changed = dict(complete)
        changed["game/archive/finished-001.json"] += b"\n"

        for archives in (missing, changed):
            with self.subTest(archives=archives):
                with self.assertRaises(ArchiveError) as raised:
                    start_new_game(current, "new-001", OWNER, archives)
                self.assertEqual(
                    raised.exception.code,
                    ArchiveErrorCode.ARCHIVE_MISMATCH,
                )


if __name__ == "__main__":
    unittest.main()
