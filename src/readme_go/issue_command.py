from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re
import unicodedata

from .config import ProjectConfig
from .coordinates import CoordinateError, parse_coordinate
from .model import Command, GAME_ID_PATTERN, Move, Pass


START_MARKER = "<!-- README_GO_COMMAND_V1 -->"
END_MARKER = "<!-- /README_GO_COMMAND_V1 -->"
MARKER_PATTERN = re.compile(
    r"^<!-- /?README_GO_COMMAND_V(?P<version>[0-9]+) -->$",
    re.MULTILINE,
)
REVISION_PATTERN = re.compile(r"(?:0|[1-9][0-9]*)\Z")
MAX_TITLE_LENGTH = 256
MAX_BODY_BYTES = 8 * 1024


class IssueParseKind(str, Enum):
    PARSED = "parsed"
    IGNORED = "ignored"
    REJECTED = "rejected"


class IssueParseCode(str, Enum):
    OVERSIZED_INPUT = "oversized_input"
    MALFORMED_EVENT = "malformed_event"
    REPOSITORY_MISMATCH = "repository_mismatch"
    UNSUPPORTED_COMMAND_VERSION = "unsupported_command_version"
    MALFORMED_COMMAND = "malformed_command"
    OPERATOR_ONLY_COMMAND = "operator_only_command"


@dataclass(frozen=True, slots=True)
class ParsedIssueCommand:
    command: Command
    game_id: str
    revision: int
    issue_id: int
    issue_number: int
    actor_id: int
    actor_login: str
    repository: str


@dataclass(frozen=True, slots=True)
class IssueParseResult:
    kind: IssueParseKind
    parsed: ParsedIssueCommand | None = None
    code: IssueParseCode | None = None


def _rejected(code: IssueParseCode) -> IssueParseResult:
    return IssueParseResult(kind=IssueParseKind.REJECTED, code=code)


def _positive_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _valid_actor_login(value: object) -> bool:
    if not isinstance(value, str) or not 1 <= len(value) <= 100:
        return False
    return all(
        not 0xD800 <= ord(character) <= 0xDFFF
        and unicodedata.category(character) != "Cc"
        for character in value
    )


def _contains_disallowed_control(value: str, *, allow_newline: bool) -> bool:
    for character in value:
        if allow_newline and character == "\n":
            continue
        if unicodedata.category(character) == "Cc":
            return True
    return False


def _trusted_metadata(
    event: object,
) -> tuple[str, int, int, int, str, str, str] | None:
    if not isinstance(event, dict):
        return None
    repository = event.get("repository")
    issue = event.get("issue")
    if not isinstance(repository, dict) or not isinstance(issue, dict):
        return None
    user = issue.get("user")
    if not isinstance(user, dict):
        return None

    repository_name = repository.get("full_name")
    issue_id = issue.get("id")
    issue_number = issue.get("number")
    actor_id = user.get("id")
    actor_login = user.get("login")
    title = issue.get("title")
    body = issue.get("body")
    if (
        not isinstance(repository_name, str)
        or not _positive_integer(issue_id)
        or not _positive_integer(issue_number)
        or not _positive_integer(actor_id)
        or not _valid_actor_login(actor_login)
        or not isinstance(title, str)
        or not isinstance(body, str)
    ):
        return None
    return (
        repository_name,
        issue_id,
        issue_number,
        actor_id,
        actor_login,
        title,
        body,
    )


def parse_issue_event(
    event: object,
    config: ProjectConfig,
) -> IssueParseResult:
    if not isinstance(event, dict):
        return _rejected(IssueParseCode.MALFORMED_EVENT)
    issue = event.get("issue")
    if not isinstance(issue, dict):
        return _rejected(IssueParseCode.MALFORMED_EVENT)
    title = issue.get("title")
    body = issue.get("body")
    if not isinstance(title, str) or not isinstance(body, str):
        return _rejected(IssueParseCode.MALFORMED_EVENT)

    has_command_marker = "README_GO_COMMAND" in body
    if not has_command_marker:
        return IssueParseResult(kind=IssueParseKind.IGNORED)
    try:
        body_size = len(body.encode("utf-8"))
    except UnicodeEncodeError:
        return _rejected(IssueParseCode.MALFORMED_COMMAND)
    if len(title) > MAX_TITLE_LENGTH or body_size > MAX_BODY_BYTES:
        return _rejected(IssueParseCode.OVERSIZED_INPUT)

    metadata = _trusted_metadata(event)
    if metadata is None:
        return _rejected(IssueParseCode.MALFORMED_EVENT)
    (
        repository,
        issue_id,
        issue_number,
        actor_id,
        actor_login,
        title,
        body,
    ) = metadata

    if repository != config.repository:
        return _rejected(IssueParseCode.REPOSITORY_MISMATCH)

    normalized = body.replace("\r\n", "\n")
    if (
        _contains_disallowed_control(title, allow_newline=False)
        or _contains_disallowed_control(normalized, allow_newline=True)
    ):
        return _rejected(IssueParseCode.MALFORMED_COMMAND)

    markers = tuple(MARKER_PATTERN.finditer(normalized))
    if any(match.group("version") != "1" for match in markers):
        return _rejected(IssueParseCode.UNSUPPORTED_COMMAND_VERSION)
    if (
        normalized.count(START_MARKER) != 1
        or normalized.count(END_MARKER) != 1
    ):
        return _rejected(IssueParseCode.MALFORMED_COMMAND)
    start = normalized.find(START_MARKER)
    end = normalized.find(END_MARKER)
    if start > end:
        return _rejected(IssueParseCode.MALFORMED_COMMAND)

    block_start = start + len(START_MARKER)
    block = normalized[block_start:end]
    if not block.startswith("\n") or not block.endswith("\n"):
        return _rejected(IssueParseCode.MALFORMED_COMMAND)
    lines = block[1:-1].split("\n")
    if (
        len(lines) != 3
        or not lines[0].startswith("command: ")
        or not lines[1].startswith("game: ")
        or not lines[2].startswith("revision: ")
    ):
        return _rejected(IssueParseCode.MALFORMED_COMMAND)

    command_text = lines[0].removeprefix("command: ")
    game_id = lines[1].removeprefix("game: ")
    revision_text = lines[2].removeprefix("revision: ")
    if (
        GAME_ID_PATTERN.fullmatch(game_id) is None
        or REVISION_PATTERN.fullmatch(revision_text) is None
    ):
        return _rejected(IssueParseCode.MALFORMED_COMMAND)

    if command_text == "resign":
        return _rejected(IssueParseCode.OPERATOR_ONLY_COMMAND)
    if command_text == "pass":
        command: Command = Pass()
        expected_title = "[README Go] Pass"
    elif command_text.startswith("move "):
        coordinate = command_text.removeprefix("move ")
        try:
            command = Move(
                parse_coordinate(coordinate, config.board_size)
            )
        except CoordinateError:
            return _rejected(IssueParseCode.MALFORMED_COMMAND)
        expected_title = f"[README Go] Move {coordinate}"
    else:
        return _rejected(IssueParseCode.MALFORMED_COMMAND)

    if title != expected_title:
        return _rejected(IssueParseCode.MALFORMED_COMMAND)

    return IssueParseResult(
        kind=IssueParseKind.PARSED,
        parsed=ParsedIssueCommand(
            command=command,
            game_id=game_id,
            revision=int(revision_text),
            issue_id=issue_id,
            issue_number=issue_number,
            actor_id=actor_id,
            actor_login=actor_login,
            repository=repository,
        ),
    )
