from __future__ import annotations

from pathlib import Path
import tomllib
import unittest

from readme_go import __version__
from readme_go.issue_command import START_MARKER
from readme_go.model import RULESET, SCHEMA_VERSION
from readme_go.rendering import ASSET_VERSION


REPOSITORY = Path(__file__).resolve().parents[2]


class ReleaseVersionTests(unittest.TestCase):
    def test_package_and_project_versions_match(self) -> None:
        metadata = tomllib.loads(
            (REPOSITORY / "pyproject.toml").read_text(encoding="utf-8")
        )

        self.assertEqual(__version__, "1.0.0")
        self.assertEqual(metadata["project"]["version"], __version__)

    def test_published_compatibility_identifiers_remain_v1(self) -> None:
        self.assertEqual(SCHEMA_VERSION, 1)
        self.assertEqual(RULESET, "readme-go-area-psk-v1")
        self.assertEqual(ASSET_VERSION, "v1")
        self.assertIn("README_GO_COMMAND_V1", START_MARKER)

    def test_action_executes_the_versioned_package(self) -> None:
        metadata = (REPOSITORY / "action.yml").read_text(encoding="utf-8")

        self.assertIn("python -m readme_go.github_action", metadata)


if __name__ == "__main__":
    unittest.main()
