from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from readme_go.assets import (
    AssetError,
    SUPPORTED_TILE_SIZES,
    expected_assets,
    generate_assets,
    png_dimensions,
    tile_rgb,
)


REPOSITORY = Path(__file__).resolve().parents[2]
ASSET_ROOT = REPOSITORY / "assets" / "readme-go" / "v1"
SNAPSHOT = (
    Path(__file__).parent / "snapshots" / "asset-sha256.json"
)


class DeterministicAssetTests(unittest.TestCase):
    def test_supported_sets_are_complete_and_byte_deterministic(self) -> None:
        for tile_size in SUPPORTED_TILE_SIZES:
            with self.subTest(tile_size=tile_size):
                first = expected_assets(tile_size)
                second = expected_assets(tile_size)

                self.assertEqual(len(first), 50)
                self.assertEqual(first, second)
                self.assertTrue(
                    all(
                        png_dimensions(content)
                        == (tile_size, tile_size)
                        for content in first.values()
                    )
                )

    def test_generation_matches_checked_in_assets(self) -> None:
        for tile_size in SUPPORTED_TILE_SIZES:
            with self.subTest(tile_size=tile_size):
                expected = expected_assets(tile_size)
                actual = {
                    path.name: path.read_bytes()
                    for path in sorted(
                        (ASSET_ROOT / str(tile_size)).glob("*.png")
                    )
                }
                self.assertEqual(actual, expected)

    def test_separate_generations_are_identical(self) -> None:
        with (
            tempfile.TemporaryDirectory() as first,
            tempfile.TemporaryDirectory() as second,
        ):
            for tile_size in SUPPORTED_TILE_SIZES:
                first_paths = generate_assets(
                    Path(first) / str(tile_size),
                    tile_size,
                )
                second_paths = generate_assets(
                    Path(second) / str(tile_size),
                    tile_size,
                )

                self.assertEqual(len(first_paths), 50)
                self.assertEqual(
                    [path.name for path in first_paths],
                    [path.name for path in second_paths],
                )
                for first_path in first_paths:
                    second_path = (
                        Path(second) / str(tile_size) / first_path.name
                    )
                    self.assertEqual(
                        first_path.read_bytes(),
                        second_path.read_bytes(),
                    )

    def test_30px_assets_match_approved_hashes(self) -> None:
        expected_hashes = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        generated = {
            filename: hashlib.sha256(content).hexdigest()
            for filename, content in expected_assets(30).items()
        }

        self.assertEqual(generated, expected_hashes)

    def test_tiles_distinguish_geometry_stones_and_last_move(self) -> None:
        for tile_size in SUPPORTED_TILE_SIZES:
            with self.subTest(tile_size=tile_size):
                width, height, corner = tile_rgb(
                    "corner_nw",
                    "empty",
                    tile_size,
                )
                _, _, interior = tile_rgb(
                    "interior",
                    "empty",
                    tile_size,
                )
                _, _, star = tile_rgb("star", "empty", tile_size)
                _, _, black = tile_rgb("interior", "black", tile_size)
                _, _, white = tile_rgb("interior", "white", tile_size)
                _, _, last = tile_rgb(
                    "interior",
                    "black_last",
                    tile_size,
                )

                self.assertEqual((width, height), (tile_size, tile_size))
                self.assertNotEqual(corner, interior)
                self.assertNotEqual(interior, star)
                self.assertNotEqual(black, white)
                star_pixels = sum(
                    interior[offset : offset + 3]
                    != star[offset : offset + 3]
                    for offset in range(0, len(star), 3)
                )
                self.assertEqual(
                    star_pixels,
                    {24: 19, 30: 31}[tile_size],
                )

                center = ((height // 2) * width + width // 2) * 3
                self.assertLess(sum(black[center : center + 3]), 180)
                self.assertGreater(sum(white[center : center + 3]), 600)
                self.assertGreater(last[center], last[center + 1] * 2)

    def test_invalid_variants_are_rejected(self) -> None:
        cases = (
            ("interior", "empty", 16),
            ("unknown", "empty", 24),
            ("interior", "unknown", 30),
        )
        for geometry, content, tile_size in cases:
            with self.subTest(
                geometry=geometry,
                content=content,
                tile_size=tile_size,
            ):
                with self.assertRaises(AssetError):
                    tile_rgb(geometry, content, tile_size)


if __name__ == "__main__":
    unittest.main()
