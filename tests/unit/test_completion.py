from __future__ import annotations

import unittest

from readme_go.coordinates import Point
from readme_go.model import (
    AcceptedCommand,
    CommandSource,
    GameRecord,
    GameStatus,
    Move,
    Pass,
    Resign,
    Stone,
)
from readme_go.state import (
    AcceptedStateTransition,
    InvalidState,
    RejectedStateTransition,
    StateRejectionCode,
    append_command,
    append_owner_resignation,
    replay_game,
)


OWNER = "cnr-cbr"


def issue(
    command: Move | Pass,
    number: int,
    *,
    actor_id: int | None = None,
    login: str | None = None,
) -> AcceptedCommand:
    return AcceptedCommand(
        command=command,
        source=CommandSource.ISSUE,
        actor_login=login or f"player-{number}",
        actor_id=actor_id or 1_000 + number,
        issue_id=2_000 + number,
        issue_number=number,
    )


def owner_resign() -> AcceptedCommand:
    return AcceptedCommand(
        command=Resign(),
        source=CommandSource.OWNER,
        actor_login=OWNER,
    )


def game(*moves: AcceptedCommand, komi: str = "7.5") -> GameRecord:
    return GameRecord(
        game_id="completion-test",
        board_size=9,
        komi=komi,
        moves=moves,
    )


class PassCompletionTests(unittest.TestCase):
    def test_first_pass_is_active_and_gives_turn_to_opponent(self) -> None:
        replayed = replay_game(game(issue(Pass(), 1)))

        self.assertEqual(replayed.status, GameStatus.ACTIVE)
        self.assertEqual(replayed.position.consecutive_passes, 1)
        self.assertEqual(replayed.to_play, Stone.WHITE)

    def test_placement_after_first_pass_resets_pass_count(self) -> None:
        replayed = replay_game(
            game(
                issue(Pass(), 1),
                issue(Move(Point(row=4, column=4)), 2),
            )
        )

        self.assertEqual(replayed.status, GameStatus.ACTIVE)
        self.assertEqual(replayed.position.consecutive_passes, 0)
        self.assertEqual(replayed.to_play, Stone.BLACK)

    def test_second_pass_by_different_actor_finishes_and_scores(self) -> None:
        replayed = replay_game(
            game(
                issue(Pass(), 1, actor_id=101),
                issue(Pass(), 2, actor_id=202),
            )
        )

        self.assertEqual(replayed.status, GameStatus.FINISHED)
        self.assertEqual(replayed.position.consecutive_passes, 2)
        self.assertIsNone(replayed.to_play)
        self.assertEqual(replayed.result.sgf_value, "W+7.5")
        self.assertIsNotNone(replayed.score)

    def test_same_actor_cannot_confirm_their_first_pass(self) -> None:
        current = game(issue(Pass(), 1, actor_id=101))
        proposed = issue(Pass(), 2, actor_id=101)

        result = append_command(current, proposed, OWNER)

        self.assertIsInstance(result, RejectedStateTransition)
        self.assertEqual(
            result.code,
            StateRejectionCode.FINISH_REQUIRES_SECOND_ACTOR,
        )
        self.assertIs(result.record, current)
        self.assertEqual(result.game.revision, 1)

    def test_two_immediate_passes_award_empty_board_to_white_by_komi(self) -> None:
        replayed = replay_game(
            game(
                issue(Pass(), 1, actor_id=101),
                issue(Pass(), 2, actor_id=202),
            )
        )

        self.assertEqual(replayed.score.black_total_half_points, 0)
        self.assertEqual(replayed.score.white_total_half_points, 15)
        self.assertEqual(replayed.result.display_text, "White wins by 7.5 points")

    def test_actor_id_controls_confirmation_when_login_changes(self) -> None:
        current = game(
            issue(Pass(), 1, actor_id=101, login="before-rename")
        )
        proposed = issue(
            Pass(),
            2,
            actor_id=101,
            login="after-rename",
        )

        result = append_command(current, proposed, OWNER)

        self.assertIsInstance(result, RejectedStateTransition)
        self.assertEqual(
            result.code,
            StateRejectionCode.FINISH_REQUIRES_SECOND_ACTOR,
        )


