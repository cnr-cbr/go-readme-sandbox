from __future__ import annotations

import unittest

from readme_go.config import ProjectConfig
from readme_go.coordinates import Point
from readme_go.issue_command import (
    IssueParseCode,
    IssueParseKind,
    parse_issue_event,
)
from readme_go.model import Move, Pass


CONFIG = ProjectConfig(
    schema_version=1,
    repository="cnr-cbr/go-readme-sandbox",
    board_size=9,
    komi="7.5",
    ruleset="readme-go-area-psk-v1",
    accepting_moves=True,
)


def body(command: str, game: str = "sandbox-001", revision: str = "17") -> str:
    return (
        "<!-- README_GO_COMMAND_V1 -->\n"
        f"command: {command}\n"
        f"game: {game}\n"
        f"revision: {revision}\n"
        "<!-- /README_GO_COMMAND_V1 -->\n\n"
        "Untrusted explanatory text outside the command block."
    )


def event(
    command: str = "move D4",
    *,
    title: str | None = None,
    issue_body: str | None = None,
    repository: str = CONFIG.repository,
    issue_id: object = 123_456,
    issue_number: object = 17,
    actor_id: object = 987_654,
    actor_login: object = "octocat",
) -> dict[str, object]:
    expected_title = (
        "[README Go] Pass"
        if command == "pass"
        else f"[README Go] Move {command.removeprefix('move ')}"
    )
    return {
        "repository": {"full_name": repository},
        "issue": {
            "id": issue_id,
            "number": issue_number,
            "title": title if title is not None else expected_title,
            "body": issue_body if issue_body is not None else body(command),
            "user": {
                "id": actor_id,
                "login": actor_login,
            },
        },
    }


