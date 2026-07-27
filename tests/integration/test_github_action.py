from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from readme_go.application import process_issue_event
from readme_go.config import ProjectConfig, serialize_project_config
from readme_go.github_api import GitHubApiError
from readme_go.github_action import (
    ActionError,
    ActionInputs,
    GitPushError,
    GitRepository,
    run_action,
)
from readme_go.model import (
    AcceptedCommand,
    CommandSource,
    GameRecord,
    Pass,
)
from readme_go.state import serialize_game_state


REPOSITORY = "owner/profile"
OWNER = "owner"
COMMIT_SHA = "1" * 40


def event(
    command: str = "move D4",
    *,
    revision: int = 0,
    issue_id: int = 123_456,
    issue_number: int = 17,
) -> dict[str, object]:
    title = (
        "[README Go] Pass"
        if command == "pass"
        else f"[README Go] Move {command.removeprefix('move ')}"
    )
    return {
        "repository": {
            "full_name": REPOSITORY,
            "default_branch": "production",
        },
        "issue": {
            "id": issue_id,
            "number": issue_number,
            "title": title,
            "body": (
                "<!-- README_GO_COMMAND_V1 -->\n"
                f"command: {command}\n"
                "game: game-001\n"
                f"revision: {revision}\n"
                "<!-- /README_GO_COMMAND_V1 -->\n"
            ),
            "user": {"id": 987_654, "login": "octocat"},
        },
    }


def prepare_play_root(
    root: Path,
    *,
    board_size: int = 9,
    record: GameRecord | None = None,
) -> None:
    (root / "game" / "archive").mkdir(parents=True)
    config = ProjectConfig(
        schema_version=1,
        repository=REPOSITORY,
        board_size=board_size,
        komi="7.5",
        ruleset="readme-go-area-psk-v1",
        accepting_moves=True,
    )
    (root / "readme-go.toml").write_bytes(
        serialize_project_config(config)
    )
    (root / "game" / "current.json").write_bytes(
        serialize_game_state(
            record or GameRecord("game-001", board_size, "7.5"),
            OWNER,
        )
    )
    (root / "README.md").write_bytes(
        b"# Profile\n\n"
        b"<!-- README_GO:START -->\n"
        b"old\n"
        b"<!-- README_GO:END -->\n"
    )


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def write_event(root: Path, document: object) -> Path:
    path = root / "event.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def inputs(root: Path, event_path: Path) -> ActionInputs:
    return ActionInputs(
        workspace=root,
        event_path=event_path,
        output_path=None,
        repository=REPOSITORY,
        api_url="https://api.github.test",
        token="token",
        operation="play",
    )


class FakeRepository:
    def __init__(
        self,
        root: Path,
        baseline: dict[str, bytes],
        *,
        fail_first_push: bool = False,
    ) -> None:
        self.root = root
        self.baseline = baseline
        self.fail_first_push = fail_first_push
        self.publish_calls = 0
        self.restart_calls = 0
        self.published = False
        self.messages: list[str] = []
        self.published_paths: list[frozenset[str]] = []

    def ensure_clean(self) -> None:
        return None

    def changed_paths(self) -> frozenset[str]:
        current = snapshot(self.root)
        names = set(self.baseline) | set(current)
        return frozenset(
            name
            for name in names
            if self.baseline.get(name) != current.get(name)
            and name != "event.json"
        )

    def publish(
        self,
        paths: frozenset[str],
        message: str,
    ) -> str:
        self.publish_calls += 1
        self.messages.append(message)
        self.published_paths.append(paths)
        if self.fail_first_push and self.publish_calls == 1:
            raise GitPushError("git_push_failed")
        self.published = True
        self.baseline = snapshot(self.root)
        return COMMIT_SHA

    def restart_from_remote(self) -> None:
        self.restart_calls += 1
        for path in tuple(self.root.rglob("*")):
            if path.is_file() and path.name != "event.json":
                path.unlink()
        for name, content in self.baseline.items():
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)


