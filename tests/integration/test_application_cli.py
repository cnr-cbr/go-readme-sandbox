from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from readme_go.config import ProjectConfig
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
                    str(REPOSITORY_ROOT / "scripts/apply_issue_event.py"),
                    "--event",
                    str(event_path),
                    "--root",
                    str(workflow_root),
                ],
                cwd=REPOSITORY_ROOT,
                check=False,
                capture_output=True,
            )
            local = subprocess.run(
                [
                    PYTHON,
                    str(REPOSITORY_ROOT / "scripts/simulate_move.py"),
                    "--command",
                    "move D4",
                    "--game",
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
                    "--root",
                    str(local_root),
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


if __name__ == "__main__":
    unittest.main()
