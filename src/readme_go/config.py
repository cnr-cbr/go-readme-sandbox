from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .board_spec import BoardSpecError, board_spec
from .model import (
    GameRecord,
    ModelError,
    RULESET,
    SCHEMA_VERSION,
    canonical_komi,
)


CONFIG_FIELDS = frozenset(
    {
        "schema_version",
        "repository",
        "board_size",
        "komi",
        "ruleset",
        "accepting_moves",
    }
)
OWNER_PATTERN = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?"
REPOSITORY_PATTERN = re.compile(
    rf"(?P<owner>{OWNER_PATTERN})/(?P<name>[A-Za-z0-9._-]{{1,100}})\Z"
)


class ConfigError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ProjectConfig:
    schema_version: int
    repository: str
    board_size: int
    komi: str
    ruleset: str
    accepting_moves: bool

    def __post_init__(self) -> None:
        if (
            isinstance(self.schema_version, bool)
            or self.schema_version != SCHEMA_VERSION
        ):
            raise ConfigError("unsupported configuration schema version")
        if (
            not isinstance(self.repository, str)
            or REPOSITORY_PATTERN.fullmatch(self.repository) is None
        ):
            raise ConfigError("invalid repository slug")
        try:
            board_spec(self.board_size)
        except BoardSpecError as error:
            raise ConfigError(str(error)) from error
        try:
            canonical_komi(self.komi)
        except ModelError as error:
            raise ConfigError(str(error)) from error
        if self.ruleset != RULESET:
            raise ConfigError("unsupported ruleset")
        if not isinstance(self.accepting_moves, bool):
            raise ConfigError("accepting_moves must be boolean")

    @property
    def repository_owner(self) -> str:
        return self.repository.split("/", 1)[0]


def validate_game_config(
    config: ProjectConfig,
    record: GameRecord,
) -> None:
    if not isinstance(config, ProjectConfig) or not isinstance(
        record,
        GameRecord,
    ):
        raise ConfigError("configuration validation requires a game record")
    if (
        record.schema_version != config.schema_version
        or record.board_size != config.board_size
        or record.komi != config.komi
        or record.ruleset != config.ruleset
    ):
        raise ConfigError("game state does not match project configuration")


def serialize_project_config(config: ProjectConfig) -> bytes:
    if not isinstance(config, ProjectConfig):
        raise ConfigError("serialization requires project configuration")
    accepting_moves = "true" if config.accepting_moves else "false"
    document = (
        f"schema_version = {config.schema_version}\n"
        f'repository = "{config.repository}"\n'
        f"board_size = {config.board_size}\n"
        f'komi = "{config.komi}"\n'
        f'ruleset = "{config.ruleset}"\n'
        f"accepting_moves = {accepting_moves}\n"
    )
    return document.encode("utf-8")


def load_project_config(path: Path) -> ProjectConfig:
    try:
        with path.open("rb") as stream:
            document = tomllib.load(stream)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"cannot load project configuration: {path}") from error

    if not isinstance(document, dict):
        raise ConfigError("configuration must be a TOML document")
    fields = frozenset(document)
    if fields != CONFIG_FIELDS:
        missing = sorted(CONFIG_FIELDS - fields)
        unknown = sorted(fields - CONFIG_FIELDS)
        details = []
        if missing:
            details.append(f"missing: {', '.join(missing)}")
        if unknown:
            details.append(f"unknown: {', '.join(unknown)}")
        raise ConfigError(
            "invalid configuration fields (" + "; ".join(details) + ")"
        )

    try:
        return ProjectConfig(**document)
    except TypeError as error:
        raise ConfigError("invalid configuration value types") from error
