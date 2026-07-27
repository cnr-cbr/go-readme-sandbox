from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Callable, Mapping

from .application import OutcomeKind, process_issue_event
from .assets import expected_assets
from .board_spec import board_spec
from .github_api import GitHubApiError, GitHubClient
from .model import GAME_ID_PATTERN, Stone
from .operations import (
    ASSET_ROOT,
    CONFIG_PATH,
    README_PATH,
    STATE_PATH,
    Installation,
    OperationError,
    initialize_installation,
    new_game,
    resign_game,
    set_accepting_moves,
    validate_installation,
)


SUPPORTED_OPERATIONS = frozenset(
    {
        "play",
        "initialize",
        "validate",
        "pause",
        "resume",
        "resign",
        "new-game",
    }
)
MAX_EVENT_BYTES = 2 * 1024 * 1024
BRANCH_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,254}\Z")
BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"


class ActionError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class GitCommandError(ActionError):
    pass


class GitPushError(GitCommandError):
    pass


@dataclass(frozen=True, slots=True)
class ActionInputs:
    workspace: Path
    event_path: Path | None
    output_path: Path | None
    repository: str
    api_url: str
    token: str
    operation: str
    game_id: str = ""
    board_size: int | None = None
    komi: str = ""
    confirm_color: str = ""

    @classmethod
    def from_environment(
        cls,
        environment: Mapping[str, str],
    ) -> ActionInputs:
        if environment.get("GITHUB_ACTIONS") != "true":
            raise ActionError("github_actions_required")
        workspace_text = environment.get("GITHUB_WORKSPACE", "")
        repository = environment.get("GITHUB_REPOSITORY", "")
        token = environment.get("README_GO_GITHUB_TOKEN", "")
        operation = environment.get("README_GO_OPERATION", "")
        event_text = environment.get("GITHUB_EVENT_PATH", "")
        output_text = environment.get("GITHUB_OUTPUT", "")
        board_text = environment.get("README_GO_BOARD_SIZE", "")
        if (
            not workspace_text
            or not repository
            or not token
            or not output_text
        ):
            raise ActionError("missing_action_environment")
        if operation not in SUPPORTED_OPERATIONS:
            raise ActionError("unsupported_operation")
        if operation == "play" and not event_text:
            raise ActionError("missing_event_path")
        if board_text:
            try:
                board_size = int(board_text)
            except ValueError as error:
                raise ActionError("invalid_board_size") from error
            if board_size not in (9, 13, 19):
                raise ActionError("invalid_board_size")
        else:
            board_size = None
        return cls(
            workspace=Path(workspace_text),
            event_path=Path(event_text) if event_text else None,
            output_path=Path(output_text) if output_text else None,
            repository=repository,
            api_url=environment.get(
                "GITHUB_API_URL",
                "https://api.github.com",
            ),
            token=token,
            operation=operation,
            game_id=environment.get("README_GO_GAME_ID", ""),
            board_size=board_size,
            komi=environment.get("README_GO_KOMI", ""),
            confirm_color=environment.get(
                "README_GO_CONFIRM_COLOR",
                "",
            ),
        )


@dataclass(frozen=True, slots=True)
class ActionResult:
    outcome: str
    code: str
    revision: int | None = None
    commit_sha: str = ""

    @property
    def exit_code(self) -> int:
        return 1 if self.outcome == "error" else 0

    def outputs(self) -> dict[str, str]:
        return {
            "outcome": self.outcome,
            "code": self.code,
            "revision": (
                "" if self.revision is None else str(self.revision)
            ),
            "commit-sha": self.commit_sha,
        }


@dataclass(frozen=True, slots=True)
class IssueIdentity:
    issue_id: int
    issue_number: int


@dataclass(frozen=True, slots=True)
class Transition:
    result: ActionResult
    allowed_paths: frozenset[str]
    required_paths: frozenset[str]
    commit_message: str


RunCommand = Callable[..., subprocess.CompletedProcess[str]]