class ResignationTests(unittest.TestCase):
    def test_black_to_play_resignation_awards_white_the_game(self) -> None:
        replayed = replay_game(game(owner_resign()))

        self.assertEqual(replayed.status, GameStatus.RESIGNED)
        self.assertIsNone(replayed.to_play)
        self.assertEqual(replayed.result.winner, Stone.WHITE)
        self.assertEqual(replayed.result.sgf_value, "W+R")

    def test_white_to_play_resignation_awards_black_the_game(self) -> None:
        replayed = replay_game(
            game(
                issue(Move(Point(row=4, column=4)), 1),
                owner_resign(),
            )
        )

        self.assertEqual(replayed.status, GameStatus.RESIGNED)
        self.assertEqual(replayed.result.winner, Stone.BLACK)
        self.assertEqual(replayed.result.sgf_value, "B+R")

    def test_owner_resignation_requires_matching_game_and_color(self) -> None:
        current = game()

        wrong_game = append_owner_resignation(
            current,
            repository_owner=OWNER,
            confirm_game="different",
            confirm_color=Stone.BLACK,
        )
        wrong_color = append_owner_resignation(
            current,
            repository_owner=OWNER,
            confirm_game=current.game_id,
            confirm_color=Stone.WHITE,
        )

        for result in (wrong_game, wrong_color):
            self.assertIsInstance(result, RejectedStateTransition)
            self.assertEqual(
                result.code,
                StateRejectionCode.OWNER_CONFIRMATION_MISMATCH,
            )
            self.assertIs(result.record, current)


class TerminalStateTests(unittest.TestCase):
    def test_every_command_is_rejected_after_scored_finish(self) -> None:
        current = game(
            issue(Pass(), 1, actor_id=101),
            issue(Pass(), 2, actor_id=202),
        )
        commands = (
            issue(Move(Point(row=0, column=0)), 3),
            issue(Pass(), 3),
            owner_resign(),
        )

        for command in commands:
            with self.subTest(command=command):
                result = append_command(current, command, OWNER)
                self.assertIsInstance(result, RejectedStateTransition)
                self.assertEqual(result.code, StateRejectionCode.GAME_OVER)
                self.assertIs(result.record, current)

    def test_every_command_is_rejected_after_resignation(self) -> None:
        current = game(owner_resign())

        for command in (
            issue(Move(Point(row=0, column=0)), 1),
            issue(Pass(), 1),
            owner_resign(),
        ):
            with self.subTest(command=command):
                result = append_command(current, command, OWNER)
                self.assertIsInstance(result, RejectedStateTransition)
                self.assertEqual(result.code, StateRejectionCode.GAME_OVER)

    def test_history_cannot_continue_after_terminal_command(self) -> None:
        after_finish = game(
            issue(Pass(), 1, actor_id=101),
            issue(Pass(), 2, actor_id=202),
            issue(Move(Point(row=0, column=0)), 3),
        )
        after_resign = game(
            owner_resign(),
            issue(Pass(), 1),
        )

        for record in (after_finish, after_resign):
            with self.subTest(record=record):
                with self.assertRaises(InvalidState):
                    replay_game(record)

    def test_legal_append_returns_new_record_and_derived_game(self) -> None:
        current = game()

        result = append_command(
            current,
            issue(Move(Point(row=4, column=4)), 1),
            OWNER,
        )

        self.assertIsInstance(result, AcceptedStateTransition)
        self.assertIsNot(result.record, current)
        self.assertEqual(result.record.revision, 1)
        self.assertEqual(result.game.position.board.at(Point(4, 4)), Stone.BLACK)


if __name__ == "__main__":
    unittest.main()
