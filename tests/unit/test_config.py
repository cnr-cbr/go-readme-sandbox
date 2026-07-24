from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from readme_go.config import ConfigError, ProjectConfig, load_project_config


VALID_SECTION = """\
[tool.readme-go]
repository = "cnr-cbr/go-readme-sandbox"
profile_url = "https://github.com/cnr-cbr/go-readme-sandbox"
accepting_moves = true
asset_version = "v1"
"""


class ProjectConfigTests(unittest.TestCase):
    def test_repository_pyproject_loads_exact_typed_configuration(self) -> None:
        config = load_project_config(Path("pyproject.toml"))

        self.assertEqual(
            ProjectConfig(
                repository="cnr-cbr/go-readme-sandbox",
                profile_url="https://github.com/cnr-cbr/go-readme-sandbox",
                accepting_moves=True,
                asset_version="v1",
            ),
            config,
        )
        self.assertEqual("cnr-cbr", config.repository_owner)

    def test_missing_unknown_and_invalid_fields_are_rejected(self) -> None:
        cases = {
            "missing": VALID_SECTION.replace('asset_version = "v1"\n', ""),
            "unknown": VALID_SECTION + 'extra = "no"\n',
            "repository": VALID_SECTION.replace(
                "cnr-cbr/go-readme-sandbox",
                "missing-slash",
                1,
            ),
            "profile_scheme": VALID_SECTION.replace("https://", "http://"),
            "profile_query": VALID_SECTION.replace(
                "go-readme-sandbox\"\naccepting",
                'go-readme-sandbox?x=1"\naccepting',
            ),
            "accepting_moves": VALID_SECTION.replace(
                "accepting_moves = true",
                'accepting_moves = "true"',
            ),
            "asset_version": VALID_SECTION.replace(
                'asset_version = "v1"',
                'asset_version = "bad/version"',
            ),
        }

        for name, content in cases.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "pyproject.toml"
                path.write_text(content, encoding="utf-8")
                with self.assertRaises(ConfigError):
                    load_project_config(path)

    def test_missing_configuration_section_and_malformed_toml_are_rejected(self) -> None:
        for content in ("[project]\nname = \"readme-go\"\n", "[tool.readme-go\n"):
            with self.subTest(content=content), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "pyproject.toml"
                path.write_text(content, encoding="utf-8")
                with self.assertRaises(ConfigError):
                    load_project_config(path)


if __name__ == "__main__":
    unittest.main()
