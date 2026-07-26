from __future__ import annotations

import argparse
from pathlib import Path
import sys


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

from readme_go.assets import (
    SUPPORTED_TILE_SIZES,
    expected_assets,
    generate_assets,
)


def asset_root(root: Path, tile_size: int) -> Path:
    return root / "assets" / "readme-go" / "v1" / str(tile_size)


def stale_asset_paths(root: Path) -> tuple[str, ...]:
    stale: list[str] = []
    for tile_size in SUPPORTED_TILE_SIZES:
        directory = asset_root(root, tile_size)
        expected = expected_assets(tile_size)
        actual_names = (
            {path.name for path in directory.glob("*.png")}
            if directory.is_dir()
            else set()
        )
        for filename in sorted(set(expected) | actual_names):
            path = directory / filename
            try:
                current = path.read_bytes()
            except OSError:
                current = None
            if current != expected.get(filename):
                stale.append(path.relative_to(root).as_posix())
    return tuple(stale)


def write_assets(root: Path) -> None:
    for tile_size in SUPPORTED_TILE_SIZES:
        generate_assets(asset_root(root, tile_size), tile_size)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate deterministic README Go tile assets"
    )
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--check", action="store_true")
    operation.add_argument("--write", action="store_true")
    parser.add_argument("--root", type=Path, default=REPOSITORY_ROOT)
    arguments = parser.parse_args()

    if arguments.check:
        stale = stale_asset_paths(arguments.root)
        if stale:
            for path in stale:
                print(f"stale: {path}")
            return 1
        print("README Go assets are current.")
        return 0

    write_assets(arguments.root)
    print("Wrote deterministic 24 px and 30 px tile assets.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
