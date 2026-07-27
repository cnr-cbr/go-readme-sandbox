from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from readme_go.config import (
    ProjectConfig,
    load_project_config,
    serialize_project_config,
)
from readme_go.model import GameStatus, Stone
from readme_go.operations import (
    OperationError,
    initialize_installation,
    new_game,
    resign_game,
    set_accepting_moves,
    validate_installation,
)
from readme_go.rendering import END_MARKER, START_MARKER
from readme_go.state import load_game_state


REPOSITORY = "cnr-cbr/readme-go-fixture"
OWNER = "cnr-cbr"


def project_config(
    *,
    board_size: int = 13,
    accepting_moves: bool = True,
) -> ProjectConfig:
    return ProjectConfig(
        schema_version=1,
        repository=REPOSITORY,
        board_size=board_size,
        komi="7.5",
        ruleset="readme-go-area-psk-v1",
        accepting_moves=accepting_moves,
    )


def prepare_root(
    root: Path,
    readme: bytes,
    *,
    board_size: int = 13,
) -> None:
    (root / "readme-go.toml").write_bytes(
        serialize_project_config(
            project_config(board_size=board_size)
        )
    )
    (root / "README.md").write_bytes(readme)


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


class InitializationTests(unittest.TestCase):
    def test_initialization_appends_markers_and_native_assets(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = b"# Profile\r\n\r\nPersonal bytes: \xff"
            prepare_root(root, original, board_size=13)

            installation = initialize_installation(
                root,
                "game-001",
                board_size=13,
                komi="7.5",
            )

            readme = (root / "README.md").read_bytes()
            self.assertTrue(readme.startswith(original + b"\n\n"))
            self.assertEqual(readme.count(START_MARKER), 1)
            self.assertEqual(readme.count(END_MARKER), 1)
            self.assertEqual(installation.record.board_size, 13)
            self.assertEqual(installation.record.revision, 0)
            assets = tuple(
                (
                    root
                    / "assets"
                    / "readme-go"
                    / "v1"
                    / "24"
                ).glob("*.png")
            )
            self.assertEqual(len(assets), 50)
            self.assertFalse(
                (
                    root
                    / "assets"
                    / "readme-go"
                    / "v1"
                    / "30"
                ).exists()
            )
            self.assertEqual(
                validate_installation(root).record,
                installation.record,
            )

    def test_existing_valid_markers_preserve_outside_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = (
                b"prefix\r\n"
                + START_MARKER
                + b"\r\nold\r\n"
                + END_MARKER
                + b"\r\nsuffix\xff"
            )
            prepare_root(root, source, board_size=9)

            initialize_installation(root, "game-001")

            readme = (root / "README.md").read_bytes()
            self.assertTrue(
                readme.startswith(
                    b"prefix\r\n" + START_MARKER + b"\r\n"
                )
            )
            self.assertTrue(
                readme.endswith(END_MARKER + b"\r\nsuffix\xff")
            )

    def test_malformed_markers_are_rejected_without_writes(self) -> None:
        cases = (
            START_MARKER + b"\n",
            END_MARKER + b"\n" + START_MARKER + b"\n",
            START_MARKER
            + b"\n"
            + START_MARKER
            + b"\n"
            + END_MARKER
            + b"\n",
            b"<!-- README_GO:START-->\n",
        )
        for content in cases:
            with (
                self.subTest(content=content),
                tempfile.TemporaryDirectory() as directory,
            ):
                root = Path(directory)
                prepare_root(root, content)
                before = snapshot(root)

                with self.assertRaises(OperationError) as raised:
                    initialize_installation(root, "game-001")

                self.assertEqual(
                    raised.exception.code,
                    "invalid_readme_markers",
                )
                self.assertEqual(snapshot(root), before)

    def test_existing_state_or_assets_are_rejected_without_writes(self) -> None:
        for collision, expected_code in (
            ("game/current.json", "existing_state"),
            (
                "assets/readme-go/v1/24/unexpected.png",
                "existing_assets",
            ),
        ):
            with (
                self.subTest(collision=collision),
                tempfile.TemporaryDirectory() as directory,
            ):
                root = Path(directory)
                prepare_root(root, b"# Profile\n")
                target = root / collision
                target.parent.mkdir(parents=True)
                target.write_bytes(b"existing")
                before = snapshot(root)

                with self.assertRaises(OperationError) as raised:
                    initialize_installation(root, "game-001")

                self.assertEqual(raised.exception.code, expected_code)
                self.assertEqual(snapshot(root), before)

    def test_initialize_confirmations_must_match_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prepare_root(root, b"# Profile\n", board_size=13)
            before = snapshot(root)

            for confirmations in (
                {"board_size": 19},
                {"komi": "6.5"},
            ):
                with self.subTest(confirmations=confirmations):
                    with self.assertRaises(OperationError) as raised:
                        initialize_installation(
                            root,
                            "game-001",
                            **confirmations,
                        )
                    self.assertEqual(
                        raised.exception.code,
                        "configuration_mismatch",
                    )
                    self.assertEqual(snapshot(root), before)


class OwnerOperationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        prepare_root(self.root, b"# Profile\n", board_size=13)
        initialize_installation(self.root, "game-001")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_pause_and_resume_update_config_and_render_together(self) -> None:
        paused = set_accepting_moves(self.root, False)

        self.assertFalse(paused.config.accepting_moves)
        self.assertFalse(
            load_project_config(
                self.root / "readme-go.toml"
            ).accepting_moves
        )
        readme = (self.root / "README.md").read_bytes()
        self.assertIn(b"temporarily paused", readme)
        self.assertNotIn(b"/issues/new?", readme)
        validate_installation(self.root)

        resumed = set_accepting_moves(self.root, True)

        self.assertTrue(resumed.config.accepting_moves)
        self.assertIn(
            b"/issues/new?",
            (self.root / "README.md").read_bytes(),
        )
        validate_installation(self.root)

    def test_resignation_requires_exact_game_and_color(self) -> None:
        before = snapshot(self.root)

        for game_id, color in (
            ("other-game", Stone.BLACK),
            ("game-001", Stone.WHITE),
        ):
            with self.subTest(game_id=game_id, color=color):
                with self.assertRaises(OperationError) as raised:
                    resign_game(
                        self.root,
                        game_id=game_id,
                        confirm_color=color,
                    )
                self.assertEqual(
                    raised.exception.code,
                    "owner_confirmation_mismatch",
                )
                self.assertEqual(snapshot(self.root), before)

    def test_resign_then_new_game_preserves_verified_archive_and_settings(
        self,
    ) -> None:
        resigned = resign_game(
            self.root,
            game_id="game-001",
            confirm_color=Stone.BLACK,
        )

        self.assertEqual(resigned.game.status, GameStatus.RESIGNED)
        archive_json = (
            self.root / "game" / "archive" / "game-001.json"
        ).read_bytes()
        archive_sgf = (
            self.root / "game" / "archive" / "game-001.sgf"
        ).read_bytes()
        validate_installation(self.root)

        fresh = new_game(self.root, "game-002")

        self.assertEqual(fresh.game.status, GameStatus.ACTIVE)
        self.assertEqual(fresh.record.revision, 0)
        self.assertEqual(fresh.record.board_size, 13)
        self.assertEqual(fresh.record.komi, "7.5")
        self.assertEqual(
            fresh.record.ruleset,
            "readme-go-area-psk-v1",
        )
        self.assertEqual(
            (
                self.root / "game" / "archive" / "game-001.json"
            ).read_bytes(),
            archive_json,
        )
        self.assertEqual(
            (
                self.root / "game" / "archive" / "game-001.sgf"
            ).read_bytes(),
            archive_sgf,
        )
        validate_installation(self.root)

    def test_new_game_rejects_changed_terminal_archive(self) -> None:
        resign_game(
            self.root,
            game_id="game-001",
            confirm_color=Stone.BLACK,
        )
        archive = self.root / "game" / "archive" / "game-001.sgf"
        archive.write_bytes(archive.read_bytes() + b"changed")
        before = snapshot(self.root)

        with self.assertRaises(OperationError) as raised:
            new_game(self.root, "game-002")

        self.assertEqual(raised.exception.code, "archive_mismatch")
        self.assertEqual(snapshot(self.root), before)

    def test_validation_detects_state_asset_and_readme_corruption(self) -> None:
        mutations = (
            (
                "state",
                self.root / "game" / "current.json",
                b"{}\n",
            ),
            (
                "asset",
                self.root
                / "assets"
                / "readme-go"
                / "v1"
                / "24"
                / "star-empty.png",
                b"not a png",
            ),
            (
                "readme",
                self.root / "README.md",
                b"stale readme",
            ),
        )

        for name, target, replacement in mutations:
            with self.subTest(name=name):
                original = target.read_bytes()
                target.write_bytes(replacement)
                try:
                    with self.assertRaises(OperationError) as raised:
                        validate_installation(self.root)
                    self.assertEqual(
                        raised.exception.code,
                        "invalid_installation",
                    )
                finally:
                    target.write_bytes(original)
                validate_installation(self.root)


if __name__ == "__main__":
    unittest.main()
