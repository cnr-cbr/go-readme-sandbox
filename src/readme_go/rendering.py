from __future__ import annotations

from dataclasses import dataclass
import html
from pathlib import Path
import re
from urllib.parse import urlencode

from .board_spec import BoardSpec, board_spec
from .config import (
    ProjectConfig,
    load_project_config,
    validate_game_config,
)
from .coordinates import Point, format_coordinate
from .model import (
    GameStatus,
    Move,
    Pass,
    Resign,
    Stone,
)
from .rules import AcceptedMove, apply_move
from .scoring import format_half_points
from .state import ReplayedGame, load_game_state, replay_game


ASSET_VERSION = "v1"
START_MARKER = b"<!-- README_GO:START -->"
END_MARKER = b"<!-- README_GO:END -->"


class RenderingError(ValueError):
    pass


class InvalidReadmeMarkers(RenderingError):
    pass


@dataclass(frozen=True, slots=True)
class RenderPlan:
    readme: bytes

    @property
    def files(self) -> dict[str, bytes]:
        return {"README.md": self.readme}


def _require_render_inputs(
    game: ReplayedGame,
    config: ProjectConfig,
) -> None:
    if not isinstance(game, ReplayedGame):
        raise RenderingError("rendering requires a replayed game")
    if not isinstance(config, ProjectConfig):
        raise RenderingError("rendering requires project configuration")
    try:
        validate_game_config(config, game.record)
    except ValueError as error:
        raise RenderingError(str(error)) from error


def _geometry(point: Point, spec: BoardSpec) -> str:
    last = spec.size - 1
    if point.row == 0 and point.column == 0:
        return "corner_nw"
    if point.row == 0 and point.column == last:
        return "corner_ne"
    if point.row == last and point.column == 0:
        return "corner_sw"
    if point.row == last and point.column == last:
        return "corner_se"
    if point.row == 0:
        return "edge_n"
    if point.column == last:
        return "edge_e"
    if point.row == last:
        return "edge_s"
    if point.column == 0:
        return "edge_w"
    if (point.row, point.column) in spec.star_points:
        return "star"
    return "interior"


def _asset_filename(geometry: str, content: str) -> str:
    return f"{geometry}-{content}.png"


def _image(source: str, alt: str, cell_size: int) -> str:
    return (
        f'<img src="{html.escape(source, quote=True)}" '
        f'alt="{html.escape(alt, quote=True)}" '
        f'width="{cell_size}" height="{cell_size}" align="top">'
    )


def _markdown_text(value: str) -> str:
    escaped = html.escape(value, quote=False)
    for character in "\\`*_[]()<>#+|!":
        escaped = escaped.replace(character, f"\\{character}")
    return escaped


def issue_url(
    command: Move | Pass,
    game: ReplayedGame,
    config: ProjectConfig,
) -> str:
    _require_render_inputs(game, config)
    if game.status is not GameStatus.ACTIVE:
        raise RenderingError("terminal games have no public command URLs")

    if isinstance(command, Move):
        coordinate = format_coordinate(command.point, game.record.board_size)
        command_text = f"move {coordinate}"
        title = f"[README Go] Move {coordinate}"
        instruction = (
            "Submit this issue unchanged to play the move shown above."
        )
    elif isinstance(command, Pass):
        command_text = "pass"
        title = "[README Go] Pass"
        instruction = "Submit this issue unchanged to pass."
    else:
        raise RenderingError("unsupported public rendering command")

    body = (
        "<!-- README_GO_COMMAND_V1 -->\n"
        f"command: {command_text}\n"
        f"game: {game.record.game_id}\n"
        f"revision: {game.revision}\n"
        "<!-- /README_GO_COMMAND_V1 -->\n\n"
        f"{instruction}"
    )
    target = f"https://github.com/{config.repository}/issues/new"
    return f"{target}?{urlencode({'title': title, 'body': body})}"


def legal_points(game: ReplayedGame) -> frozenset[Point]:
    if not isinstance(game, ReplayedGame):
        raise RenderingError("legality rendering requires a replayed game")
    if game.status is not GameStatus.ACTIVE:
        return frozenset()
    points: set[Point] = set()
    for row in range(game.position.board.size):
        for column in range(game.position.board.size):
            point = Point(row=row, column=column)
            if game.position.board.at(point) is not None:
                continue
            if isinstance(apply_move(game.position, Move(point)), AcceptedMove):
                points.add(point)
    return frozenset(points)


