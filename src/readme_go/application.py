from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
import os
from pathlib import Path, PurePosixPath
import tempfile
from typing import Mapping

from .archive import build_terminal_archive
from .config import (
    ConfigError,
    ProjectConfig,
    load_project_config,
    validate_game_config,
)
from .coordinates import format_coordinate
from .issue_command import (
    IssueParseCode,
    IssueParseKind,
    parse_issue_event,
)
from .model import (
    AcceptedCommand,
    CommandSource,
    GameStatus,
    Move,
)
from .rendering import (
    InvalidReadmeMarkers,
    render_game_section,
    replace_readme_section,
)
from .state import (
    AcceptedStateTransition,
    InvalidState,
    append_command,
    load_game_state,
    parse_game_state,
    serialize_game_state,
)


class OutcomeKind(str, Enum):
    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"
    IGNORED = "ignored"
    REJECTED = "rejected"
    ERROR = "error"


class ApplicationCode(str, Enum):
    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"
    IGNORED = "ignored"
    OVERSIZED_INPUT = "oversized_input"
    MALFORMED_EVENT = "malformed_event"
    REPOSITORY_MISMATCH = "repository_mismatch"
    UNSUPPORTED_COMMAND_VERSION = "unsupported_command_version"
    MALFORMED_COMMAND = "malformed_command"
    OPERATOR_ONLY_COMMAND = "operator_only_command"
    PAUSED = "paused"
    STALE_GAME = "stale_game"
    STALE_REVISION = "stale_revision"
    FINISH_REQUIRES_SECOND_ACTOR = "finish_requires_second_actor"
    INVALID_COORDINATE = "invalid_coordinate"
    OCCUPIED = "occupied"
    SUICIDE = "suicide"
    SUPERKO = "superko"
    GAME_OVER = "game_over"
    INVALID_STATE = "invalid_state"
    INVALID_README_MARKERS = "invalid_readme_markers"
    RENDER_FAILED = "render_failed"
    TRANSACTION_FAILED = "transaction_failed"


EXIT_CODES = {
    OutcomeKind.ACCEPTED: 0,
    OutcomeKind.DUPLICATE: 0,
    OutcomeKind.IGNORED: 0,
    OutcomeKind.REJECTED: 2,
    OutcomeKind.ERROR: 1,
}