class GitRepository:
    def __init__(
        self,
        root: Path,
        *,
        runner: RunCommand = subprocess.run,
    ) -> None:
        if not root.is_dir():
            raise GitCommandError("invalid_workspace")
        self.root = root
        self._runner = runner

    def _run(self, *arguments: str) -> str:
        try:
            completed = self._runner(
                ["git", *arguments],
                cwd=self.root,
                check=False,
                capture_output=True,
                text=True,
            )
        except OSError as error:
            raise GitCommandError("git_command_failed") from error
        if completed.returncode != 0:
            raise GitCommandError("git_command_failed")
        return completed.stdout.strip()

    def ensure_clean(self) -> None:
        if self._run(
            "status",
            "--porcelain=v1",
            "--untracked-files=all",
        ):
            raise GitCommandError("dirty_workspace")

    def changed_paths(self) -> frozenset[str]:
        tracked = self._run(
            "diff",
            "--name-only",
            "--no-ext-diff",
        ).splitlines()
        untracked = self._run(
            "ls-files",
            "--others",
            "--exclude-standard",
        ).splitlines()
        paths = tracked + untracked
        if any(
            not path
            or path.startswith("/")
            or path == ".."
            or path.startswith("../")
            or "/../" in path
            for path in paths
        ):
            raise GitCommandError("invalid_changed_path")
        return frozenset(paths)

    def current_branch(self) -> str:
        branch = self._run("branch", "--show-current")
        if (
            not branch
            or BRANCH_PATTERN.fullmatch(branch) is None
            or ".." in branch
            or branch.endswith(("/", "."))
            or branch.startswith(("-", "/"))
        ):
            raise GitCommandError("invalid_branch")
        return branch

    def head_sha(self) -> str:
        sha = self._run("rev-parse", "HEAD")
        if re.fullmatch(r"[0-9a-f]{40}", sha) is None:
            raise GitCommandError("invalid_commit_sha")
        return sha

    def publish(
        self,
        paths: frozenset[str],
        message: str,
    ) -> str:
        if not paths:
            raise GitCommandError("missing_changes")
        ordered = sorted(paths)
        self._run("config", "user.name", BOT_NAME)
        self._run("config", "user.email", BOT_EMAIL)
        self._run("add", "--", *ordered)
        staged = frozenset(
            self._run(
                "diff",
                "--cached",
                "--name-only",
                "--no-ext-diff",
            ).splitlines()
        )
        if staged != paths:
            raise GitCommandError("staged_path_mismatch")
        self._run("commit", "-m", message, "--", *ordered)
        sha = self.head_sha()
        branch = self.current_branch()
        try:
            self._run("push", "origin", f"HEAD:{branch}")
        except GitCommandError as error:
            raise GitPushError("git_push_failed") from error
        return sha

    def restart_from_remote(self) -> None:
        branch = self.current_branch()
        self._run("fetch", "--no-tags", "origin", branch)
        self._run("reset", "--hard", f"origin/{branch}")
        self.ensure_clean()


def _read_event(path: Path | None) -> object:
    if path is None:
        raise ActionError("missing_event_path")
    try:
        with path.open("rb") as stream:
            content = stream.read(MAX_EVENT_BYTES + 1)
    except OSError as error:
        raise ActionError("cannot_read_event") from error
    if len(content) > MAX_EVENT_BYTES:
        raise ActionError("event_too_large")
    try:
        return json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ActionError("malformed_event") from error


def _issue_identity(
    event: object,
    repository: str,
) -> IssueIdentity | None:
    if not isinstance(event, dict):
        return None
    repository_document = event.get("repository")
    issue = event.get("issue")
    if (
        not isinstance(repository_document, dict)
        or repository_document.get("full_name") != repository
        or not isinstance(issue, dict)
    ):
        return None
    issue_id = issue.get("id")
    issue_number = issue.get("number")
    if (
        not isinstance(issue_id, int)
        or isinstance(issue_id, bool)
        or issue_id <= 0
        or not isinstance(issue_number, int)
        or isinstance(issue_number, bool)
        or issue_number <= 0
    ):
        return None
    return IssueIdentity(issue_id, issue_number)


def _revision(document: Mapping[str, object]) -> int | None:
    for key in ("new_revision", "revision", "current_revision"):
        value = document.get(key)
        if (
            isinstance(value, int)
            and not isinstance(value, bool)
            and value >= 0
        ):
            return value
    return None


