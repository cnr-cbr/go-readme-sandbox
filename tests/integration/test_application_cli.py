from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from readme_go.config import ProjectConfig
from readme_go.config import serialize_project_config
from readme_go.model import GameRecord
from readme_go.state import serialize_game_state


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PYTHON = os.environ.get("README_GO_TEST_PYTHON", "python3")
CONFIG = ProjectConfig(
    schema_version=1,
    repository="cnr-cbr/go-readme-sandbox",
    board_size=9,
    komi="7.5",
    ruleset="readme-go-area-psk-v1",
    accepting_moves=True,
)


def initialize(root: Path) -> None:
    (root / "game" / "archive").mkdir(parents=True)
    (root / "readme-go.toml").write_text(
        "schema_version = 1\n"
        f'repository = "{CONFIG.repository}"\n'
        f"board_size = {CONFIG.board_size}\n"
        f'komi = "{CONFIG.komi}"\n'
        f'ruleset = "{CONFIG.ruleset}"\n'
        "accepting_moves = true\n",
        encoding="utf-8",
    )
    (root / "game" / "current.json").write_bytes(
        serialize_game_state(
            GameRecord("sandbox-001", 9, "7.5"),
            CONFIG.repository_owner,
        )
    )
    (root / "README.md").write_bytes(
        b"# Fixture\n"
        b"<!-- README_GO:START -->\n"
        b"old\n"
        b"<!-- README_GO:END -->\n"
    )


def event() -> dict[str, object]:
    return {
        "repository": {"full_name": CONFIG.repository},
        "issue": {
            "id": 123_456,
            "number": 17,
            "title": "[README Go] Move D4",
            "body": (
                "<!-- README_GO_COMMAND_V1 -->\n"
                "command: move D4\n"
                "game: sandbox-001\n"
                "revision: 0\n"
                "<!-- /README_GO_COMMAND_V1 -->\n\n"
                "Workflow fixture."
            ),
            "user": {"id": 987_654, "login": "octocat"},
        },
    }


def run_cli(root: Path, *arguments: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [
            PYTHON,
            str(REPOSITORY_ROOT / "scripts/readme_go.py"),
            "--root",
            str(root),
            *arguments,
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
    )


class ApplicationCliTests(unittest.TestCase):
    def test_workflow_event_and_local_simulation_have_identical_results(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            workflow_root = base / "workflow"
            local_root = base / "local"
            initialize(workflow_root)
            initialize(local_root)
            event_path = base / "event.json"
            event_path.write_text(json.dumps(event()), encoding="utf-8")

            workflow = subprocess.run(
                [
                    PYTHON,
                    str(REPOSITORY_ROOT / "scripts/readme_go.py"),
                    "--root",
                    str(workflow_root),
                    "play",
                    "--event",
                    str(event_path),
                ],
                cwd=REPOSITORY_ROOT,
                check=False,
                capture_output=True,
            )
            local = subprocess.run(
                [
                    PYTHON,
                    str(REPOSITORY_ROOT / "scripts/readme_go.py"),
                    "--root",
                    str(local_root),
                    "simulate",
                    "--command",
                    "move D4",
                    "--game-id",
                    "sandbox-001",
                    "--revision",
                    "0",
                    "--issue-id",
                    "123456",
                    "--issue-number",
                    "17",
                    "--actor-id",
                    "987654",
                    "--actor-login",
                    "octocat",
                ],
                cwd=REPOSITORY_ROOT,
                check=False,
                capture_output=True,
            )

            self.assertEqual(workflow.returncode, 0, workflow.stderr)
            self.assertEqual(local.returncode, 0, local.stderr)
            self.assertEqual(workflow.stdout, local.stdout)
            self.assertEqual(
                (workflow_root / "game" / "current.json").read_bytes(),
                (local_root / "game" / "current.json").read_bytes(),
            )
            self.assertEqual(
                (workflow_root / "README.md").read_bytes(),
                (local_root / "README.md").read_bytes(),
            )

    def test_cli_exposes_complete_local_owner_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = ProjectConfig(
                schema_version=1,
                repository=CONFIG.repository,
                board_size=13,
                komi="7.5",
                ruleset=CONFIG.ruleset,
                accepting_moves=True,
            )
            (root / "readme-go.toml").write_bytes(
                serialize_project_config(config)
            )
            (root / "README.md").write_bytes(b"# Profile\n")

            operations = (
                (
                    (
                        "initialize",
                        "--game-id",
                        "game-001",
                        "--board-size",
                        "13",
                        "--komi",
                        "7.5",
                    ),
                    "initialized",
                ),
                (("validate",), "valid"),
                (("pause",), "paused"),
                (("resume",), "resumed"),
                (
                    (
                        "resign",
                        "--game-id",
                        "game-001",
                        "--confirm-color",
                        "black",
                    ),
                    "resigned",
                ),
                (
                    ("new-game", "--game-id", "game-002"),
                    "new_game",
                ),
                (("render", "--check"), "render_current"),
            )

            for arguments, expected_code in operations:
                with self.subTest(arguments=arguments):
                    completed = run_cli(root, *arguments)
                    self.assertEqual(
                        completed.returncode,
                        0,
                        completed.stderr,
                    )
                    document = json.loads(completed.stdout)
                    self.assertEqual(
                        document["code"],
                        expected_code,
                    )

            self.assertTrue(
                (
                    root / "game" / "archive" / "game-001.json"
                ).is_file()
            )
            self.assertTrue(
                (
                    root / "game" / "archive" / "game-001.sgf"
                ).is_file()
            )


if __name__ == "__main__":
    unittest.main()
