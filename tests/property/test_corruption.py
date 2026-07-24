from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
import unittest

from readme_go.application import (
    ApplicationCode,
    OutcomeKind,
    process_issue_event,
)
from readme_go.coordinates import Point
from readme_go.model import (
    AcceptedCommand,
    CommandSource,
    GameRecord,
    Move,
)
from readme_go.state import serialize_game_state


OWNER = "cnr-cbr"
REPOSITORY = "cnr-cbr/go-readme-sandbox"


def command_body(
    command: str = "move E4",
    *,
    game: str = "corruption-001",
    revision: str = "1",
) -> str:
    return (
        "<!-- README_GO_COMMAND_V1 -->\n"
        f"command: {command}\n"
        f"game: {game}\n"
        f"revision: {revision}\n"
        "<!-- /README_GO_COMMAND_V1 -->\n\n"
        "Generated command."
    )


def issue_event() -> dict[str, object]:
    return {
        "repository": {"full_name": REPOSITORY},
        "issue": {
            "id": 200,
            "number": 20,
            "title": "[README Go] Move E4",
            "body": command_body(),
            "user": {"id": 200, "login": "mutation-user"},
        },
    }


def valid_record() -> GameRecord:
    return GameRecord(
        game_id="corruption-001",
        board_size=9,
        komi="7.5",
        moves=(
            AcceptedCommand(
                command=Move(Point(row=5, column=3)),
                source=CommandSource.ISSUE,
                actor_login="first",
                actor_id=100,
                issue_id=100,
                issue_number=10,
            ),
        ),
    )


def initialize_project(root: Path, state: bytes) -> None:
    (root / "game" / "archive").mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        "[tool.readme-go]\n"
        f'repository = "{REPOSITORY}"\n'
        'profile_url = "https://github.com/cnr-cbr/go-readme-sandbox"\n'
        "accepting_moves = true\n"
        'asset_version = "v1"\n',
        encoding="utf-8",
    )
    (root / "game" / "current.json").write_bytes(state)
    (root / "README.md").write_bytes(
        b"# Fixture\n"
        b"<!-- README_GO:START -->\n"
        b"old\n"
        b"<!-- README_GO:END -->\n"
    )


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def encoded(document: object) -> bytes:
    return (json.dumps(document) + "\n").encode("utf-8")


def state_mutations() -> dict[str, bytes]:
    canonical = serialize_game_state(valid_record(), OWNER)
    base = json.loads(canonical)
    cases: dict[str, bytes] = {
        "invalid_json": b"{",
        "invalid_utf8": b"\xff",
        "duplicate_top_key": (
            canonical[:-2]
            + b',\n  "schema_version": 1\n}\n'
        ),
    }

    missing = copy.deepcopy(base)
    del missing["game_id"]
    cases["missing_top_field"] = encoded(missing)

    unknown = copy.deepcopy(base)
    unknown["board"] = []
    cases["unknown_top_field"] = encoded(unknown)

    for name, field, value in (
        ("schema_boolean", "schema_version", True),
        ("schema_unknown", "schema_version", 2),
        ("game_traversal", "game_id", "../escape"),
        ("rules_unknown", "ruleset", "other"),
        ("board_size_boolean", "board_size", True),
        ("board_size_unsupported", "board_size", 5),
        ("komi_number", "komi", 7.5),
        ("komi_noncanonical", "komi", "07.5"),
        ("moves_object", "moves", {}),
    ):
        mutated = copy.deepcopy(base)
        mutated[field] = value
        cases[name] = encoded(mutated)

    for name, field, value in (
        ("command_unknown", "command", "dance"),
        ("coordinate_lowercase", "coordinate", "d4"),
        ("source_wrong", "source", "owner"),
        ("login_control", "actor_login", "bad\nlogin"),
        ("actor_id_boolean", "actor_id", True),
        ("issue_id_zero", "issue_id", 0),
        ("issue_number_text", "issue_number", "10"),
    ):
        mutated = copy.deepcopy(base)
        mutated["moves"][0][field] = value
        cases[name] = encoded(mutated)

    missing_move_field = copy.deepcopy(base)
    del missing_move_field["moves"][0]["actor_id"]
    cases["missing_move_field"] = encoded(missing_move_field)

    unknown_move_field = copy.deepcopy(base)
    unknown_move_field["moves"][0]["color"] = "B"
    cases["unknown_move_field"] = encoded(unknown_move_field)

    duplicate_issue = copy.deepcopy(base)
    duplicate = copy.deepcopy(duplicate_issue["moves"][0])
    duplicate["coordinate"] = "E4"
    duplicate_issue["moves"].append(duplicate)
    cases["duplicate_issue_id"] = encoded(duplicate_issue)

    illegal_history = copy.deepcopy(base)
    duplicate = copy.deepcopy(illegal_history["moves"][0])
    duplicate["actor_id"] = 101
    duplicate["issue_id"] = 101
    duplicate["issue_number"] = 11
    illegal_history["moves"].append(duplicate)
    cases["illegal_occupied_history"] = encoded(illegal_history)
    return cases


