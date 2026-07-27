from __future__ import annotations

import hashlib
from html import escape, unescape
import json
from pathlib import Path
import re
import unittest
from urllib.parse import parse_qs, urlparse

from readme_go.config import ProjectConfig
from readme_go.coordinates import Point, format_coordinate
from readme_go.model import (
    AcceptedCommand,
    Board,
    CommandSource,
    GameRecord,
    GameStatus,
    Move,
    Pass,
    Position,
    Resign,
    Stone,
)
from readme_go.rendering import (
    issue_url,
    legal_points,
    render_board,
    render_game_section,
)
from readme_go.rules import AcceptedMove, apply_move
from readme_go.state import ReplayedGame, replay_game


CONFIG = ProjectConfig(
    schema_version=1,
    repository="cnr-cbr/go-readme-sandbox",
    board_size=9,
    komi="7.5",
    ruleset="readme-go-area-psk-v1",
    accepting_moves=True,
)
SNAPSHOT_ROOT = Path(__file__).parent / "snapshots"


def issue(
    command: Move | Pass,
    number: int,
    *,
    login: str | None = None,
    actor_id: int | None = None,
) -> AcceptedCommand:
    return AcceptedCommand(
        command=command,
        source=CommandSource.ISSUE,
        actor_login=login or f"player-{number}",
        actor_id=actor_id or 1_000 + number,
        issue_id=2_000 + number,
        issue_number=number,
    )


def owner_resign() -> AcceptedCommand:
    return AcceptedCommand(
        command=Resign(),
        source=CommandSource.OWNER,
        actor_login=CONFIG.repository_owner,
    )


def record(
    *moves: AcceptedCommand,
    board_size: int = 9,
) -> GameRecord:
    return GameRecord(
        game_id="render-001",
        board_size=board_size,
        komi="7.5",
        moves=moves,
    )


def config_for(
    board_size: int,
    *,
    accepting_moves: bool = True,
) -> ProjectConfig:
    return ProjectConfig(
        schema_version=1,
        repository=CONFIG.repository,
        board_size=board_size,
        komi="7.5",
        ruleset="readme-go-area-psk-v1",
        accepting_moves=accepting_moves,
    )


def active_midgame() -> GameRecord:
    return record(
        issue(Move(Point(row=7, column=1)), 1, login="black-one"),
        issue(Move(Point(row=7, column=0)), 2, login="white-one"),
        issue(Move(Point(row=6, column=0)), 3, login="black-two"),
        issue(Move(Point(row=0, column=7)), 4, login="white-two"),
        issue(Move(Point(row=8, column=0)), 5, login="black-three"),
    )


def board_with_stones(stones: dict[Point, Stone], size: int = 9) -> Board:
    cells: list[Stone | None] = [None] * (size * size)
    for point, stone in stones.items():
        cells[point.row * size + point.column] = stone
    return Board(size=size, cells=tuple(cells))


def replayed_with_position(position: Position) -> ReplayedGame:
    return ReplayedGame(
        record=record(),
        position=position,
        status=GameStatus.ACTIVE,
        last_action=None,
    )


