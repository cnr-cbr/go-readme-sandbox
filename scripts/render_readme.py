from __future__ import annotations

import argparse
from pathlib import Path
import sys


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

from readme_go.rendering import (
    build_render_plan,
    stale_render_paths,
    write_render_plan,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render canonical README Go state into README.md"
    )
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--check", action="store_true")
    operation.add_argument("--write", action="store_true")
    parser.add_argument("--root", type=Path, default=REPOSITORY_ROOT)
    arguments = parser.parse_args()

    plan = build_render_plan(arguments.root)
    if arguments.check:
        stale = stale_render_paths(arguments.root, plan)
        if stale:
            for path in stale:
                print(f"stale: {path}")
            return 1
        print("README rendering is current.")
        return 0

    write_render_plan(arguments.root, plan)
    print("Wrote deterministic README.md rendering.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