def event_mutations() -> tuple[
    tuple[str, object, OutcomeKind, ApplicationCode],
    ...,
]:
    unrelated = issue_event()
    unrelated_issue = unrelated["issue"]
    assert isinstance(unrelated_issue, dict)
    unrelated_issue["title"] = "Question"
    unrelated_issue["body"] = "Ordinary issue."

    missing_repository = issue_event()
    del missing_repository["repository"]

    wrong_repository = issue_event()
    wrong_repository["repository"] = {"full_name": "someone/else"}

    duplicate_marker = issue_event()
    duplicate_issue = duplicate_marker["issue"]
    assert isinstance(duplicate_issue, dict)
    duplicate_issue["body"] = command_body().replace(
        "<!-- README_GO_COMMAND_V1 -->",
        "<!-- README_GO_COMMAND_V1 -->\n"
        "<!-- README_GO_COMMAND_V1 -->",
    )

    unknown_version = issue_event()
    unknown_issue = unknown_version["issue"]
    assert isinstance(unknown_issue, dict)
    unknown_issue["body"] = command_body().replace(
        "COMMAND_V1",
        "COMMAND_V99",
    )

    unknown_command = issue_event()
    unknown_command_issue = unknown_command["issue"]
    assert isinstance(unknown_command_issue, dict)
    unknown_command_issue["body"] = command_body("dance E4")

    lowercase = issue_event()
    lowercase_issue = lowercase["issue"]
    assert isinstance(lowercase_issue, dict)
    lowercase_issue["title"] = "[README Go] Move e4"
    lowercase_issue["body"] = command_body("move e4")

    noncanonical_revision = issue_event()
    revision_issue = noncanonical_revision["issue"]
    assert isinstance(revision_issue, dict)
    revision_issue["body"] = command_body(revision="+1")

    control = issue_event()
    control_issue = control["issue"]
    assert isinstance(control_issue, dict)
    control_issue["body"] = command_body() + "\x00"

    oversized = issue_event()
    oversized_issue = oversized["issue"]
    assert isinstance(oversized_issue, dict)
    oversized_issue["body"] = command_body() + "x" * 8192

    mismatched_title = issue_event()
    mismatch_issue = mismatched_title["issue"]
    assert isinstance(mismatch_issue, dict)
    mismatch_issue["title"] = "[README Go] Move A1"

    zero_issue_id = issue_event()
    zero_issue = zero_issue_id["issue"]
    assert isinstance(zero_issue, dict)
    zero_issue["id"] = 0

    malicious_markup = issue_event()
    malicious_issue = malicious_markup["issue"]
    assert isinstance(malicious_issue, dict)
    malicious_issue["body"] = command_body("<script>E4</script>")

    return (
        (
            "unrelated",
            unrelated,
            OutcomeKind.IGNORED,
            ApplicationCode.IGNORED,
        ),
        (
            "event_not_object",
            [],
            OutcomeKind.REJECTED,
            ApplicationCode.MALFORMED_EVENT,
        ),
        (
            "missing_repository",
            missing_repository,
            OutcomeKind.REJECTED,
            ApplicationCode.MALFORMED_EVENT,
        ),
        (
            "wrong_repository",
            wrong_repository,
            OutcomeKind.REJECTED,
            ApplicationCode.REPOSITORY_MISMATCH,
        ),
        (
            "duplicate_marker",
            duplicate_marker,
            OutcomeKind.REJECTED,
            ApplicationCode.MALFORMED_COMMAND,
        ),
        (
            "unknown_version",
            unknown_version,
            OutcomeKind.REJECTED,
            ApplicationCode.UNSUPPORTED_COMMAND_VERSION,
        ),
        (
            "unknown_command",
            unknown_command,
            OutcomeKind.REJECTED,
            ApplicationCode.MALFORMED_COMMAND,
        ),
        (
            "lowercase_coordinate",
            lowercase,
            OutcomeKind.REJECTED,
            ApplicationCode.MALFORMED_COMMAND,
        ),
        (
            "noncanonical_revision",
            noncanonical_revision,
            OutcomeKind.REJECTED,
            ApplicationCode.MALFORMED_COMMAND,
        ),
        (
            "control",
            control,
            OutcomeKind.REJECTED,
            ApplicationCode.MALFORMED_COMMAND,
        ),
        (
            "oversized",
            oversized,
            OutcomeKind.REJECTED,
            ApplicationCode.OVERSIZED_INPUT,
        ),
        (
            "mismatched_title",
            mismatched_title,
            OutcomeKind.REJECTED,
            ApplicationCode.MALFORMED_COMMAND,
        ),
        (
            "zero_issue_id",
            zero_issue_id,
            OutcomeKind.REJECTED,
            ApplicationCode.MALFORMED_EVENT,
        ),
        (
            "malicious_markup",
            malicious_markup,
            OutcomeKind.REJECTED,
            ApplicationCode.MALFORMED_COMMAND,
        ),
    )


class CorruptionTests(unittest.TestCase):
    def test_state_mutations_fail_cleanly_without_partial_output(self) -> None:
        for name, state in state_mutations().items():
            with self.subTest(name=name):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    initialize_project(root, state)
                    before = snapshot(root)

                    result = process_issue_event(root, issue_event())

                    self.assertEqual(result.outcome, OutcomeKind.ERROR)
                    self.assertEqual(
                        result.code,
                        ApplicationCode.INVALID_STATE,
                    )
                    self.assertEqual(result.exit_code, 1)
                    self.assertEqual(snapshot(root), before)

    def test_event_mutations_never_execute_or_echo_input(self) -> None:
        canonical = serialize_game_state(valid_record(), OWNER)
        for name, event, outcome, code in event_mutations():
            with self.subTest(name=name):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    initialize_project(root, canonical)
                    before = snapshot(root)

                    result = process_issue_event(root, event)

                    self.assertEqual(result.outcome, outcome)
                    self.assertEqual(result.code, code)
                    self.assertNotIn(
                        b"<script>",
                        result.to_json_bytes(),
                    )
                    self.assertEqual(snapshot(root), before)


if __name__ == "__main__":
    unittest.main()