@dataclass(frozen=True, slots=True)
class ApplicationResult:
    outcome: OutcomeKind
    code: ApplicationCode
    details: tuple[tuple[str, str | int], ...] = ()

    @property
    def exit_code(self) -> int:
        return EXIT_CODES[self.outcome]

    def to_document(self) -> dict[str, object]:
        document: dict[str, object] = {
            "outcome": self.outcome.value,
            "code": self.code.value,
        }
        document.update(self.details)
        return document

    def to_json_bytes(self) -> bytes:
        return (
            json.dumps(
                self.to_document(),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        ).encode("utf-8")


@dataclass(frozen=True, slots=True)
class OutputPlan:
    files: Mapping[str, bytes]


class ApplicationError(RuntimeError):
    def __init__(self, code: ApplicationCode) -> None:
        super().__init__(code.value)
        self.code = code


def _result(
    outcome: OutcomeKind,
    code: ApplicationCode,
    **details: str | int,
) -> ApplicationResult:
    return ApplicationResult(
        outcome=outcome,
        code=code,
        details=tuple(sorted(details.items())),
    )


def _parser_result(
    kind: IssueParseKind,
    code: IssueParseCode | None,
) -> ApplicationResult:
    if kind is IssueParseKind.IGNORED:
        return _result(OutcomeKind.IGNORED, ApplicationCode.IGNORED)
    if code is None:
        raise ApplicationError(ApplicationCode.INVALID_STATE)
    return _result(OutcomeKind.REJECTED, ApplicationCode(code.value))


def _contains_issue(record: object, issue_id: int) -> bool:
    moves = getattr(record, "moves", ())
    return any(
        accepted.source is CommandSource.ISSUE
        and accepted.issue_id == issue_id
        for accepted in moves
    )


def _read_readme(root: Path) -> bytes:
    try:
        return (root / "README.md").read_bytes()
    except OSError as error:
        raise ApplicationError(ApplicationCode.RENDER_FAILED) from error


def build_transition_output_plan(
    root: Path,
    transition: AcceptedStateTransition,
    config: ProjectConfig,
) -> OutputPlan:
    repository_owner = config.repository_owner
    state_bytes = serialize_game_state(transition.record, repository_owner)
    verified = parse_game_state(state_bytes, repository_owner)
    if verified != transition.record:
        raise ApplicationError(ApplicationCode.INVALID_STATE)

    try:
        section = render_game_section(transition.game, config)
        readme = replace_readme_section(_read_readme(root), section)
    except InvalidReadmeMarkers as error:
        raise ApplicationError(
            ApplicationCode.INVALID_README_MARKERS
        ) from error
    except ApplicationError:
        raise
    except Exception as error:
        raise ApplicationError(ApplicationCode.RENDER_FAILED) from error

    files: dict[str, bytes] = {
        "game/current.json": state_bytes,
        "README.md": readme,
    }
    if transition.game.status is not GameStatus.ACTIVE:
        terminal = build_terminal_archive(
            transition.record,
            repository_owner,
        )
        files.update(terminal.files)
        archive_root = f"game/archive/{transition.record.game_id}"
        for relative_path in (
            f"{archive_root}.json",
            f"{archive_root}.sgf",
        ):
            if (root / relative_path).exists():
                raise ApplicationError(ApplicationCode.TRANSACTION_FAILED)
    return OutputPlan(files=files)


def _validated_targets(
    root: Path,
    plan: OutputPlan,
    allowed_paths: frozenset[str],
) -> tuple[tuple[str, Path, bytes], ...]:
    if not isinstance(root, Path) or not isinstance(plan, OutputPlan):
        raise ApplicationError(ApplicationCode.TRANSACTION_FAILED)
    root_resolved = root.resolve()
    targets: list[tuple[str, Path, bytes]] = []
    for relative_path, content in plan.files.items():
        if (
            not isinstance(relative_path, str)
            or relative_path not in allowed_paths
            or not isinstance(content, bytes)
        ):
            raise ApplicationError(ApplicationCode.TRANSACTION_FAILED)
        pure = PurePosixPath(relative_path)
        if pure.is_absolute() or ".." in pure.parts or "." in pure.parts:
            raise ApplicationError(ApplicationCode.TRANSACTION_FAILED)
        target = root.joinpath(*pure.parts)
        try:
            target.resolve().relative_to(root_resolved)
        except ValueError as error:
            raise ApplicationError(ApplicationCode.TRANSACTION_FAILED) from error
        targets.append((relative_path, target, content))
    return tuple(sorted(targets))


def write_output_plan(
    root: Path,
    plan: OutputPlan,
    *,
    allowed_paths: frozenset[str],
) -> None:
    targets = _validated_targets(root, plan, allowed_paths)
    originals: dict[Path, bytes | None] = {}
    replaced: list[Path] = []
    try:
        with tempfile.TemporaryDirectory(
            prefix=".readme-go-transaction-",
            dir=root,
        ) as temporary:
            staging = Path(temporary)
            staged: list[tuple[Path, Path]] = []
            for relative_path, target, content in targets:
                source = staging.joinpath(*PurePosixPath(relative_path).parts)
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_bytes(content)
                staged.append((source, target))
                try:
                    originals[target] = target.read_bytes()
                except FileNotFoundError:
                    originals[target] = None

            for source, target in staged:
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(source, target)
                replaced.append(target)
    except (OSError, ApplicationError) as error:
        for target in reversed(replaced):
            original = originals[target]
            try:
                if original is None:
                    target.unlink(missing_ok=True)
                else:
                    target.write_bytes(original)
            except OSError:
                pass
        if isinstance(error, ApplicationError):
            raise
        raise ApplicationError(ApplicationCode.TRANSACTION_FAILED) from error


def process_issue_event(
    root: Path,
    event: object,
    *,
    write: bool = True,
) -> ApplicationResult:
    try:
        config = load_project_config(root / "readme-go.toml")
        parsed_result = parse_issue_event(event, config)
        if parsed_result.kind is not IssueParseKind.PARSED:
            return _parser_result(parsed_result.kind, parsed_result.code)
        parsed = parsed_result.parsed
        if parsed is None:
            raise ApplicationError(ApplicationCode.INVALID_STATE)

        record = load_game_state(
            root / "game" / "current.json",
            config.repository_owner,
        )
        validate_game_config(config, record)

        if _contains_issue(record, parsed.issue_id):
            return _result(
                OutcomeKind.DUPLICATE,
                ApplicationCode.DUPLICATE,
                game_id=record.game_id,
                issue_id=parsed.issue_id,
                revision=record.revision,
            )
        archive_path = (
            root / "game" / "archive" / f"{parsed.game_id}.json"
        )
        if archive_path.exists():
            archived = load_game_state(
                archive_path,
                config.repository_owner,
            )
            if _contains_issue(archived, parsed.issue_id):
                return _result(
                    OutcomeKind.DUPLICATE,
                    ApplicationCode.DUPLICATE,
                    game_id=archived.game_id,
                    issue_id=parsed.issue_id,
                    revision=archived.revision,
                )

        if not config.accepting_moves:
            return _result(OutcomeKind.REJECTED, ApplicationCode.PAUSED)
        if parsed.game_id != record.game_id:
            return _result(
                OutcomeKind.REJECTED,
                ApplicationCode.STALE_GAME,
            )
        if parsed.revision != record.revision:
            return _result(
                OutcomeKind.REJECTED,
                ApplicationCode.STALE_REVISION,
                current_revision=record.revision,
                submitted_revision=parsed.revision,
            )

        accepted = AcceptedCommand(
            command=parsed.command,
            source=CommandSource.ISSUE,
            actor_login=parsed.actor_login,
            actor_id=parsed.actor_id,
            issue_id=parsed.issue_id,
            issue_number=parsed.issue_number,
        )
        transition = append_command(
            record,
            accepted,
            config.repository_owner,
        )
        if not isinstance(transition, AcceptedStateTransition):
            code = ApplicationCode(transition.code.value)
            if (
                code is ApplicationCode.FINISH_REQUIRES_SECOND_ACTOR
                and transition.game.last_action is not None
            ):
                return _result(
                    OutcomeKind.REJECTED,
                    code,
                    first_passer=transition.game.last_action.actor_login,
                )
            return _result(OutcomeKind.REJECTED, code)

        plan = build_transition_output_plan(root, transition, config)
        archive_root = f"game/archive/{transition.record.game_id}"
        allowed_paths = frozenset(
            {
                "README.md",
                "game/current.json",
                f"{archive_root}.json",
                f"{archive_root}.sgf",
            }
        )
        if write:
            write_output_plan(
                root,
                plan,
                allowed_paths=allowed_paths,
            )
        details: dict[str, str | int] = {
            "game_id": transition.record.game_id,
            "old_revision": record.revision,
            "new_revision": transition.record.revision,
            "command": (
                "move"
                if isinstance(parsed.command, Move)
                else "pass"
            ),
        }
        if isinstance(parsed.command, Move):
            details["coordinate"] = format_coordinate(
                parsed.command.point,
                record.board_size,
            )
        return _result(
            OutcomeKind.ACCEPTED,
            ApplicationCode.ACCEPTED,
            **details,
        )
    except InvalidReadmeMarkers:
        return _result(
            OutcomeKind.ERROR,
            ApplicationCode.INVALID_README_MARKERS,
        )
    except (InvalidState, ConfigError):
        return _result(OutcomeKind.ERROR, ApplicationCode.INVALID_STATE)
    except ApplicationError as error:
        return _result(OutcomeKind.ERROR, error.code)
    except Exception:
        return _result(
            OutcomeKind.ERROR,
            ApplicationCode.TRANSACTION_FAILED,
        )