def render_board(game: ReplayedGame, config: ProjectConfig) -> str:
    _require_render_inputs(game, config)
    spec = board_spec(game.record.board_size)
    size = spec.size
    interactive = (
        game.status is GameStatus.ACTIVE and config.accepting_moves
    )
    playable = legal_points(game) if interactive else frozenset()
    asset_root = (
        f"assets/readme-go/{ASSET_VERSION}/{spec.cell_size}"
    )
    lines: list[str] = []

    for row in range(size):
        cells: list[str] = []
        for column in range(size):
            point = Point(row=row, column=column)
            coordinate = format_coordinate(point, size)
            stone = game.position.board.at(point)
            geometry = _geometry(point, spec)

            if stone is not None:
                color = "black" if stone is Stone.BLACK else "white"
                last = point == game.position.last_move
                content = color + ("_last" if last else "")
                description = "Black" if stone is Stone.BLACK else "White"
                suffix = "; last move" if last else ""
                alt = f"{description} stone at {coordinate}{suffix}"
                image = _image(
                    f"{asset_root}/{_asset_filename(geometry, content)}",
                    alt,
                    spec.cell_size,
                )
                cells.append(image)
                continue

            image_source = (
                f"{asset_root}/{_asset_filename(geometry, 'empty')}"
            )
            if point in playable:
                color = (
                    "Black"
                    if game.position.to_play is Stone.BLACK
                    else "White"
                )
                image = _image(
                    image_source,
                    f"Play {color} at {coordinate}",
                    spec.cell_size,
                )
                target = html.escape(
                    issue_url(Move(point), game, config),
                    quote=True,
                )
                cells.append(f'<a href="{target}">{image}</a>')
            else:
                alt = (
                    f"Unavailable point {coordinate}"
                    if interactive
                    else f"Empty point {coordinate}"
                )
                cells.append(_image(image_source, alt, spec.cell_size))
        lines.append("".join(cells) + "<br>")

    return "\n".join(lines)


def _last_action_text(game: ReplayedGame) -> str:
    accepted = game.last_action
    if accepted is None:
        return "No actions have been accepted yet."
    actor = _markdown_text(accepted.actor_login)
    if isinstance(accepted.command, Move):
        coordinate = format_coordinate(
            accepted.command.point,
            game.record.board_size,
        )
        return f"Last action: @{actor} played {coordinate}."
    if isinstance(accepted.command, Pass):
        return f"Last action: @{actor} passed."
    if isinstance(accepted.command, Resign):
        return f"Last action: owner @{actor} resigned."
    raise RenderingError("unsupported last action")


def _archive_links(game: ReplayedGame) -> str:
    root = f"game/archive/{game.record.game_id}"
    return f"[Canonical JSON]({root}.json) · [SGF]({root}.sgf)"


def _rules_details(game: ReplayedGame) -> str:
    record = game.record
    return "\n".join(
        [
            "<details>",
            "<summary>Rules and technical details</summary>",
            "",
            (
                f"This {record.board_size}×{record.board_size} game uses "
                f"area scoring, {record.komi} komi, prohibited suicide, "
                "and positional superko. Every stone remaining after two "
                "passes is treated as alive; capture dead stones before "
                "finishing."
            ),
            "",
            f"Ruleset: `{record.ruleset}`.",
            "",
            "The board is rebuilt from canonical JSON history. Legal links "
            "are generated with the same transition function used to apply "
            "moves.",
            "",
            "</details>",
        ]
    )


def _active_section(game: ReplayedGame, config: ProjectConfig) -> str:
    color = "Black" if game.to_play is Stone.BLACK else "White"
    lines = [
        "## Play Go in this README",
        "",
        "Choose any linked empty intersection to propose the next move.",
        "",
        f"**{color} to play · action {game.revision + 1}**",
        "",
        (
            f"Black captures: {game.position.black_captures} · "
            f"White captures: {game.position.white_captures}"
        ),
        "",
        render_board(game, config),
        "",
        _last_action_text(game),
        "",
    ]

    if not config.accepting_moves:
        lines.extend(
            [
                "**Move acceptance is temporarily paused.**",
                "",
            ]
        )
    elif game.position.consecutive_passes == 1:
        if game.last_action is None:
            raise RenderingError("one-pass state is missing its passer")
        passer = _markdown_text(game.last_action.actor_login)
        lines.extend(
            [
                f"**@{passer} proposed finishing.**",
                "",
                (
                    "> A second pass from another GitHub account ends and "
                    "scores the board exactly as shown. Capture any stones "
                    "you believe are dead before passing."
                ),
                "",
                (
                    "[Confirm finish and score]"
                    f"({issue_url(Pass(), game, config)})"
                ),
                "",
            ]
        )
    else:
        lines.extend(
            [
                (
                    "[Pass / propose finish]"
                    f"({issue_url(Pass(), game, config)})"
                ),
                "",
            ]
        )

    lines.extend(
        [
            (
                "House rule: two consecutive passes from different GitHub "
                "accounts end the game; all remaining stones count as alive."
            ),
            "",
            (
                "[New to Go? Learn the basics on Online-Go]"
                "(https://online-go.com/learn-to-play-go)."
            ),
            "",
            _rules_details(game),
        ]
    )
    return "\n".join(lines) + "\n"