def _play_transition(
    inputs: ActionInputs,
    event: object,
) -> Transition:
    application = process_issue_event(inputs.workspace, event)
    document = application.to_document()
    result = ActionResult(
        outcome=application.outcome.value,
        code=application.code.value,
        revision=_revision(document),
    )
    if application.outcome is not OutcomeKind.ACCEPTED:
        return Transition(result, frozenset(), frozenset(), "")
    game_id = document.get("game_id")
    if (
        not isinstance(game_id, str)
        or GAME_ID_PATTERN.fullmatch(game_id) is None
    ):
        raise ActionError("invalid_transition")
    archive_root = f"game/archive/{game_id}"
    archive_paths = frozenset(
        {
            f"{archive_root}.json",
            f"{archive_root}.sgf",
        }
    )
    required_paths = frozenset({README_PATH, STATE_PATH})
    if any((inputs.workspace / path).exists() for path in archive_paths):
        required_paths |= archive_paths
    return Transition(
        result=result,
        allowed_paths=required_paths | archive_paths,
        required_paths=required_paths,
        commit_message="game: apply issue command",
    )


def _installation_result(
    code: str,
    installation: Installation,
) -> ActionResult:
    return ActionResult(
        outcome="accepted",
        code=code,
        revision=installation.record.revision,
    )


def _owner_transition(inputs: ActionInputs) -> Transition:
    root = inputs.workspace
    operation = inputs.operation
    if operation == "initialize":
        if not inputs.game_id:
            raise ActionError("missing_game_id")
        installation = initialize_installation(
            root,
            inputs.game_id,
            board_size=inputs.board_size,
            komi=inputs.komi or None,
        )
        spec = board_spec(installation.record.board_size)
        prefix = f"{ASSET_ROOT}/{spec.cell_size}"
        assets = frozenset(
            f"{prefix}/{filename}"
            for filename in expected_assets(spec.cell_size)
        )
        paths = assets | {README_PATH, STATE_PATH}
        return Transition(
            _installation_result("initialized", installation),
            paths,
            paths,
            "game: initialize README Go",
        )
    if operation == "validate":
        installation = validate_installation(root)
        return Transition(
            _installation_result("valid", installation),
            frozenset(),
            frozenset(),
            "",
        )
    if operation in {"pause", "resume"}:
        installation = set_accepting_moves(
            root,
            operation == "resume",
        )
        paths = frozenset({CONFIG_PATH, README_PATH})
        return Transition(
            _installation_result(
                "resumed" if operation == "resume" else "paused",
                installation,
            ),
            paths,
            paths,
            (
                "game: resume README Go"
                if operation == "resume"
                else "game: pause README Go"
            ),
        )
    if operation == "resign":
        if not inputs.game_id:
            raise ActionError("missing_game_id")
        if inputs.confirm_color not in {"black", "white"}:
            raise ActionError("invalid_confirm_color")
        installation = resign_game(
            root,
            game_id=inputs.game_id,
            confirm_color=(
                Stone.BLACK
                if inputs.confirm_color == "black"
                else Stone.WHITE
            ),
        )
        archive_root = f"game/archive/{installation.record.game_id}"
        paths = frozenset(
            {
                README_PATH,
                STATE_PATH,
                f"{archive_root}.json",
                f"{archive_root}.sgf",
            }
        )
        return Transition(
            _installation_result("resigned", installation),
            paths,
            paths,
            "game: record owner resignation",
        )
    if operation == "new-game":
        if not inputs.game_id:
            raise ActionError("missing_game_id")
        installation = new_game(root, inputs.game_id)
        paths = frozenset({README_PATH, STATE_PATH})
        return Transition(
            _installation_result("new_game", installation),
            paths,
            paths,
            "game: start new game",
        )
    raise ActionError("unsupported_operation")


def _validate_transition_paths(
    repository: GitRepository,
    transition: Transition,
) -> frozenset[str]:
    changed = repository.changed_paths()
    if (
        not transition.required_paths.issubset(changed)
        or not changed.issubset(transition.allowed_paths)
    ):
        raise ActionError("changed_path_mismatch")
    return changed


def _publish_transition(
    repository: GitRepository,
    transition: Transition,
) -> ActionResult:
    if not transition.allowed_paths:
        if repository.changed_paths():
            raise ActionError("unexpected_changes")
        return transition.result
    changed = _validate_transition_paths(repository, transition)
    sha = repository.publish(changed, transition.commit_message)
    return ActionResult(
        outcome=transition.result.outcome,
        code=transition.result.code,
        revision=transition.result.revision,
        commit_sha=sha,
    )


