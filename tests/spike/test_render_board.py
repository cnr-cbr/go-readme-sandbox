from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from spike import render_board


SNAPSHOT_ROOT = Path(__file__).parent / "snapshots"


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class CoordinateAndGeometryTests(unittest.TestCase):
    def test_board_points_use_go_coordinates_and_skip_i(self) -> None:
        points = render_board.board_points()

        self.assertEqual(81, len(points))
        self.assertEqual(("A9", "B9", "C9"), points[:3])
        self.assertEqual(("G1", "H1", "J1"), points[-3:])
        self.assertNotIn("I9", points)

    def test_geometry_covers_corners_edges_interiors_and_stars(self) -> None:
        expected = {
            "A9": "corner_nw",
            "J9": "corner_ne",
            "A1": "corner_sw",
            "J1": "corner_se",
            "E9": "edge_n",
            "J5": "edge_e",
            "E1": "edge_s",
            "A5": "edge_w",
            "D4": "interior",
            "C7": "star",
            "E5": "star",
            "G3": "star",
        }

        for point, geometry in expected.items():
            with self.subTest(point=point):
                self.assertEqual(geometry, render_board.geometry_for(point))

    def test_all_supported_board_sizes_use_canonical_columns_and_stars(
        self,
    ) -> None:
        expected = {
            9: (81, "A9", "J1", ("C7", "E5", "G3")),
            13: (169, "A13", "N1", ("D10", "G7", "K4")),
            19: (361, "A19", "T1", ("D16", "K10", "Q4")),
        }

        for size, (count, first, last, stars) in expected.items():
            with self.subTest(size=size):
                points = render_board.board_points(size)
                self.assertEqual(len(points), count)
                self.assertEqual(points[0], first)
                self.assertEqual(points[-1], last)
                self.assertFalse(any(point.startswith("I") for point in points))
                for point in stars:
                    self.assertEqual(
                        render_board.geometry_for(point, size),
                        "star",
                    )


class IssueLinkTests(unittest.TestCase):
    def test_move_url_has_exact_protocol_title_body_game_and_revision(self) -> None:
        fixture = render_board.empty_fixture()

        url = render_board.issue_url("move D4", fixture)
        parsed = urlparse(url)
        query = parse_qs(parsed.query)

        self.assertEqual("https", parsed.scheme)
        self.assertEqual("github.com", parsed.netloc)
        self.assertEqual("/cnr-cbr/go-readme-sandbox/issues/new", parsed.path)
        self.assertEqual(["[README Go] Move D4"], query["title"])
        self.assertEqual(
            [
                "<!-- README_GO_COMMAND_V1 -->\n"
                "command: move D4\n"
                "game: render-spike-empty\n"
                "revision: 0\n"
                "<!-- /README_GO_COMMAND_V1 -->\n\n"
                "Submit this issue unchanged to play the move shown above."
            ],
            query["body"],
        )

    def test_pass_url_uses_public_pass_protocol(self) -> None:
        fixture = render_board.midgame_fixture()

        url = render_board.issue_url("pass", fixture)
        query = parse_qs(urlparse(url).query)

        self.assertEqual(["[README Go] Pass"], query["title"])
        self.assertIn("command: pass", query["body"][0])
        self.assertIn("game: render-spike-midgame", query["body"][0])
        self.assertIn("revision: 5", query["body"][0])


