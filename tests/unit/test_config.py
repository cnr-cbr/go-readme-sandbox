from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from readme_go.config import (
    ConfigError,
    ProjectConfig,
    load_project_config,
    serialize_project_config,
    validate_game_config,
)
from readme_go.model import GameRecord


VALID_CONFIG = """\
schema_version = 1
repository = "cnr-cbr/go-readme-sandbox"
board_size = 13
komi = "7.5"
ruleset = "readme-go-area-psk-v1"
accepting_moves = true
"""


class ProjectConfigTests(unittest.TestCase):
    def test_repository_file_loads_exact_typed_configuration(self) -> None:
        config = load_project_config(Path("readme-go.toml"))

        self.assertEqual(
            ProjectConfig(
                schema_version=1,
                repository="cnr-cbr/go-readme-sandbox",
                board_size=9,
                komi="7.5",
                ruleset="readme-go-area-psk-v1",
                accepting_moves=True,
            ),
            config,
        )
        self.assertEqual("cnr-cbr", config.repository_owner)

    def test_all_supported_board_sizes_are_accepted(self) -> None:
        for size in (9, 13, 19):
            with self.subTest(size=size):
                config = ProjectConfig(
                    schema_version=1,
                    repository="owner/repository",
                    board_size=size,
                    komi="7.5",
                    ruleset="readme-go-area-psk-v1",
                    accepting_moves=True,
                )
                self.assertEqual(config.board_size, size)

    def test_missing_unknown_and_invalid_fields_are_rejected(self) -> None:
        cases = {
            "missing": VALID_CONFIG.replace(
                "accepting_moves = true\n",
                "",
            ),
            "unknown": VALID_CONFIG + 'extra = "no"\n',
            "schema": VALID_CONFIG.replace(
                "schema_version = 1",
                "schema_version = 2",
            ),
            "repository": VALID_CONFIG.replace(
                "cnr-cbr/go-readme-sandbox",
                "missing-slash",
            ),
            "board_size": VALID_CONFIG.replace(
                "board_size = 13",
                "board_size = 11",
            ),
            "komi": VALID_CONFIG.replace(
                'komi = "7.5"',
                'komi = "7.0"',
            ),
            "ruleset": VALID_CONFIG.replace(
                "readme-go-area-psk-v1",
                "other",
            ),
            "accepting_moves": VALID_CONFIG.replace(
                "accepting_moves = true",
                'accepting_moves = "true"',
            ),
            "nested_section": "[readme-go]\n" + VALID_CONFIG,
        }

        for name, content in cases.items():
            with (
                self.subTest(name=name),
                tempfile.TemporaryDirectory() as directory,
            ):
                path = Path(directory) / "readme-go.toml"
                path.write_text(content, encoding="utf-8")
                with self.assertRaises(ConfigError):
                    load_project_config(path)

    def test_missing_file_and_malformed_toml_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(ConfigError):
                load_project_config(root / "missing.toml")

            path = root / "readme-go.toml"
            path.write_text("schema_version = [\n", encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_project_config(path)

    def test_state_must_match_installation_settings(self) -> None:
        config = ProjectConfig(
            schema_version=1,
            repository="owner/repository",
            board_size=13,
            komi="7.5",
            ruleset="readme-go-area-psk-v1",
            accepting_moves=True,
        )
        validate_game_config(
            config,
            GameRecord("game-001", 13, "7.5"),
        )

        mismatches = (
            GameRecord("game-001", 9, "7.5"),
            GameRecord("game-001", 13, "6.5"),
        )
        for record in mismatches:
            with self.subTest(record=record):
                with self.assertRaises(ConfigError):
                    validate_game_config(config, record)

    def test_configuration_serialization_is_canonical_and_round_trips(
        self,
    ) -> None:
        config = ProjectConfig(
            schema_version=1,
            repository="owner/repository",
            board_size=19,
            komi="6.5",
            ruleset="readme-go-area-psk-v1",
            accepting_moves=False,
        )
        expected = (
            b"schema_version = 1\n"
            b'repository = "owner/repository"\n'
            b"board_size = 19\n"
            b'komi = "6.5"\n'
            b'ruleset = "readme-go-area-psk-v1"\n'
            b"accepting_moves = false\n"
        )

        self.assertEqual(serialize_project_config(config), expected)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "readme-go.toml"
            path.write_bytes(expected)
            self.assertEqual(load_project_config(path), config)


if __name__ == "__main__":
    unittest.main()