def _resolution_marker(
    identity: IssueIdentity,
    result: ActionResult,
) -> str:
    resolution = (
        "published"
        if result.outcome in {"accepted", "duplicate"}
        else f"{result.outcome}-{result.code}"
    )
    return (
        "<!-- README_GO_RESULT_V1:"
        f"{identity.issue_id}:{resolution} -->"
    )


def _resolution_message(result: ActionResult) -> str:
    if result.outcome in {"accepted", "duplicate"}:
        if result.revision is None:
            return "README Go recorded this command."
        return (
            "README Go recorded this command in revision "
            f"{result.revision}."
        )
    if result.outcome == "rejected":
        return (
            "README Go did not apply this command "
            f"(`{result.code}`). Use a link from the current board "
            "before trying again."
        )
    return (
        "README Go could not process this command "
        f"(`{result.code}`). The issue remains open for recovery."
    )


def _reconcile_issue(
    client: GitHubClient,
    identity: IssueIdentity,
    result: ActionResult,
) -> None:
    if result.outcome == "ignored":
        return
    marker = _resolution_marker(identity, result)
    if not client.has_comment_marker(identity.issue_number, marker):
        client.post_comment(
            identity.issue_number,
            _resolution_message(result) + "\n\n" + marker,
        )
    if result.outcome in {"accepted", "duplicate", "rejected"}:
        client.close_issue(identity.issue_number)


def _error_result(
    code: str,
    published: ActionResult | None = None,
) -> ActionResult:
    return ActionResult(
        outcome="error",
        code=code,
        revision=None if published is None else published.revision,
        commit_sha="" if published is None else published.commit_sha,
    )


def run_action(
    inputs: ActionInputs,
    *,
    repository: GitRepository | None = None,
    client: GitHubClient | None = None,
) -> ActionResult:
    git_repository = repository
    event: object | None = None
    identity: IssueIdentity | None = None
    published: ActionResult | None = None
    try:
        if inputs.operation == "play":
            event = _read_event(inputs.event_path)
            identity = _issue_identity(event, inputs.repository)
        if git_repository is None:
            git_repository = GitRepository(inputs.workspace)
        git_repository.ensure_clean()
        if inputs.operation == "play":
            transition = _play_transition(inputs, event)
        else:
            transition = _owner_transition(inputs)

        try:
            published = _publish_transition(
                git_repository,
                transition,
            )
        except GitPushError:
            git_repository.restart_from_remote()
            transition = (
                _play_transition(inputs, event)
                if inputs.operation == "play"
                else _owner_transition(inputs)
            )
            published = _publish_transition(
                git_repository,
                transition,
            )

        if published is None:
            raise ActionError("missing_result")
        if inputs.operation == "play" and identity is not None:
            issue_client = client or GitHubClient(
                api_url=inputs.api_url,
                repository=inputs.repository,
                token=inputs.token,
            )
            _reconcile_issue(issue_client, identity, published)
        return published
    except (ActionError, OperationError) as error:
        result = _error_result(
            error.code if isinstance(error, ActionError) else error.code,
            published,
        )
    except GitHubApiError:
        return _error_result("github_api_failed", published)
    except Exception:
        result = _error_result("internal_error", published)

    if inputs.operation == "play" and identity is not None:
        try:
            issue_client = client or GitHubClient(
                api_url=inputs.api_url,
                repository=inputs.repository,
                token=inputs.token,
            )
            _reconcile_issue(issue_client, identity, result)
        except GitHubApiError:
            pass
    return result


def _write_outputs(path: Path | None, result: ActionResult) -> None:
    if path is None:
        raise ActionError("missing_output_path")
    try:
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            for name, value in result.outputs().items():
                stream.write(f"{name}={value}\n")
    except OSError as error:
        raise ActionError("cannot_write_outputs") from error


def main() -> int:
    try:
        inputs = ActionInputs.from_environment(os.environ)
        result = run_action(inputs)
        _write_outputs(inputs.output_path, result)
    except ActionError as error:
        result = _error_result(error.code)
    document = {
        "outcome": result.outcome,
        "code": result.code,
        "revision": result.revision,
        "commit_sha": result.commit_sha,
    }
    sys.stdout.write(
        json.dumps(document, sort_keys=True, separators=(",", ":"))
        + "\n"
    )
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
