from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


CONFIG_FIELDS = frozenset(
    {"repository", "profile_url", "accepting_moves", "asset_version"}
)
OWNER_PATTERN = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?"
REPOSITORY_PATTERN = re.compile(
    rf"(?P<owner>{OWNER_PATTERN})/(?P<name>[A-Za-z0-9._-]{{1,100}})\Z"
)
ASSET_VERSION_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}\Z")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ProjectConfig:
    repository: str
    profile_url: str
    accepting_moves: bool
    asset_version: str

    def __post_init__(self) -> None:
        if (
            not isinstance(self.repository, str)
            or REPOSITORY_PATTERN.fullmatch(self.repository) is None
        ):
            raise ConfigError("invalid repository slug")
        if not _valid_https_url(self.profile_url):
            raise ConfigError("profile URL must be an absolute HTTPS URL")
        if not isinstance(self.accepting_moves, bool):
            raise ConfigError("accepting_moves must be boolean")
        if (
            not isinstance(self.asset_version, str)
            or ASSET_VERSION_PATTERN.fullmatch(self.asset_version) is None
        ):
            raise ConfigError("invalid asset version")

    @property
    def repository_owner(self) -> str:
        return self.repository.split("/", 1)[0]


def _valid_https_url(value: object) -> bool:
    if not isinstance(value, str) or any(character.isspace() for character in value):
        return False
    parsed = urlsplit(value)
    return (
        parsed.scheme == "https"
        and parsed.hostname is not None
        and parsed.username is None
        and parsed.password is None
        and not parsed.query
        and not parsed.fragment
    )


def load_project_config(path: Path) -> ProjectConfig:
    try:
        with path.open("rb") as stream:
            document = tomllib.load(stream)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"cannot load project configuration: {path}") from error

    tool = document.get("tool")
    section = tool.get("readme-go") if isinstance(tool, dict) else None
    if not isinstance(section, dict):
        raise ConfigError("missing [tool.readme-go] configuration")

    fields = frozenset(section)
    if fields != CONFIG_FIELDS:
        missing = sorted(CONFIG_FIELDS - fields)
        unknown = sorted(fields - CONFIG_FIELDS)
        details = []
        if missing:
            details.append(f"missing: {', '.join(missing)}")
        if unknown:
            details.append(f"unknown: {', '.join(unknown)}")
        raise ConfigError("invalid configuration fields (" + "; ".join(details) + ")")

    try:
        return ProjectConfig(**section)
    except TypeError as error:
        raise ConfigError("invalid configuration value types") from error