class FakeClient:
    def __init__(
        self,
        repository: FakeRepository,
        *,
        fail_comment: bool = False,
        fail_close: bool = False,
        require_publication: bool = False,
        markers: set[str] | None = None,
    ) -> None:
        self.repository = repository
        self.fail_comment = fail_comment
        self.fail_close = fail_close
        self.require_publication = require_publication
        self.comments: list[tuple[int, str]] = []
        self.closed: list[int] = []
        self.markers = markers if markers is not None else set()

    def has_comment_marker(self, issue_number: int, marker: str) -> bool:
        if self.require_publication:
            self.assert_published_before_lifecycle()
        return marker in self.markers

    def assert_published_before_lifecycle(self) -> None:
        if not self.repository.published:
            raise AssertionError("lifecycle started before publication")

    def post_comment(self, issue_number: int, body: str) -> None:
        if self.fail_comment:
            raise GitHubApiError("fixture_failure")
        marker = body.rsplit("\n", 1)[-1]
        self.markers.add(marker)
        self.comments.append((issue_number, body))

    def close_issue(self, issue_number: int) -> None:
        if self.fail_close:
            self.fail_close = False
            raise GitHubApiError("fixture_failure")
        self.closed.append(issue_number)


class ActionLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        prepare_play_root(self.root)
        self.event_path = write_event(self.root, event())
        self.baseline = snapshot(self.root)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_accepted_move_publishes_before_comment_and_close(self) -> None:
        repository = FakeRepository(self.root, self.baseline)
        client = FakeClient(repository, require_publication=True)

        result = run_action(
            inputs(self.root, self.event_path),
            repository=repository,
            client=client,
        )

        self.assertEqual(result.outcome, "accepted")
        self.assertEqual(result.code, "accepted")
        self.assertEqual(result.revision, 1)
        self.assertEqual(result.commit_sha, COMMIT_SHA)
        self.assertEqual(repository.publish_calls, 1)
        self.assertEqual(repository.messages, ["game: apply issue command"])
        self.assertEqual(len(client.comments), 1)
        self.assertEqual(client.closed, [17])
        self.assertNotIn("octocat", client.comments[0][1])

    def test_complete_move_publication_supports_every_board_size(
        self,
    ) -> None:
        cases = (
            (9, "J9", 81, 30, 5),
            (13, "N13", 169, 24, 5),
            (19, "T19", 361, 24, 9),
        )
        for size, coordinate, points, cell_size, stars in cases:
            with (
                self.subTest(size=size),
                tempfile.TemporaryDirectory() as directory,
            ):
                root = Path(directory)
                prepare_play_root(root, board_size=size)
                event_path = write_event(
                    root,
                    event(f"move {coordinate}"),
                )
                repository = FakeRepository(root, snapshot(root))
                client = FakeClient(
                    repository,
                    require_publication=True,
                )

                result = run_action(
                    inputs(root, event_path),
                    repository=repository,
                    client=client,
                )

                self.assertEqual(result.outcome, "accepted")
                self.assertEqual(result.revision, 1)
                document = json.loads(
                    (root / "game" / "current.json").read_text("utf-8")
                )
                self.assertEqual(
                    document["moves"][0]["coordinate"],
                    coordinate,
                )
                readme = (root / "README.md").read_bytes()
                self.assertEqual(readme.count(b"<br>"), size)
                self.assertEqual(
                    readme.count(
                        f'width="{cell_size}"'.encode()
                    ),
                    points,
                )
                self.assertEqual(
                    readme.count(
                        (
                            f"assets/readme-go/v1/{cell_size}/"
                            "star-empty.png"
                        ).encode()
                    ),
                    stars,
                )
                self.assertIn(
                    f"Black stone at {coordinate}; last move".encode(),
                    readme,
                )
                self.assertLess(len(readme), 500 * 1024)
                self.assertEqual(client.closed, [17])

    def test_terminal_publication_writes_score_and_archives_at_every_size(
        self,
    ) -> None:
        for size in (9, 13, 19):
            with (
                self.subTest(size=size),
                tempfile.TemporaryDirectory() as directory,
            ):
                root = Path(directory)
                first_pass = AcceptedCommand(
                    command=Pass(),
                    source=CommandSource.ISSUE,
                    actor_login="first-player",
                    actor_id=1,
                    issue_id=1,
                    issue_number=1,
                )
                prepare_play_root(
                    root,
                    board_size=size,
                    record=GameRecord(
                        "game-001",
                        size,
                        "7.5",
                        moves=(first_pass,),
                    ),
                )
                event_path = write_event(
                    root,
                    event(
                        "pass",
                        revision=1,
                        issue_id=2,
                        issue_number=2,
                    ),
                )
                repository = FakeRepository(root, snapshot(root))
                client = FakeClient(
                    repository,
                    require_publication=True,
                )

                result = run_action(
                    inputs(root, event_path),
                    repository=repository,
                    client=client,
                )

                self.assertEqual(result.outcome, "accepted")
                expected_paths = {
                    "README.md",
                    "game/current.json",
                    "game/archive/game-001.json",
                    "game/archive/game-001.sgf",
                }
                self.assertEqual(
                    repository.published_paths[0],
                    expected_paths,
                )
                current = (
                    root / "game" / "current.json"
                ).read_bytes()
                self.assertEqual(
                    current,
                    (
                        root
                        / "game"
                        / "archive"
                        / "game-001.json"
                    ).read_bytes(),
                )
                self.assertIn(
                    f"SZ[{size}]".encode(),
                    (
                        root
                        / "game"
                        / "archive"
                        / "game-001.sgf"
                    ).read_bytes(),
                )
                self.assertIn(
                    b"White wins by 7.5 points",
                    (root / "README.md").read_bytes(),
                )

    def test_rejected_move_comments_and_closes_without_commit(self) -> None:
        stale_path = write_event(self.root, event(revision=2))
        baseline = snapshot(self.root)
        repository = FakeRepository(self.root, baseline)
        client = FakeClient(repository)

        result = run_action(
            inputs(self.root, stale_path),
            repository=repository,
            client=client,
        )

        self.assertEqual(result.outcome, "rejected")
        self.assertEqual(result.code, "stale_revision")
        self.assertEqual(repository.publish_calls, 0)
        self.assertEqual(len(client.comments), 1)
        self.assertEqual(client.closed, [17])

    def test_second_push_failure_stops_after_one_retry(self) -> None:
        class FailingRepository(FakeRepository):
            def publish(
                self,
                paths: frozenset[str],
                message: str,
            ) -> str:
                self.publish_calls += 1
                self.messages.append(message)
                raise GitPushError("git_push_failed")

        repository = FailingRepository(self.root, self.baseline)
        client = FakeClient(repository)

        result = run_action(
            inputs(self.root, self.event_path),
            repository=repository,
            client=client,
        )

        self.assertEqual(result.outcome, "error")
        self.assertEqual(result.code, "git_push_failed")
        self.assertEqual(repository.publish_calls, 2)
        self.assertEqual(repository.restart_calls, 1)
        self.assertEqual(len(client.comments), 1)
        self.assertEqual(client.closed, [])

    def test_unrelated_issue_is_ignored_without_lifecycle_calls(self) -> None:
        document = event()
        document["issue"]["body"] = "Unrelated issue."
        event_path = write_event(self.root, document)
        baseline = snapshot(self.root)
        repository = FakeRepository(self.root, baseline)
        client = FakeClient(repository)

        result = run_action(
            inputs(self.root, event_path),
            repository=repository,
            client=client,
        )

        self.assertEqual(result.outcome, "ignored")
        self.assertEqual(repository.publish_calls, 0)
        self.assertEqual(client.comments, [])
        self.assertEqual(client.closed, [])

    def test_push_failure_restarts_complete_transition_once(self) -> None:
        repository = FakeRepository(
            self.root,
            self.baseline,
            fail_first_push=True,
        )
        client = FakeClient(repository, require_publication=True)

        result = run_action(
            inputs(self.root, self.event_path),
            repository=repository,
            client=client,
        )

        self.assertEqual(result.outcome, "accepted")
        self.assertEqual(repository.publish_calls, 2)
        self.assertEqual(repository.restart_calls, 1)
        self.assertEqual(len(client.comments), 1)
        self.assertEqual(client.closed, [17])

    def test_post_push_failure_recovers_as_duplicate_on_rerun(self) -> None:
        repository = FakeRepository(self.root, self.baseline)
        failing_client = FakeClient(
            repository,
            fail_comment=True,
            require_publication=True,
        )

        first = run_action(
            inputs(self.root, self.event_path),
            repository=repository,
            client=failing_client,
        )

        self.assertEqual(first.outcome, "error")
        self.assertEqual(first.code, "github_api_failed")
        self.assertEqual(first.commit_sha, COMMIT_SHA)
        self.assertTrue(repository.published)

        rerun_baseline = snapshot(self.root)
        rerun_repository = FakeRepository(self.root, rerun_baseline)
        recovering_client = FakeClient(rerun_repository)
        second = run_action(
            inputs(self.root, self.event_path),
            repository=rerun_repository,
            client=recovering_client,
        )

        self.assertEqual(second.outcome, "duplicate")
        self.assertEqual(second.revision, 1)
        self.assertEqual(rerun_repository.publish_calls, 0)
        self.assertEqual(len(recovering_client.comments), 1)
        self.assertIn(
            ":published -->",
            recovering_client.comments[0][1],
        )
        self.assertEqual(recovering_client.closed, [17])

    def test_close_failure_recovers_without_duplicate_comment(self) -> None:
        repository = FakeRepository(self.root, self.baseline)
        first_client = FakeClient(
            repository,
            fail_close=True,
            require_publication=True,
        )

        first = run_action(
            inputs(self.root, self.event_path),
            repository=repository,
            client=first_client,
        )

        self.assertEqual(first.outcome, "error")
        self.assertEqual(first.code, "github_api_failed")
        self.assertEqual(len(first_client.comments), 1)
        self.assertEqual(first_client.closed, [])

        rerun_repository = FakeRepository(
            self.root,
            snapshot(self.root),
        )
        second_client = FakeClient(
            rerun_repository,
            markers=first_client.markers,
        )
        second = run_action(
            inputs(self.root, self.event_path),
            repository=rerun_repository,
            client=second_client,
        )

        self.assertEqual(second.outcome, "duplicate")
        self.assertEqual(second_client.comments, [])
        self.assertEqual(second_client.closed, [17])

    def test_unexpected_changed_path_prevents_publication(self) -> None:
        class UnexpectedPathRepository(FakeRepository):
            def changed_paths(self) -> frozenset[str]:
                return super().changed_paths() | {"unrelated.txt"}

        repository = UnexpectedPathRepository(self.root, self.baseline)
        client = FakeClient(repository)

        result = run_action(
            inputs(self.root, self.event_path),
            repository=repository,
            client=client,
        )

        self.assertEqual(result.outcome, "error")
        self.assertEqual(result.code, "changed_path_mismatch")
        self.assertEqual(repository.publish_calls, 0)
        self.assertEqual(client.closed, [])