class IssueCommandParsingTests(unittest.TestCase):
    def test_valid_move_issue_parses_canonical_command_and_metadata(self) -> None:
        result = parse_issue_event(event(), CONFIG)

        self.assertEqual(result.kind, IssueParseKind.PARSED)
        self.assertIsInstance(result.parsed.command, Move)
        self.assertEqual(result.parsed.command.point, Point(row=5, column=3))
        self.assertEqual(result.parsed.game_id, "sandbox-001")
        self.assertEqual(result.parsed.revision, 17)
        self.assertEqual(result.parsed.issue_id, 123_456)
        self.assertEqual(result.parsed.actor_id, 987_654)

    def test_valid_pass_issue_parses_pass(self) -> None:
        result = parse_issue_event(event("pass"), CONFIG)

        self.assertEqual(result.kind, IssueParseKind.PARSED)
        self.assertIsInstance(result.parsed.command, Pass)

    def test_move_coordinates_use_configured_board_size(self) -> None:
        for size, coordinate, point in (
            (9, "J9", Point(0, 8)),
            (13, "N13", Point(0, 12)),
            (19, "T19", Point(0, 18)),
        ):
            with self.subTest(size=size):
                config = ProjectConfig(
                    schema_version=1,
                    repository=CONFIG.repository,
                    board_size=size,
                    komi=CONFIG.komi,
                    ruleset=CONFIG.ruleset,
                    accepting_moves=True,
                )
                result = parse_issue_event(
                    event(f"move {coordinate}"),
                    config,
                )

                self.assertEqual(result.kind, IssueParseKind.PARSED)
                self.assertEqual(result.parsed.command.point, point)

    def test_marked_resignation_is_operator_only(self) -> None:
        result = parse_issue_event(
            event(
                "resign",
                title="[README Go] Resign",
            ),
            CONFIG,
        )

        self.assertEqual(result.kind, IssueParseKind.REJECTED)
        self.assertEqual(result.code, IssueParseCode.OPERATOR_ONLY_COMMAND)
        self.assertIsNone(result.parsed)

    def test_unmarked_issue_is_ignored(self) -> None:
        document = event(
            issue_body="Ordinary repository question.",
            title="Question",
        )
        issue = document["issue"]
        assert isinstance(issue, dict)
        del issue["user"]

        result = parse_issue_event(document, CONFIG)

        self.assertEqual(result.kind, IssueParseKind.IGNORED)
        self.assertIsNone(result.code)
        self.assertIsNone(result.parsed)

    def test_incorrect_title_is_malformed(self) -> None:
        result = parse_issue_event(event(title="[README Go] Move E5"), CONFIG)

        self.assertEqual(result.kind, IssueParseKind.REJECTED)
        self.assertEqual(result.code, IssueParseCode.MALFORMED_COMMAND)

    def test_missing_duplicate_reversed_and_unknown_version_markers(self) -> None:
        start = "<!-- README_GO_COMMAND_V1 -->"
        end = "<!-- /README_GO_COMMAND_V1 -->"
        cases = (
            body("move D4").replace(end, ""),
            body("move D4").replace(start, f"{start}\n{start}"),
            f"{end}\ncommand: move D4\n{start}",
        )

        for issue_body in cases:
            with self.subTest(issue_body=issue_body):
                result = parse_issue_event(
                    event(issue_body=issue_body),
                    CONFIG,
                )
                self.assertEqual(result.kind, IssueParseKind.REJECTED)
                self.assertEqual(result.code, IssueParseCode.MALFORMED_COMMAND)

        unknown = parse_issue_event(
            event(
                issue_body=body("move D4")
                .replace("COMMAND_V1", "COMMAND_V2"),
            ),
            CONFIG,
        )
        self.assertEqual(unknown.kind, IssueParseKind.REJECTED)
        self.assertEqual(
            unknown.code,
            IssueParseCode.UNSUPPORTED_COMMAND_VERSION,
        )

    def test_unknown_key_duplicate_key_and_extra_block_line_are_malformed(
        self,
    ) -> None:
        cases = (
            body("move D4").replace("game:", "match:"),
            body("move D4").replace(
                "game: sandbox-001",
                "game: sandbox-001\ngame: sandbox-001",
            ),
            body("move D4").replace(
                "revision: 17",
                "revision: 17\nextra: value",
            ),
            body("dance D4"),
        )

        for issue_body in cases:
            with self.subTest(issue_body=issue_body):
                result = parse_issue_event(
                    event(issue_body=issue_body),
                    CONFIG,
                )
                self.assertEqual(result.kind, IssueParseKind.REJECTED)
                self.assertEqual(result.code, IssueParseCode.MALFORMED_COMMAND)

    def test_lowercase_coordinate_is_noncanonical(self) -> None:
        result = parse_issue_event(
            event(
                "move d4",
                title="[README Go] Move d4",
            ),
            CONFIG,
        )

        self.assertEqual(result.kind, IssueParseKind.REJECTED)
        self.assertEqual(result.code, IssueParseCode.MALFORMED_COMMAND)

    def test_crlf_generated_body_is_normalized(self) -> None:
        crlf = body("move D4").replace("\n", "\r\n")

        result = parse_issue_event(event(issue_body=crlf), CONFIG)

        self.assertEqual(result.kind, IssueParseKind.PARSED)
        self.assertIsInstance(result.parsed.command, Move)

    def test_controls_or_malicious_authoritative_markup_are_rejected(self) -> None:
        cases = (
            body("move D4").replace("move D4", "move D4\x00"),
            body("move D4").replace("move D4", "<script>move D4</script>"),
            body("move D4").replace("\n", "\r", 1),
            body("move D4") + "\ud800",
        )

        for issue_body in cases:
            with self.subTest(issue_body=repr(issue_body)):
                result = parse_issue_event(
                    event(issue_body=issue_body),
                    CONFIG,
                )
                self.assertEqual(result.kind, IssueParseKind.REJECTED)
                self.assertEqual(result.code, IssueParseCode.MALFORMED_COMMAND)
                self.assertIsNone(result.parsed)

    def test_oversized_marked_title_or_body_is_rejected_first(self) -> None:
        oversized_with_missing_metadata = event(title="x" * 257)
        issue = oversized_with_missing_metadata["issue"]
        assert isinstance(issue, dict)
        del issue["id"]
        cases = (
            oversized_with_missing_metadata,
            event(issue_body=body("move D4") + "x" * 8192),
        )

        for document in cases:
            with self.subTest(document=document):
                result = parse_issue_event(document, CONFIG)
                self.assertEqual(result.kind, IssueParseKind.REJECTED)
                self.assertEqual(result.code, IssueParseCode.OVERSIZED_INPUT)

    def test_missing_or_invalid_trusted_event_metadata_is_malformed(self) -> None:
        cases: list[dict[str, object]] = []
        for path in (
            ("issue", "id"),
            ("issue", "number"),
            ("issue", "user", "id"),
            ("issue", "user", "login"),
            ("repository", "full_name"),
        ):
            document = event()
            target: dict[str, object] = document
            for key in path[:-1]:
                nested = target[key]
                assert isinstance(nested, dict)
                target = nested
            del target[path[-1]]
            cases.append(document)
        cases.extend(
            [
                event(issue_id=0),
                event(issue_number=True),
                event(actor_id=-1),
            ]
        )

        for document in cases:
            with self.subTest(document=document):
                result = parse_issue_event(document, CONFIG)
                self.assertEqual(result.kind, IssueParseKind.REJECTED)
                self.assertEqual(result.code, IssueParseCode.MALFORMED_EVENT)

    def test_repository_mismatch_has_distinct_rejection(self) -> None:
        result = parse_issue_event(
            event(repository="someone/else"),
            CONFIG,
        )

        self.assertEqual(result.kind, IssueParseKind.REJECTED)
        self.assertEqual(result.code, IssueParseCode.REPOSITORY_MISMATCH)

    def test_actor_login_controls_or_length_are_malformed_event(self) -> None:
        for login in ("line\nbreak", "x" * 101, "\x00"):
            with self.subTest(login=repr(login)):
                result = parse_issue_event(
                    event(actor_login=login),
                    CONFIG,
                )
                self.assertEqual(result.kind, IssueParseKind.REJECTED)
                self.assertEqual(result.code, IssueParseCode.MALFORMED_EVENT)


if __name__ == "__main__":
    unittest.main()