class LinkAndLegalityTests(unittest.TestCase):
    def test_empty_active_board_has_81_independent_move_links(self) -> None:
        game = replay_game(record())

        markdown = render_board(game, CONFIG)

        self.assertEqual(len(legal_points(game)), 81)
        self.assertEqual(markdown.count("<a href="), 81)
        self.assertEqual(markdown.count("/issues/new?"), 81)
        self.assertEqual(markdown.count('align="top"'), 81)
        self.assertEqual(markdown.count("<br>"), 9)

    def test_all_board_sizes_use_native_assets_and_complete_links(self) -> None:
        cases = {
            9: (30, 270, 81, 5),
            13: (24, 312, 169, 5),
            19: (24, 456, 361, 9),
        }

        for (
            size,
            (cell_size, pixel_size, point_count, star_count),
        ) in cases.items():
            with self.subTest(size=size):
                config = config_for(size)
                game = replay_game(record(board_size=size))
                markdown = render_board(game, config)
                section = render_game_section(game, config)
                linked_coordinates = {
                    parse_qs(
                        urlparse(unescape(url)).query
                    )["title"][0].removeprefix(
                        "[README Go] Move "
                    )
                    for url in re.findall(
                        r'<a href="([^"]+)">',
                        markdown,
                    )
                }
                expected_coordinates = {
                    format_coordinate(Point(row, column), size)
                    for row in range(size)
                    for column in range(size)
                }

                self.assertEqual(len(legal_points(game)), point_count)
                self.assertEqual(markdown.count("<a href="), point_count)
                self.assertEqual(
                    linked_coordinates,
                    expected_coordinates,
                )
                self.assertEqual(
                    markdown.count('alt="Play Black at'),
                    point_count,
                )
                self.assertEqual(markdown.count("<br>"), size)
                self.assertEqual(
                    markdown.count(
                        f'width="{cell_size}" height="{cell_size}"'
                    ),
                    point_count,
                )
                self.assertEqual(
                    markdown.count(
                        f"assets/readme-go/v1/{cell_size}/star-empty.png"
                    ),
                    star_count,
                )
                self.assertIn(
                    f"This {size}×{size} game".encode(),
                    section.encode("utf-8"),
                )
                self.assertLess(
                    len(section.encode("utf-8")),
                    500 * 1024,
                )
                self.assertEqual(pixel_size, size * cell_size)

    def test_occupied_suicide_and_superko_points_have_no_move_link(self) -> None:
        occupied_game = replay_game(
            record(issue(Move(Point(row=4, column=4)), 1))
        )
        suicide_point = Point(row=4, column=4)
        suicide_game = replayed_with_position(
            Position(
                board=board_with_stones(
                    {
                        Point(3, 4): Stone.WHITE,
                        Point(4, 3): Stone.WHITE,
                        Point(4, 5): Stone.WHITE,
                        Point(5, 4): Stone.WHITE,
                    }
                ),
                to_play=Stone.BLACK,
            )
        )
        before_ko = Position(
            board=board_with_stones(
                {
                    Point(1, 2): Stone.BLACK,
                    Point(1, 3): Stone.WHITE,
                    Point(2, 1): Stone.BLACK,
                    Point(2, 2): Stone.WHITE,
                    Point(2, 4): Stone.WHITE,
                    Point(3, 2): Stone.BLACK,
                    Point(3, 3): Stone.WHITE,
                }
            ),
            to_play=Stone.BLACK,
        )
        capture = apply_move(before_ko, Move(Point(row=2, column=3)))
        self.assertIsInstance(capture, AcceptedMove)
        superko_game = replayed_with_position(capture.position)

        cases = (
            (occupied_game, Point(row=4, column=4)),
            (suicide_game, suicide_point),
            (superko_game, Point(row=2, column=2)),
        )
        for game, point in cases:
            with self.subTest(point=point):
                markdown = render_board(game, CONFIG)
                target = escape(
                    issue_url(Move(point), game, CONFIG),
                    quote=True,
                )
                self.assertNotIn(target, markdown)

    def test_move_url_contains_current_game_revision_and_protocol(self) -> None:
        game = replay_game(active_midgame())

        url = issue_url(Move(Point(row=4, column=4)), game, CONFIG)
        parsed = urlparse(url)
        query = parse_qs(parsed.query)

        self.assertEqual(
            parsed.path,
            "/cnr-cbr/go-readme-sandbox/issues/new",
        )
        self.assertEqual(query["title"], ["[README Go] Move E5"])
        self.assertIn("command: move E5", query["body"][0])
        self.assertIn("game: render-001", query["body"][0])
        self.assertIn("revision: 5", query["body"][0])

    def test_alt_text_distinguishes_actions_stones_and_unavailable_points(self) -> None:
        active = replay_game(
            record(issue(Move(Point(row=4, column=4)), 1))
        )
        suicide = replayed_with_position(
            Position(
                board=board_with_stones(
                    {
                        Point(3, 4): Stone.WHITE,
                        Point(4, 3): Stone.WHITE,
                        Point(4, 5): Stone.WHITE,
                        Point(5, 4): Stone.WHITE,
                    }
                ),
                to_play=Stone.BLACK,
            )
        )

        active_markdown = render_board(active, CONFIG)
        suicide_markdown = render_board(suicide, CONFIG)

        self.assertIn('alt="Black stone at E5; last move"', active_markdown)
        self.assertIn('alt="Play White at A9"', active_markdown)
        self.assertIn('alt="Unavailable point E5"', suicide_markdown)