class OwnerActionTests(unittest.TestCase):
    def test_initialize_and_validate_use_bounded_publication_paths(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = ProjectConfig(
                schema_version=1,
                repository=REPOSITORY,
                board_size=13,
                komi="7.5",
                ruleset="readme-go-area-psk-v1",
                accepting_moves=True,
            )
            (root / "readme-go.toml").write_bytes(
                serialize_project_config(config)
            )
            (root / "README.md").write_text(
                "# Profile\n",
                encoding="utf-8",
            )
            repository = FakeRepository(root, snapshot(root))
            initialize_inputs = ActionInputs(
                workspace=root,
                event_path=None,
                output_path=None,
                repository=REPOSITORY,
                api_url="https://api.github.test",
                token="token",
                operation="initialize",
                game_id="game-001",
                board_size=13,
                komi="7.5",
            )

            initialized = run_action(
                initialize_inputs,
                repository=repository,
            )

            self.assertEqual(initialized.code, "initialized")
            self.assertEqual(initialized.revision, 0)
            self.assertEqual(repository.publish_calls, 1)
            published = repository.published_paths[0]
            self.assertEqual(
                published & {"README.md", "game/current.json"},
                {"README.md", "game/current.json"},
            )
            self.assertEqual(
                len(
                    {
                        path
                        for path in published
                        if path.startswith("assets/readme-go/v1/24/")
                    }
                ),
                50,
            )
            self.assertNotIn("readme-go.toml", published)

            validation_repository = FakeRepository(
                root,
                snapshot(root),
            )
            validated = run_action(
                ActionInputs(
                    workspace=root,
                    event_path=None,
                    output_path=None,
                    repository=REPOSITORY,
                    api_url="https://api.github.test",
                    token="token",
                    operation="validate",
                ),
                repository=validation_repository,
            )

            self.assertEqual(validated.code, "valid")
            self.assertEqual(validation_repository.publish_calls, 0)

            operations = (
                (
                    ActionInputs(
                        workspace=root,
                        event_path=None,
                        output_path=None,
                        repository=REPOSITORY,
                        api_url="https://api.github.test",
                        token="token",
                        operation="pause",
                    ),
                    "paused",
                    {"README.md", "readme-go.toml"},
                ),
                (
                    ActionInputs(
                        workspace=root,
                        event_path=None,
                        output_path=None,
                        repository=REPOSITORY,
                        api_url="https://api.github.test",
                        token="token",
                        operation="resume",
                    ),
                    "resumed",
                    {"README.md", "readme-go.toml"},
                ),
                (
                    ActionInputs(
                        workspace=root,
                        event_path=None,
                        output_path=None,
                        repository=REPOSITORY,
                        api_url="https://api.github.test",
                        token="token",
                        operation="resign",
                        game_id="game-001",
                        confirm_color="black",
                    ),
                    "resigned",
                    {
                        "README.md",
                        "game/current.json",
                        "game/archive/game-001.json",
                        "game/archive/game-001.sgf",
                    },
                ),
                (
                    ActionInputs(
                        workspace=root,
                        event_path=None,
                        output_path=None,
                        repository=REPOSITORY,
                        api_url="https://api.github.test",
                        token="token",
                        operation="new-game",
                        game_id="game-002",
                    ),
                    "new_game",
                    {"README.md", "game/current.json"},
                ),
            )
            for operation_inputs, code, changed_paths in operations:
                with self.subTest(operation=operation_inputs.operation):
                    result = run_action(
                        operation_inputs,
                        repository=repository,
                    )
                    self.assertEqual(result.outcome, "accepted")
                    self.assertEqual(result.code, code)
                    self.assertEqual(
                        repository.published_paths[-1],
                        changed_paths,
                    )

            self.assertTrue(
                (root / "game" / "archive" / "game-001.json").is_file()
            )
            self.assertEqual(
                json.loads(
                    (root / "game" / "current.json").read_text("utf-8")
                )["game_id"],
                "game-002",
            )


@unittest.skipUnless(shutil.which("git"), "git is required")
class GitPublicationTests(unittest.TestCase):
    def git(self, root: Path, *arguments: str) -> str:
        completed = subprocess.run(
            ["git", *arguments],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
        return completed.stdout.strip()

    def test_git_repository_publishes_explicit_paths_with_normal_push(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            remote = base / "remote.git"
            root = base / "work"
            remote.mkdir()
            root.mkdir()
            self.git(remote, "init", "--bare")
            self.git(root, "init", "-b", "production")
            self.git(root, "config", "user.name", "Fixture")
            self.git(root, "config", "user.email", "fixture@example.test")
            (root / "README.md").write_text("before\n", encoding="utf-8")
            self.git(root, "add", "README.md")
            self.git(root, "commit", "-m", "initial")
            self.git(root, "remote", "add", "origin", str(remote))
            self.git(root, "push", "-u", "origin", "production")
            (root / "README.md").write_text("after\n", encoding="utf-8")

            repository = GitRepository(root)
            sha = repository.publish(
                frozenset({"README.md"}),
                "game: fixture",
            )

            self.assertRegex(sha, r"[0-9a-f]{40}")
            self.assertEqual(repository.changed_paths(), frozenset())
            self.assertEqual(
                self.git(
                    remote,
                    "show",
                    "production:README.md",
                ),
                "after",
            )

    def test_real_non_fast_forward_replays_transition_once(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            remote = base / "remote.git"
            action_root = base / "action"
            competitor = base / "competitor"
            remote.mkdir()
            action_root.mkdir()
            self.git(remote, "init", "--bare")
            self.git(action_root, "init", "-b", "production")
            self.git(action_root, "config", "user.name", "Fixture")
            self.git(
                action_root,
                "config",
                "user.email",
                "fixture@example.test",
            )
            prepare_play_root(action_root)
            self.git(action_root, "add", ".")
            self.git(action_root, "commit", "-m", "initial")
            self.git(
                action_root,
                "remote",
                "add",
                "origin",
                str(remote),
            )
            self.git(
                action_root,
                "push",
                "-u",
                "origin",
                "production",
            )
            self.git(
                base,
                "clone",
                "--branch",
                "production",
                str(remote),
                str(competitor),
            )
            self.git(competitor, "config", "user.name", "Competitor")
            self.git(
                competitor,
                "config",
                "user.email",
                "competitor@example.test",
            )
            event_path = write_event(base, event())
            test_case = self

            class ConflictingRepository(GitRepository):
                def __init__(self, root: Path) -> None:
                    super().__init__(root)
                    self.injected = False
                    self.restart_calls = 0

                def publish(
                    self,
                    paths: frozenset[str],
                    message: str,
                ) -> str:
                    if not self.injected:
                        self.injected = True
                        (competitor / "REMOTE.txt").write_text(
                            "concurrent update\n",
                            encoding="utf-8",
                        )
                        test_case.git(competitor, "add", "REMOTE.txt")
                        test_case.git(
                            competitor,
                            "commit",
                            "-m",
                            "concurrent update",
                        )
                        test_case.git(
                            competitor,
                            "push",
                            "origin",
                            "production",
                        )
                    return super().publish(paths, message)

                def restart_from_remote(self) -> None:
                    self.restart_calls += 1
                    super().restart_from_remote()

            repository = ConflictingRepository(action_root)
            client = FakeClient(repository)  # type: ignore[arg-type]

            result = run_action(
                inputs(action_root, event_path),
                repository=repository,
                client=client,
            )

            self.assertEqual(result.outcome, "accepted")
            self.assertEqual(result.revision, 1)
            self.assertEqual(repository.restart_calls, 1)
            self.assertEqual(client.closed, [17])
            remote_state = json.loads(
                self.git(
                    remote,
                    "show",
                    "production:game/current.json",
                )
            )
            self.assertEqual(len(remote_state["moves"]), 1)
            self.assertEqual(
                self.git(
                    remote,
                    "show",
                    "production:REMOTE.txt",
                ),
                "concurrent update",
            )
            self.assertEqual(
                len(
                    self.git(
                        remote,
                        "log",
                        "--format=%H",
                        "production",
                    ).splitlines()
                ),
                3,
            )


class ActionInputTests(unittest.TestCase):
    def test_environment_adapter_reads_only_bounded_action_inputs(
        self,
    ) -> None:
        environment = {
            "GITHUB_ACTIONS": "true",
            "GITHUB_WORKSPACE": "/tmp/workspace",
            "GITHUB_EVENT_PATH": "/tmp/event.json",
            "GITHUB_OUTPUT": "/tmp/output",
            "GITHUB_REPOSITORY": REPOSITORY,
            "GITHUB_API_URL": "https://api.github.test",
            "README_GO_GITHUB_TOKEN": "token",
            "README_GO_OPERATION": "play",
            "README_GO_GAME_ID": "",
            "README_GO_BOARD_SIZE": "",
            "README_GO_KOMI": "",
            "README_GO_CONFIRM_COLOR": "",
            "UNTRUSTED_ISSUE_TITLE": "$(touch should-not-run)",
        }

        parsed = ActionInputs.from_environment(environment)

        self.assertEqual(parsed.operation, "play")
        self.assertEqual(parsed.board_size, None)
        self.assertEqual(parsed.event_path, Path("/tmp/event.json"))
        self.assertFalse(
            hasattr(parsed, "untrusted_issue_title")
        )

    def test_environment_adapter_rejects_missing_or_invalid_fields(
        self,
    ) -> None:
        base = {
            "GITHUB_ACTIONS": "true",
            "GITHUB_WORKSPACE": "/tmp/workspace",
            "GITHUB_EVENT_PATH": "/tmp/event.json",
            "GITHUB_OUTPUT": "/tmp/output",
            "GITHUB_REPOSITORY": REPOSITORY,
            "README_GO_GITHUB_TOKEN": "token",
            "README_GO_OPERATION": "play",
        }
        for field, value in (
            ("GITHUB_ACTIONS", "false"),
            ("GITHUB_OUTPUT", ""),
            ("GITHUB_EVENT_PATH", ""),
            ("README_GO_OPERATION", "unsupported"),
            ("README_GO_BOARD_SIZE", "12"),
        ):
            with self.subTest(field=field):
                environment = dict(base)
                environment[field] = value
                with self.assertRaises(ActionError):
                    ActionInputs.from_environment(environment)


class ActionMetadataTests(unittest.TestCase):
    def test_action_and_template_expose_the_bounded_contract(self) -> None:
        root = Path(__file__).resolve().parents[2]
        action = (root / "action.yml").read_text(encoding="utf-8")
        workflow = (
            root / "templates" / "readme-go.yml"
        ).read_text(encoding="utf-8")

        self.assertIn(
            "actions/checkout@"
            "11bd71901bbe5b1630ceea73d27597364c9af683",
            action,
        )
        self.assertIn(
            "actions/setup-python@"
            "a26af69be951a213d495a4c3e4e4022e16d87065",
            action,
        )
        for output in ("outcome", "code", "revision", "commit-sha"):
            self.assertIn(f"  {output}:", action)
        self.assertNotIn("github.event.issue.title", action)
        self.assertNotIn("github.event.issue.body", action)

        self.assertIn("types: [opened]", workflow)
        self.assertIn("contents: write", workflow)
        self.assertIn("issues: write", workflow)
        self.assertIn("group: readme-go", workflow)
        self.assertIn("queue: max", workflow)
        self.assertIn("cancel-in-progress: false", workflow)
        self.assertIn("FULL_RELEASE_COMMIT_SHA", workflow)
        self.assertNotIn("pull_request", workflow)


if __name__ == "__main__":
    unittest.main()