class MosaicRenderingTests(unittest.TestCase):
    def test_empty_board_has_81_independent_move_links(self) -> None:
        fixture = render_board.empty_fixture()
        markdown = render_board.render_mosaic(fixture)

        self.assertEqual(81, markdown.count("<a href="))
        self.assertEqual(81, markdown.count("/issues/new?"))
        for point in render_board.board_points():
            self.assertEqual(
                1,
                markdown.count(
                    escape(
                        render_board.issue_url(f"move {point}", fixture),
                        quote=True,
                    )
                ),
                point,
            )

    def test_every_tile_uses_top_alignment_to_remove_inline_image_gap(self) -> None:
        markdown = render_board.render_mosaic(render_board.empty_fixture())

        self.assertEqual(81, markdown.count('align="top"'))
        self.assertEqual(9, markdown.count("<br>"))

    def test_midgame_does_not_link_occupied_or_unavailable_points(self) -> None:
        fixture = render_board.midgame_fixture()
        markdown = render_board.render_mosaic(fixture)

        self.assertEqual(len(fixture.legal_points), markdown.count("<a href="))
        for point, _color in fixture.stones:
            self.assertNotIn(
                escape(
                    render_board.issue_url(f"move {point}", fixture),
                    quote=True,
                ),
                markdown,
            )
        for point in fixture.unavailable_points:
            self.assertNotIn(
                escape(
                    render_board.issue_url(f"move {point}", fixture),
                    quote=True,
                ),
                markdown,
            )

        self.assertIn('alt="Black stone at D4; last move"', markdown)
        self.assertIn('alt="Unavailable point E4"', markdown)

    def test_selected_mosaic_is_the_only_rendered_board_document(self) -> None:
        documents = render_board.render_documents()
        combined = "\n".join(documents.values())

        self.assertEqual({"README.md", "mosaic.md"}, set(documents))
        self.assertNotIn("Candidate", combined)

    def test_public_rendering_has_pass_but_no_resignation_control(self) -> None:
        documents = render_board.render_documents()
        combined = "\n".join(documents.values())

        self.assertIn("[Pass / propose finish]", combined)
        self.assertNotIn("command%3A+resign", combined)
        self.assertNotIn("[README Go] Resign", combined)

    def test_scale_comparison_has_static_stone_bearing_9_13_19_boards(
        self,
    ) -> None:
        fixtures = render_board.scale_fixtures()

        self.assertEqual(
            tuple(fixture.size for fixture in fixtures),
            (9, 13, 19),
        )
        for fixture in fixtures:
            with self.subTest(size=fixture.size):
                self.assertGreater(len(fixture.stones), 0)
                markdown = render_board.render_mosaic(
                    fixture,
                    interactive=False,
                )
                self.assertEqual(
                    markdown.count("<img "),
                    fixture.size * fixture.size,
                )
                self.assertEqual(
                    markdown.count("<br>"),
                    fixture.size,
                )
                self.assertNotIn("<a href=", markdown)
                self.assertIn("; last move", markdown)

        document = render_board.render_documents()["mosaic.md"]
        self.assertIn("Board-size scale comparison", document)
        self.assertIn("9×9 · 270×270 px", document)
        self.assertIn("13×13 · 390×390 px", document)
        self.assertIn("19×19 · 570×570 px", document)

    def test_markdown_matches_checked_in_hash_snapshot(self) -> None:
        expected = json.loads(
            (SNAPSHOT_ROOT / "render-sha256.json").read_text(encoding="utf-8")
        )
        actual = {
            name: sha256_text(content)
            for name, content in render_board.render_documents().items()
        }

        self.assertEqual(expected, actual)


class AssetTests(unittest.TestCase):
    def test_all_tile_variants_are_byte_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            first_files = render_board.generate_assets(Path(first))
            second_files = render_board.generate_assets(Path(second))

            self.assertEqual(50, len(first_files))
            self.assertEqual(
                sorted(path.name for path in first_files),
                sorted(path.name for path in second_files),
            )
            for first_path in first_files:
                second_path = Path(second) / first_path.name
                self.assertEqual(first_path.read_bytes(), second_path.read_bytes())
                self.assertTrue(first_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_tile_pixels_show_geometry_stones_and_last_move_marker(self) -> None:
        width, height, corner = render_board.tile_rgb("corner_nw", "empty")
        _width, _height, interior = render_board.tile_rgb("interior", "empty")
        _width, _height, star = render_board.tile_rgb("star", "empty")
        _width, _height, black = render_board.tile_rgb("interior", "black")
        _width, _height, white = render_board.tile_rgb("interior", "white")
        _width, _height, last = render_board.tile_rgb("interior", "black_last")

        self.assertEqual((30, 30), (width, height))
        self.assertNotEqual(corner, interior)
        self.assertNotEqual(interior, star)
        self.assertNotEqual(black, white)

        center = ((height // 2) * width + (width // 2)) * 3
        self.assertLess(sum(black[center : center + 3]), 180)
        self.assertGreater(sum(white[center : center + 3]), 600)
        self.assertGreater(last[center], last[center + 1] * 2)

    def test_composite_preview_has_exact_board_dimensions(self) -> None:
        preview = render_board.preview_png(render_board.midgame_fixture())

        self.assertTrue(preview.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual((270, 270), render_board.png_dimensions(preview))

        for fixture in render_board.scale_fixtures():
            with self.subTest(size=fixture.size):
                expected = fixture.size * render_board.TILE_SIZE
                self.assertEqual(
                    (expected, expected),
                    render_board.png_dimensions(
                        render_board.preview_png(fixture)
                    ),
                )

    def test_asset_hashes_match_checked_in_snapshot(self) -> None:
        expected = json.loads(
            (SNAPSHOT_ROOT / "asset-sha256.json").read_text(encoding="utf-8")
        )

        with tempfile.TemporaryDirectory() as directory:
            paths = render_board.generate_assets(Path(directory))
            actual = {
                path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(paths)
            }

        self.assertEqual(expected, actual)


class ArtifactLifecycleTests(unittest.TestCase):
    def test_write_then_check_and_stale_detection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            render_board.write_spike(root)
            self.assertEqual([], render_board.stale_artifacts(root))

            readme = root / "README.md"
            readme.write_text(readme.read_text(encoding="utf-8") + "\nstale\n")

            self.assertEqual(["README.md"], render_board.stale_artifacts(root))


if __name__ == "__main__":
    unittest.main()
