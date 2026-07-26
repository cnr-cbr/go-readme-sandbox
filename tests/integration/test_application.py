from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from readme_go.application import (
    ApplicationCode,
    ApplicationError,
    OutcomeKind,
    OutputPlan,
    process_issue_event,
    write_output_plan,
)
from readme_go.config import ProjectConfig
from readme_go.model import (
    AcceptedCommand,
    CommandSource,
    GameRecord,
    Pass,
)
from readme_go.state import serialize_game_state


CONFIG = ProjectConfig(
    schema_version=1,
    repository="cnr-cbr/go-readme-sandbox",
    board_size=9,
    komi="7.5",
    ruleset="readme-go-area-psk-v1",
    accepting_moves=True,
)


def issue_event(
    command: str = "move D4",
    *,
    game: str = "sandbox-001",
    revision: int = 0,
    issue_id: int = 123_456,
    issue_number: int = 17,
    actor_id: int = 987_654,
    actor_login: str = "octocat",
) -> dict[str, object]:
    title = (
        "[README Go] Pass"
        if command == "pass"
        else f"[README Go] Move {command.removeprefix('move ')}"
    )
    body = (
        "<!-- README_GO_COMMAND_V1 -->\n"
        f"command: {command}\n"
        f"game: {game}\n"
        f"revision: {revision}\n"
        "<!-- /README_GO_COMMAND_V1 -->\n\n"
        "Submit this generated command unchanged."
    )
    return {
        "repository": {"full_name": CONFIG.repository},
        "issue": {
            "id": issue_id,
            "number": issue_number,
            "title": title,
            "body": body,
            "user": {"id": actor_id, "login": actor_login},
        },
    }


class ApplicationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self._write_project(GameRecord("sandbox-001", 9, "7.5"))

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _write_project(
        self,
        record: GameRecord,
        *,
        accepting_moves: bool = True,
    ) -> None:
        (self.root / "game" / "archive").mkdir(
            parents=True,
            exist_ok=True,
        )
        (self.root / "readme-go.toml").write_text(
            "schema_version = 1\n"
            f'repository = "{CONFIG.repository}"\n'
            f"board_size = {record.board_size}\n"
            f'komi = "{record.komi}"\n'
            f'ruleset = "{record.ruleset}"\n'
            f"accepting_moves = {str(accepting_moves).lower()}\n",
            encoding="utf-8",
        )
        (self.root / "game" / "current.json").write_bytes(
            serialize_game_state(record, CONFIG.repository_owner)
        )
        (self.root / "README.md").write_bytes(
            b"# Profile\n\n"
            b"before\n"
            b"<!-- README_GO:START -->\n"
            b"old generated content\n"
            b"<!-- README_GO:END -->\n"
            b"after\n"
        )

    def _snapshot(self) -> dict[str, bytes]:
        return {
            str(path.relative_to(self.root)): path.read_bytes()
            for path in sorted(self.root.rglob("*"))
            if path.is_file()
        }

    def test_valid_move_advances_state_and_readme_together(self) -> None:
        before_readme = (self.root / "README.md").read_bytes()

        result = process_issue_event(self.root, issue_event())

        self.assertEqual(result.outcome, OutcomeKind.ACCEPTED)
        self.assertEqual(result.code, ApplicationCode.ACCEPTED)
        self.assertEqual(result.exit_code, 0)
        state = json.loads(
            (self.root / "game" / "current.json").read_text("utf-8")
        )
        self.assertEqual(state["moves"][0]["coordinate"], "D4")
        readme = (self.root / "README.md").read_bytes()
        self.assertNotEqual(readme, before_readme)
        self.assertIn(b"White to play", readme)
        self.assertIn(b"@octocat played D4", readme)

    def test_valid_move_processes_all_supported_board_sizes(self) -> None:
        for size, coordinate in ((9, "J9"), (13, "N13"), (19, "T19")):
            with self.subTest(size=size):
                self._write_project(
                    GameRecord("sandbox-001", size, "7.5")
                )
                result = process_issue_event(
                    self.root,
                    issue_event(f"move {coordinate}"),
                )

                self.assertEqual(result.outcome, OutcomeKind.ACCEPTED)
                state = json.loads(
                    (
                        self.root / "game" / "current.json"
                    ).read_text("utf-8")
                )
                self.assertEqual(
                    state["moves"][0]["coordinate"],
                    coordinate,
                )
                readme = (self.root / "README.md").read_bytes()
                cell_size = 30 if size == 9 else 24
                self.assertIn(
                    f'width="{cell_size}"'.encode(),
                    readme,
                )
                self.assertEqual(readme.count(b"<br>"), size)

    def test_state_settings_must_match_configuration(self) -> None:
        self._write_project(GameRecord("sandbox-001", 13, "7.5"))
        config_path = self.root / "readme-go.toml"
        config_path.write_text(
            config_path.read_text(encoding="utf-8").replace(
                "board_size = 13",
                "board_size = 19",
            ),
            encoding="utf-8",
        )
        before = self._snapshot()

        result = process_issue_event(
            self.root,
            issue_event("move T19"),
        )

        self.assertEqual(result.outcome, OutcomeKind.ERROR)
        self.assertEqual(result.code, ApplicationCode.INVALID_STATE)
        self.assertEqual(self._snapshot(), before)

    def test_stale_game_and_revision_are_rejected_without_writes(self) -> None:
        for event, code in (
            (
                issue_event(game="old-game"),
                ApplicationCode.STALE_GAME,
            ),
            (
                issue_event(revision=1),
                ApplicationCode.STALE_REVISION,
            ),
        ):
            with self.subTest(code=code):
                before = self._snapshot()
                result = process_issue_event(self.root, event)
                self.assertEqual(result.outcome, OutcomeKind.REJECTED)
                self.assertEqual(result.code, code)
                self.assertEqual(result.exit_code, 2)
                self.assertEqual(self._snapshot(), before)

    def test_illegal_current_move_reports_exact_rule_without_writes(self) -> None:
        accepted = process_issue_event(self.root, issue_event())
        self.assertEqual(accepted.outcome, OutcomeKind.ACCEPTED)
        before = self._snapshot()

        result = process_issue_event(
            self.root,
            issue_event(
                game="sandbox-001",
                revision=1,
                issue_id=123_457,
                issue_number=18,
                actor_id=987_655,
            ),
        )

        self.assertEqual(result.outcome, OutcomeKind.REJECTED)
        self.assertEqual(result.code, ApplicationCode.OCCUPIED)
        self.assertEqual(self._snapshot(), before)

    def test_duplicate_current_issue_is_noop_before_other_validation(self) -> None:
        event = issue_event()
        process_issue_event(self.root, event)
        before = self._snapshot()

        result = process_issue_event(self.root, event)

        self.assertEqual(result.outcome, OutcomeKind.DUPLICATE)
        self.assertEqual(result.code, ApplicationCode.DUPLICATE)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(self._snapshot(), before)

    def test_duplicate_archived_issue_is_found_before_stale_game(self) -> None:
        old = GameRecord(
            "sandbox-001",
            9,
            "7.5",
            moves=(
                AcceptedCommand(
                    command=Pass(),
                    source=CommandSource.ISSUE,
                    actor_login="octocat",
                    actor_id=987_654,
                    issue_id=123_456,
                    issue_number=17,
                ),
            ),
        )
        (self.root / "game" / "archive" / "sandbox-001.json").write_bytes(
            serialize_game_state(old, CONFIG.repository_owner)
        )
        self._write_project(GameRecord("sandbox-002", 9, "7.5"))
        before = self._snapshot()

        result = process_issue_event(
            self.root,
            issue_event(game="sandbox-001", revision=0),
        )

        self.assertEqual(result.outcome, OutcomeKind.DUPLICATE)
        self.assertEqual(self._snapshot(), before)

    def test_checked_in_pause_rejects_without_writes(self) -> None:
        self._write_project(
            GameRecord("sandbox-001", 9, "7.5"),
            accepting_moves=False,
        )
        before = self._snapshot()

        result = process_issue_event(self.root, issue_event())

        self.assertEqual(result.outcome, OutcomeKind.REJECTED)
        self.assertEqual(result.code, ApplicationCode.PAUSED)
        self.assertEqual(self._snapshot(), before)

    def test_render_failure_leaves_all_files_unchanged(self) -> None:
        before = self._snapshot()

        with mock.patch(
            "readme_go.application.render_game_section",
            side_effect=RuntimeError("untrusted details must not leak"),
        ):
            result = process_issue_event(self.root, issue_event())

        self.assertEqual(result.outcome, OutcomeKind.ERROR)
        self.assertEqual(result.code, ApplicationCode.RENDER_FAILED)
        self.assertEqual(result.exit_code, 1)
        self.assertNotIn(
            b"untrusted details",
            result.to_json_bytes(),
        )
        self.assertEqual(self._snapshot(), before)

    def test_invalid_staged_state_leaves_all_files_unchanged(self) -> None:
        before = self._snapshot()

        with mock.patch(
            "readme_go.application.serialize_game_state",
            return_value=b'{"corrupt":true}\n',
        ):
            result = process_issue_event(self.root, issue_event())

        self.assertEqual(result.outcome, OutcomeKind.ERROR)
        self.assertEqual(result.code, ApplicationCode.INVALID_STATE)
        self.assertEqual(self._snapshot(), before)

    def test_planned_path_cannot_escape_root_or_allowlist(self) -> None:
        outside = self.root.parent / "readme-go-escape-test"
        before = self._snapshot()
        plan = OutputPlan(files={"../readme-go-escape-test": b"bad"})

        with self.assertRaises(ApplicationError):
            write_output_plan(
                self.root,
                plan,
                allowed_paths=frozenset({"README.md"}),
            )

        self.assertFalse(outside.exists())
        self.assertEqual(self._snapshot(), before)

    def test_second_pass_updates_current_readme_json_archive_and_sgf(self) -> None:
        first = GameRecord(
            "sandbox-001",
            9,
            "7.5",
            moves=(
                AcceptedCommand(
                    command=Pass(),
                    source=CommandSource.ISSUE,
                    actor_login="first",
                    actor_id=1,
                    issue_id=10,
                    issue_number=10,
                ),
            ),
        )
        self._write_project(first)

        result = process_issue_event(
            self.root,
            issue_event(
                "pass",
                revision=1,
                issue_id=11,
                issue_number=11,
                actor_id=2,
                actor_login="second",
            ),
        )

        self.assertEqual(result.outcome, OutcomeKind.ACCEPTED)
        current = (self.root / "game" / "current.json").read_bytes()
        archived = (
            self.root / "game" / "archive" / "sandbox-001.json"
        ).read_bytes()
        self.assertEqual(current, archived)
        self.assertTrue(
            (self.root / "game" / "archive" / "sandbox-001.sgf").is_file()
        )
        self.assertIn(
            b"README Go \xe2\x80\x94 finished",
            (self.root / "README.md").read_bytes(),
        )

    def test_same_actor_second_pass_is_rejected_without_writes(self) -> None:
        first = GameRecord(
            "sandbox-001",
            9,
            "7.5",
            moves=(
                AcceptedCommand(
                    command=Pass(),
                    source=CommandSource.ISSUE,
                    actor_login="first-name",
                    actor_id=1,
                    issue_id=10,
                    issue_number=10,
                ),
            ),
        )
        self._write_project(first)
        before = self._snapshot()

        result = process_issue_event(
            self.root,
            issue_event(
                "pass",
                revision=1,
                issue_id=11,
                issue_number=11,
                actor_id=1,
                actor_login="changed-name",
            ),
        )

        self.assertEqual(result.outcome, OutcomeKind.REJECTED)
        self.assertEqual(
            result.code,
            ApplicationCode.FINISH_REQUIRES_SECOND_ACTOR,
        )
        self.assertEqual(self._snapshot(), before)

    def test_ignored_and_parser_rejections_have_stable_exit_semantics(self) -> None:
        ignored = issue_event()
        issue = ignored["issue"]
        assert isinstance(issue, dict)
        issue["title"] = "Question"
        issue["body"] = "No command here."

        ignored_result = process_issue_event(self.root, ignored)
        rejected_result = process_issue_event(
            self.root,
            issue_event(revision=-1),
        )

        self.assertEqual(ignored_result.outcome, OutcomeKind.IGNORED)
        self.assertEqual(ignored_result.exit_code, 0)
        self.assertEqual(rejected_result.outcome, OutcomeKind.REJECTED)
        self.assertEqual(rejected_result.exit_code, 2)


if __name__ == "__main__":
    unittest.main()