class GameSectionTests(unittest.TestCase):
    def test_active_section_shows_turn_captures_last_action_and_pass(self) -> None:
        game = replay_game(active_midgame())

        markdown = render_game_section(game, CONFIG)

        self.assertIn("White to play", markdown)
        self.assertIn("action 6", markdown)
        self.assertIn("Black captures: 1", markdown)
        self.assertIn("White captures: 0", markdown)
        self.assertIn("@black-three played A1", markdown)
        self.assertIn("[Pass / propose finish]", markdown)
        self.assertIn("Online-Go", markdown)
        self.assertIn("<details>", markdown)
        self.assertNotIn("resign", markdown.lower())

    def test_rules_copy_uses_game_settings(self) -> None:
        config = config_for(13)
        game = replay_game(record(board_size=13))

        markdown = render_game_section(game, config)

        self.assertIn("This 13×13 game uses area scoring, 7.5 komi", markdown)
        self.assertIn("`readme-go-area-psk-v1`", markdown)
        self.assertNotIn("This 9×9 game", markdown)

    def test_one_pass_section_names_passer_warns_and_offers_confirmation(self) -> None:
        current = active_midgame()
        one_pass = GameRecord(
            game_id=current.game_id,
            board_size=current.board_size,
            komi=current.komi,
            moves=current.moves
            + (
                issue(
                    Pass(),
                    6,
                    login="finish-proposer",
                    actor_id=606,
                ),
            ),
        )

        markdown = render_game_section(replay_game(one_pass), CONFIG)

        self.assertIn("@finish-proposer proposed finishing", markdown)
        self.assertIn("another GitHub account", markdown)
        self.assertIn("[Confirm finish and score]", markdown)
        self.assertNotIn("[Pass / propose finish]", markdown)

    def test_finished_section_has_score_archives_and_no_controls(self) -> None:
        finished = record(
            issue(Pass(), 1, actor_id=101),
            issue(Pass(), 2, actor_id=202),
        )

        markdown = render_game_section(replay_game(finished), CONFIG)

        self.assertIn("White wins by 7.5 points", markdown)
        self.assertIn("Black: 0 stones + 0 territory = 0", markdown)
        self.assertIn(
            "White: 0 stones + 0 territory + 7.5 komi = 7.5",
            markdown,
        )
        self.assertIn("game/archive/render-001.json", markdown)
        self.assertIn("game/archive/render-001.sgf", markdown)
        self.assertNotIn("/issues/new?", markdown)

    def test_resigned_section_has_result_archives_and_no_controls(self) -> None:
        resigned = replay_game(record(owner_resign()))

        markdown = render_game_section(resigned, CONFIG)

        self.assertIn("White wins by resignation", markdown)
        self.assertIn("Owner-local resignation", markdown)
        self.assertIn("game/archive/render-001.sgf", markdown)
        self.assertNotIn("/issues/new?", markdown)

    def test_paused_active_game_has_no_public_controls(self) -> None:
        paused = ProjectConfig(
            schema_version=CONFIG.schema_version,
            repository=CONFIG.repository,
            board_size=CONFIG.board_size,
            komi=CONFIG.komi,
            ruleset=CONFIG.ruleset,
            accepting_moves=False,
        )

        markdown = render_game_section(replay_game(record()), paused)

        self.assertIn("temporarily paused", markdown)
        self.assertNotIn("/issues/new?", markdown)

    def test_active_pending_finished_and_resigned_sections_match_snapshots(
        self,
    ) -> None:
        current = active_midgame()
        one_pass = GameRecord(
            game_id=current.game_id,
            board_size=current.board_size,
            komi=current.komi,
            moves=current.moves
            + (
                issue(
                    Pass(),
                    6,
                    login="finish-proposer",
                    actor_id=606,
                ),
            ),
        )
        finished = record(
            issue(Pass(), 1, actor_id=101),
            issue(Pass(), 2, actor_id=202),
        )
        games = {
            "active": replay_game(current),
            "one-pass": replay_game(one_pass),
            "finished": replay_game(finished),
            "resigned": replay_game(record(owner_resign())),
        }
        actual = {
            name: hashlib.sha256(
                render_game_section(game, CONFIG).encode("utf-8")
            ).hexdigest()
            for name, game in games.items()
        }
        expected = json.loads(
            (SNAPSHOT_ROOT / "render-section-sha256.json").read_text(
                encoding="utf-8"
            )
        )

        self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
