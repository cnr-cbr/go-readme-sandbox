from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

from .application import (
    ApplicationError,
    OutputPlan,
    build_transition_output_plan,
    write_output_plan,
)
from .archive import ArchiveError, build_terminal_archive, start_new_game
from .assets import expected_assets
from .board_spec import board_spec
from .config import (
    ConfigError,
    ProjectConfig,
    load_project_config,
    serialize_project_config,
    validate_game_config,
)
from .model import GameRecord, GameStatus, Stone
from .rendering import (
    END_MARKER,
    START_MARKER,
    InvalidReadmeMarkers,
    RenderingError,
    build_render_plan,
    render_game_section,
    replace_readme_section,
    stale_render_paths,
)
from .state import (
    AcceptedStateTransition,
    InvalidState,
    ReplayedGame,
    append_owner_resignation,
    load_game_state,
    replay_game,
    serialize_game_state,
)


CONFIG_PATH = "readme-go.toml"
STATE_PATH = "game/current.json"
README_PATH = "README.md"
ASSET_ROOT = "assets/readme-go/v1"


class OperationCode(str, Enum):
    CONFIGURATION_MISMATCH = "configuration_mismatch"
    EXISTING_ASSETS = "existing_assets"
    EXISTING_STATE = "existing_state"
    INVALID_INSTALLATION = "invalid_installation"
    INVALID_README_MARKERS = "invalid_readme_markers"
    MISSING_README = "missing_readme"


class OperationError(RuntimeError):
    def __init__(self, code: OperationCode | str) -> None:
        value = code.value if isinstance(code, OperationCode) else code
        super().__init__(value)
        self.code = value


@dataclass(frozen=True, slots=True)
class Installation:
    config: ProjectConfig
    record: GameRecord
    game: ReplayedGame


def _read_readme(root: Path) -> bytes:
    try:
        return (root / README_PATH).read_bytes()
    except OSError as error:
        raise OperationError(OperationCode.MISSING_README) from error


def _contains_files(path: Path) -> bool:
    if path.is_symlink():
        return True
    if not path.exists():
        return False
    try:
        return any(
            child.is_symlink() or not child.is_dir()
            for child in path.rglob("*")
        )
    except OSError as error:
        raise OperationError(
            OperationCode.INVALID_INSTALLATION
        ) from error


def _with_marker_pair(content: bytes) -> bytes:
    has_start_text = b"README_GO:START" in content
    has_end_text = b"README_GO:END" in content
    if not has_start_text and not has_end_text:
        if not content:
            separator = b""
        elif content.endswith(b"\n\n"):
            separator = b""
        elif content.endswith(b"\n"):
            separator = b"\n"
        else:
            separator = b"\n\n"
        return (
            content
            + separator
            + START_MARKER
            + b"\n"
            + END_MARKER
            + b"\n"
        )
    return content


def _rendered_readme(
    content: bytes,
    record: GameRecord,
    config: ProjectConfig,
) -> bytes:
    try:
        return replace_readme_section(
            content,
            render_game_section(replay_game(record), config),
        )
    except InvalidReadmeMarkers as error:
        raise OperationError(
            OperationCode.INVALID_README_MARKERS
        ) from error
    except RenderingError as error:
        raise OperationError(
            OperationCode.INVALID_INSTALLATION
        ) from error


def _write_plan(
    root: Path,
    plan: OutputPlan,
    allowed_paths: frozenset[str],
) -> None:
    try:
        write_output_plan(
            root,
            plan,
            allowed_paths=allowed_paths,
        )
    except ApplicationError as error:
        raise OperationError(error.code.value) from error


def _load_installation(root: Path) -> Installation:
    try:
        config = load_project_config(root / CONFIG_PATH)
        record = load_game_state(
            root / STATE_PATH,
            config.repository_owner,
        )
        validate_game_config(config, record)
        game = replay_game(record)
    except (ConfigError, InvalidState) as error:
        raise OperationError(
            OperationCode.INVALID_INSTALLATION
        ) from error
    return Installation(config=config, record=record, game=game)


def _record_output_plan(
    root: Path,
    record: GameRecord,
    config: ProjectConfig,
) -> OutputPlan:
    try:
        validate_game_config(config, record)
        state = serialize_game_state(record, config.repository_owner)
        readme = _rendered_readme(
            _read_readme(root),
            record,
            config,
        )
    except (ConfigError, InvalidState) as error:
        raise OperationError(
            OperationCode.INVALID_INSTALLATION
        ) from error
    return OutputPlan(
        files={
            STATE_PATH: state,
            README_PATH: readme,
        }
    )