def _finished_section(game: ReplayedGame, config: ProjectConfig) -> str:
    if game.score is None or game.result is None:
        raise RenderingError("finished game is missing its score")
    score = game.score
    lines = [
        "## README Go — finished",
        "",
        f"**{game.result.display_text}**",
        "",
        (
            f"Black: {score.black_stones} stones + "
            f"{score.black_territory} territory = "
            f"{format_half_points(score.black_total_half_points)}"
        ),
        (
            f"White: {score.white_stones} stones + "
            f"{score.white_territory} territory + "
            f"{format_half_points(score.komi_half_points)} komi = "
            f"{format_half_points(score.white_total_half_points)}"
        ),
        "",
        render_board(game, config),
        "",
        _last_action_text(game),
        "",
        _archive_links(game),
    ]
    return "\n".join(lines) + "\n"


def _resigned_section(game: ReplayedGame, config: ProjectConfig) -> str:
    if game.result is None:
        raise RenderingError("resigned game is missing its result")
    lines = [
        "## README Go — resigned",
        "",
        f"**{game.result.display_text}**",
        "",
        "Owner-local resignation ended this game.",
        "",
        render_board(game, config),
        "",
        _last_action_text(game),
        "",
        _archive_links(game),
    ]
    return "\n".join(lines) + "\n"


def render_game_section(
    game: ReplayedGame,
    config: ProjectConfig,
) -> str:
    _require_render_inputs(game, config)
    if game.status is GameStatus.ACTIVE:
        return _active_section(game, config)
    if game.status is GameStatus.FINISHED:
        return _finished_section(game, config)
    if game.status is GameStatus.RESIGNED:
        return _resigned_section(game, config)
    raise RenderingError("unsupported game status")


def _marker_matches(content: bytes, marker: bytes) -> list[re.Match[bytes]]:
    pattern = re.compile(
        rb"(?m)^" + re.escape(marker) + rb"\r?$"
    )
    return list(pattern.finditer(content))


def replace_readme_section(content: bytes, section: str) -> bytes:
    if not isinstance(content, bytes) or not isinstance(section, str):
        raise InvalidReadmeMarkers("README replacement requires bytes and text")
    starts = _marker_matches(content, START_MARKER)
    ends = _marker_matches(content, END_MARKER)
    if len(starts) != 1 or len(ends) != 1:
        raise InvalidReadmeMarkers(
            "README requires exactly one full-line marker pair"
        )

    start = starts[0]
    end = ends[0]
    if start.start() >= end.start():
        raise InvalidReadmeMarkers("README markers are reversed or nested")
    after_start = start.end()
    if content[after_start : after_start + 1] != b"\n":
        raise InvalidReadmeMarkers("README start marker requires a newline")
    after_start += 1

    generated = section.rstrip("\r\n").encode("utf-8") + b"\n"
    return content[:after_start] + generated + content[end.start() :]


def build_render_plan(root: Path) -> RenderPlan:
    if not isinstance(root, Path):
        raise RenderingError("render root must be a path")
    config = load_project_config(root / "readme-go.toml")
    record = load_game_state(
        root / "game" / "current.json",
        config.repository_owner,
    )
    game = replay_game(record)
    try:
        current_readme = (root / "README.md").read_bytes()
    except OSError as error:
        raise RenderingError("unable to read README.md") from error
    return RenderPlan(
        readme=replace_readme_section(
            current_readme,
            render_game_section(game, config),
        )
    )


def stale_render_paths(root: Path, plan: RenderPlan) -> tuple[str, ...]:
    stale: list[str] = []
    for relative_path, expected in plan.files.items():
        path = root / relative_path
        try:
            current = path.read_bytes()
        except OSError:
            current = None
        if current != expected:
            stale.append(relative_path)
    return tuple(sorted(stale))


def write_render_plan(root: Path, plan: RenderPlan) -> None:
    if not isinstance(plan, RenderPlan):
        raise RenderingError("write requires a render plan")
    for relative_path, content in plan.files.items():
        path = root / relative_path
        path.write_bytes(content)