def initialize_installation(
    root: Path,
    game_id: str,
    *,
    board_size: int | None = None,
    komi: str | None = None,
) -> Installation:
    if not isinstance(root, Path) or not root.is_dir():
        raise OperationError(OperationCode.INVALID_INSTALLATION)
    try:
        config = load_project_config(root / CONFIG_PATH)
    except ConfigError as error:
        raise OperationError(
            OperationCode.INVALID_INSTALLATION
        ) from error
    if (
        board_size is not None
        and board_size != config.board_size
    ) or (komi is not None and komi != config.komi):
        raise OperationError(OperationCode.CONFIGURATION_MISMATCH)

    if _contains_files(root / "game"):
        raise OperationError(OperationCode.EXISTING_STATE)
    if _contains_files(root / "assets" / "readme-go"):
        raise OperationError(OperationCode.EXISTING_ASSETS)

    try:
        record = GameRecord(
            schema_version=config.schema_version,
            game_id=game_id,
            ruleset=config.ruleset,
            board_size=config.board_size,
            komi=config.komi,
        )
        readme = _rendered_readme(
            _with_marker_pair(_read_readme(root)),
            record,
            config,
        )
        state = serialize_game_state(
            record,
            config.repository_owner,
        )
    except (InvalidState, ValueError) as error:
        raise OperationError(
            OperationCode.INVALID_INSTALLATION
        ) from error

    spec = board_spec(config.board_size)
    asset_prefix = f"{ASSET_ROOT}/{spec.cell_size}"
    files: dict[str, bytes] = {
        README_PATH: readme,
        STATE_PATH: state,
    }
    files.update(
        {
            f"{asset_prefix}/{filename}": content
            for filename, content in expected_assets(
                spec.cell_size
            ).items()
        }
    )
    plan = OutputPlan(files=files)
    _write_plan(
        root,
        plan,
        frozenset(files),
    )
    return Installation(
        config=config,
        record=record,
        game=replay_game(record),
    )


def set_accepting_moves(
    root: Path,
    accepting_moves: bool,
) -> Installation:
    installation = _load_installation(root)
    config = replace(
        installation.config,
        accepting_moves=accepting_moves,
    )
    readme = _rendered_readme(
        _read_readme(root),
        installation.record,
        config,
    )
    files = {
        CONFIG_PATH: serialize_project_config(config),
        README_PATH: readme,
    }
    _write_plan(
        root,
        OutputPlan(files=files),
        frozenset(files),
    )
    return Installation(
        config=config,
        record=installation.record,
        game=installation.game,
    )


def resign_game(
    root: Path,
    *,
    game_id: str,
    confirm_color: Stone,
) -> Installation:
    installation = _load_installation(root)
    transition = append_owner_resignation(
        installation.record,
        repository_owner=installation.config.repository_owner,
        confirm_game=game_id,
        confirm_color=confirm_color,
    )
    if not isinstance(transition, AcceptedStateTransition):
        raise OperationError(transition.code.value)

    plan = build_transition_output_plan(
        root,
        transition,
        installation.config,
    )
    archive_root = f"game/archive/{transition.record.game_id}"
    allowed = frozenset(
        {
            README_PATH,
            STATE_PATH,
            f"{archive_root}.json",
            f"{archive_root}.sgf",
        }
    )
    _write_plan(root, plan, allowed)
    return Installation(
        config=installation.config,
        record=transition.record,
        game=transition.game,
    )


def _archive_files(root: Path) -> dict[str, bytes]:
    directory = root / "game" / "archive"
    if not directory.exists():
        return {}
    try:
        if any(path.is_symlink() for path in directory.rglob("*")):
            raise OperationError(OperationCode.INVALID_INSTALLATION)
        return {
            path.relative_to(root).as_posix(): path.read_bytes()
            for path in directory.rglob("*")
            if path.is_file()
        }
    except OSError as error:
        raise OperationError(
            OperationCode.INVALID_INSTALLATION
        ) from error


def new_game(root: Path, game_id: str) -> Installation:
    installation = _load_installation(root)
    try:
        record = start_new_game(
            installation.record,
            game_id,
            installation.config.repository_owner,
            _archive_files(root),
        )
    except ArchiveError as error:
        raise OperationError(error.code.value) from error

    plan = _record_output_plan(root, record, installation.config)
    _write_plan(
        root,
        plan,
        frozenset({README_PATH, STATE_PATH}),
    )
    return Installation(
        config=installation.config,
        record=record,
        game=replay_game(record),
    )


def validate_installation(root: Path) -> Installation:
    installation = _load_installation(root)
    config = installation.config
    record = installation.record
    try:
        canonical_state = serialize_game_state(
            record,
            config.repository_owner,
        )
        if (root / STATE_PATH).read_bytes() != canonical_state:
            raise OperationError(OperationCode.INVALID_INSTALLATION)

        spec = board_spec(config.board_size)
        expected = expected_assets(spec.cell_size)
        directory = root / ASSET_ROOT / str(spec.cell_size)
        actual: dict[str, bytes] = {}
        for path in directory.rglob("*"):
            if path.is_symlink() or not path.is_file():
                if path.is_symlink():
                    raise OperationError(
                        OperationCode.INVALID_INSTALLATION
                    )
                continue
            relative = path.relative_to(directory).as_posix()
            actual[relative] = path.read_bytes()
        if actual != expected:
            raise OperationError(OperationCode.INVALID_INSTALLATION)

        render_plan = build_render_plan(root)
        if stale_render_paths(root, render_plan):
            raise OperationError(OperationCode.INVALID_INSTALLATION)

        if installation.game.status is not GameStatus.ACTIVE:
            terminal = build_terminal_archive(
                record,
                config.repository_owner,
            )
            for relative_path, content in terminal.files.items():
                if (root / relative_path).read_bytes() != content:
                    raise OperationError(
                        OperationCode.INVALID_INSTALLATION
                    )
    except OperationError:
        raise
    except (OSError, ConfigError, InvalidState, ValueError) as error:
        raise OperationError(
            OperationCode.INVALID_INSTALLATION
        ) from error
    return installation
