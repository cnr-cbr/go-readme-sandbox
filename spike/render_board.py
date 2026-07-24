from __future__ import annotations

import argparse
import binascii
import hashlib
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode


BOARD_SIZE = 9
COLUMNS = ("A", "B", "C", "D", "E", "F", "G", "H", "J")
STAR_POINTS = frozenset({"C3", "C7", "E5", "G3", "G7"})
REPOSITORY = "cnr-cbr/go-readme-sandbox"
ISSUE_URL = f"https://github.com/{REPOSITORY}/issues/new"
ASSET_PREFIX = "assets/readme-go/v1"

TILE_SIZE = 30
SUPERSAMPLE = 3
GEOMETRIES = (
    "corner_nw",
    "corner_ne",
    "corner_sw",
    "corner_se",
    "edge_n",
    "edge_e",
    "edge_s",
    "edge_w",
    "interior",
    "star",
)
CONTENTS = ("empty", "black", "white", "black_last", "white_last")

BOARD_COLOR = (216, 174, 103)
GRID_COLOR = (67, 49, 29)
BLACK_COLOR = (25, 27, 27)
BLACK_EDGE = (8, 10, 10)
WHITE_COLOR = (244, 241, 229)
WHITE_EDGE = (74, 67, 55)
LAST_COLOR = (181, 48, 43)
LAST_RING = (247, 218, 168)


@dataclass(frozen=True)
class BoardFixture:
    slug: str
    title: str
    game_id: str
    revision: int
    to_play: str
    stones: tuple[tuple[str, str], ...] = ()
    unavailable_points: tuple[str, ...] = ()
    last_move: str | None = None

    @property
    def legal_points(self) -> tuple[str, ...]:
        occupied = {point for point, _color in self.stones}
        unavailable = set(self.unavailable_points)
        return tuple(
            point
            for point in board_points()
            if point not in occupied and point not in unavailable
        )

    def stone_at(self, point: str) -> str | None:
        return dict(self.stones).get(point)


def board_points() -> tuple[str, ...]:
    return tuple(
        f"{column}{row}"
        for row in range(BOARD_SIZE, 0, -1)
        for column in COLUMNS
    )


def _point_indices(point: str) -> tuple[int, int]:
    if len(point) != 2 or point[0] not in COLUMNS or point[1] not in "123456789":
        raise ValueError(f"invalid 9x9 Go coordinate: {point!r}")
    column = COLUMNS.index(point[0])
    row = BOARD_SIZE - int(point[1])
    return row, column


def geometry_for(point: str) -> str:
    row, column = _point_indices(point)
    if row == 0 and column == 0:
        return "corner_nw"
    if row == 0 and column == BOARD_SIZE - 1:
        return "corner_ne"
    if row == BOARD_SIZE - 1 and column == 0:
        return "corner_sw"
    if row == BOARD_SIZE - 1 and column == BOARD_SIZE - 1:
        return "corner_se"
    if row == 0:
        return "edge_n"
    if column == BOARD_SIZE - 1:
        return "edge_e"
    if row == BOARD_SIZE - 1:
        return "edge_s"
    if column == 0:
        return "edge_w"
    if point in STAR_POINTS:
        return "star"
    return "interior"


def empty_fixture() -> BoardFixture:
    return BoardFixture(
        slug="empty",
        title="Empty board",
        game_id="render-spike-empty",
        revision=0,
        to_play="Black",
    )


def midgame_fixture() -> BoardFixture:
    return BoardFixture(
        slug="midgame",
        title="Midgame board",
        game_id="render-spike-midgame",
        revision=5,
        to_play="White",
        stones=(
            ("C7", "Black"),
            ("D7", "White"),
            ("E5", "Black"),
            ("F5", "White"),
            ("D4", "Black"),
        ),
        unavailable_points=("E4", "G7"),
        last_move="D4",
    )


def issue_url(command: str, fixture: BoardFixture) -> str:
    if command == "pass":
        title = "[README Go] Pass"
        instruction = "Submit this issue unchanged to pass."
    elif command.startswith("move "):
        point = command.removeprefix("move ")
        _point_indices(point)
        title = f"[README Go] Move {point}"
        instruction = "Submit this issue unchanged to play the move shown above."
    else:
        raise ValueError(f"unsupported public spike command: {command!r}")

    body = (
        "<!-- README_GO_COMMAND_V1 -->\n"
        f"command: {command}\n"
        f"game: {fixture.game_id}\n"
        f"revision: {fixture.revision}\n"
        "<!-- /README_GO_COMMAND_V1 -->\n\n"
        f"{instruction}"
    )
    return f"{ISSUE_URL}?{urlencode({'title': title, 'body': body})}"


def _directions_for(geometry: str) -> frozenset[str]:
    directions = {
        "corner_nw": {"right", "down"},
        "corner_ne": {"left", "down"},
        "corner_sw": {"right", "up"},
        "corner_se": {"left", "up"},
        "edge_n": {"left", "right", "down"},
        "edge_e": {"left", "up", "down"},
        "edge_s": {"left", "right", "up"},
        "edge_w": {"right", "up", "down"},
        "interior": {"left", "right", "up", "down"},
        "star": {"left", "right", "up", "down"},
    }
    try:
        return frozenset(directions[geometry])
    except KeyError as error:
        raise ValueError(f"unknown tile geometry: {geometry!r}") from error


def _set_pixel(
    pixels: bytearray,
    size: int,
    x: int,
    y: int,
    color: tuple[int, int, int],
) -> None:
    if 0 <= x < size and 0 <= y < size:
        offset = (y * size + x) * 3
        pixels[offset : offset + 3] = bytes(color)


def _draw_circle(
    pixels: bytearray,
    size: int,
    center_x: int,
    center_y: int,
    radius: int,
    color: tuple[int, int, int],
) -> None:
    radius_squared = radius * radius
    for y in range(center_y - radius, center_y + radius + 1):
        for x in range(center_x - radius, center_x + radius + 1):
            if (x - center_x) ** 2 + (y - center_y) ** 2 <= radius_squared:
                _set_pixel(pixels, size, x, y, color)


def _supersampled_tile(geometry: str, content: str) -> tuple[int, bytearray]:
    if content not in CONTENTS:
        raise ValueError(f"unknown tile content: {content!r}")

    _directions_for(geometry)
    size = TILE_SIZE * SUPERSAMPLE
    pixels = bytearray(BOARD_COLOR * (size * size))
    center = size // 2
    half_line = 2
    directions = _directions_for(geometry)

    if "left" in directions:
        for y in range(center - half_line, center + half_line + 1):
            for x in range(0, center + 1):
                _set_pixel(pixels, size, x, y, GRID_COLOR)
    if "right" in directions:
        for y in range(center - half_line, center + half_line + 1):
            for x in range(center, size):
                _set_pixel(pixels, size, x, y, GRID_COLOR)
    if "up" in directions:
        for x in range(center - half_line, center + half_line + 1):
            for y in range(0, center + 1):
                _set_pixel(pixels, size, x, y, GRID_COLOR)
    if "down" in directions:
        for x in range(center - half_line, center + half_line + 1):
            for y in range(center, size):
                _set_pixel(pixels, size, x, y, GRID_COLOR)

    if geometry == "star":
        _draw_circle(pixels, size, center, center, 7, GRID_COLOR)

    if content != "empty":
        color_name = content.removesuffix("_last")
        edge = BLACK_EDGE if color_name == "black" else WHITE_EDGE
        fill = BLACK_COLOR if color_name == "black" else WHITE_COLOR
        _draw_circle(pixels, size, center, center, 33, edge)
        _draw_circle(pixels, size, center, center, 29, fill)

        highlight = (67, 70, 69) if color_name == "black" else (255, 255, 249)
        _draw_circle(pixels, size, center - 10, center - 10, 5, highlight)

        if content.endswith("_last"):
            _draw_circle(pixels, size, center, center, 8, LAST_RING)
            _draw_circle(pixels, size, center, center, 5, LAST_COLOR)

    return size, pixels


def tile_rgb(geometry: str, content: str) -> tuple[int, int, bytes]:
    source_size, source = _supersampled_tile(geometry, content)
    output = bytearray()

    for output_y in range(TILE_SIZE):
        for output_x in range(TILE_SIZE):
            channels = [0, 0, 0]
            for dy in range(SUPERSAMPLE):
                for dx in range(SUPERSAMPLE):
                    source_x = output_x * SUPERSAMPLE + dx
                    source_y = output_y * SUPERSAMPLE + dy
                    offset = (source_y * source_size + source_x) * 3
                    for channel in range(3):
                        channels[channel] += source[offset + channel]
            divisor = SUPERSAMPLE * SUPERSAMPLE
            output.extend(channel // divisor for channel in channels)

    return TILE_SIZE, TILE_SIZE, bytes(output)


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    checksum = binascii.crc32(kind)
    checksum = binascii.crc32(data, checksum) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checksum)


def _encode_png(width: int, height: int, pixels: bytes) -> bytes:
    if len(pixels) != width * height * 3:
        raise ValueError("RGB byte count does not match PNG dimensions")
    scanlines = b"".join(
        b"\x00" + pixels[row * width * 3 : (row + 1) * width * 3]
        for row in range(height)
    )
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(scanlines, level=0))
        + _png_chunk(b"IEND", b"")
    )


def png_bytes(geometry: str, content: str) -> bytes:
    width, height, pixels = tile_rgb(geometry, content)
    return _encode_png(width, height, pixels)


def png_dimensions(content: bytes) -> tuple[int, int]:
    if not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not a PNG file")
    if content[12:16] != b"IHDR":
        raise ValueError("PNG does not begin with IHDR")
    return struct.unpack(">II", content[16:24])


def asset_filename(geometry: str, content: str) -> str:
    if geometry not in GEOMETRIES or content not in CONTENTS:
        raise ValueError(f"unsupported tile variant: {geometry!r}, {content!r}")
    return f"{geometry}-{content}.png"


def expected_assets() -> dict[str, bytes]:
    return {
        asset_filename(geometry, content): png_bytes(geometry, content)
        for geometry in GEOMETRIES
        for content in CONTENTS
    }


def generate_assets(directory: Path) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, content in expected_assets().items():
        path = directory / filename
        path.write_bytes(content)
        paths.append(path)
    return paths


def _content_for_point(point: str, fixture: BoardFixture) -> str:
    stone = fixture.stone_at(point)
    if stone is None:
        return "empty"
    return stone.lower() + ("_last" if point == fixture.last_move else "")


def preview_png(fixture: BoardFixture) -> bytes:
    width = TILE_SIZE * BOARD_SIZE
    height = TILE_SIZE * BOARD_SIZE
    board = bytearray(width * height * 3)

    for board_row, row in enumerate(range(BOARD_SIZE, 0, -1)):
        for board_column, column in enumerate(COLUMNS):
            point = f"{column}{row}"
            _tile_width, _tile_height, tile = tile_rgb(
                geometry_for(point),
                _content_for_point(point, fixture),
            )
            for tile_row in range(TILE_SIZE):
                source_start = tile_row * TILE_SIZE * 3
                source_end = source_start + TILE_SIZE * 3
                output_row = board_row * TILE_SIZE + tile_row
                output_start = (
                    output_row * width + board_column * TILE_SIZE
                ) * 3
                output_end = output_start + TILE_SIZE * 3
                board[output_start:output_end] = tile[source_start:source_end]

    return _encode_png(width, height, bytes(board))


def _cell_markdown(
    point: str,
    fixture: BoardFixture,
    asset_prefix: str,
) -> str:
    stone = fixture.stone_at(point)
    last = point == fixture.last_move
    geometry = geometry_for(point)

    if stone:
        content = _content_for_point(point, fixture)
        suffix = "; last move" if last else ""
        alt = f"{stone} stone at {point}{suffix}"
        return f"![{alt}]({asset_prefix}/{asset_filename(geometry, content)})"

    asset = f"{asset_prefix}/{asset_filename(geometry, 'empty')}"
    if point in fixture.unavailable_points:
        return f"![Unavailable point {point}]({asset})"

    alt = f"Play {fixture.to_play} at {point}"
    return f"[![{alt}]({asset})]({issue_url(f'move {point}', fixture)})"


def render_table(
    fixture: BoardFixture,
    asset_prefix: str = ASSET_PREFIX,
) -> str:
    lines = [
        "| | " + " | ".join(COLUMNS) + " |",
        "|:--:|" + "|".join(":--:" for _column in COLUMNS) + "|",
    ]
    for row in range(BOARD_SIZE, 0, -1):
        cells = [
            _cell_markdown(f"{column}{row}", fixture, asset_prefix)
            for column in COLUMNS
        ]
        lines.append(f"| **{row}** | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def render_mosaic(
    fixture: BoardFixture,
    asset_prefix: str = ASSET_PREFIX,
) -> str:
    lines = []
    for row in range(BOARD_SIZE, 0, -1):
        cells = (
            _cell_markdown(f"{column}{row}", fixture, asset_prefix)
            for column in COLUMNS
        )
        lines.append("".join(cells) + "<br>")
    return "\n".join(lines)


def _fixture_section(fixture: BoardFixture, candidate: str) -> str:
    board = (
        render_table(fixture)
        if candidate == "table"
        else render_mosaic(fixture)
    )
    unavailable = len(fixture.unavailable_points)
    note = (
        f"{fixture.to_play} to play · revision {fixture.revision} · "
        f"{len(fixture.legal_points)} linked points"
    )
    if unavailable:
        note += f" · {unavailable} deliberately unavailable"

    return "\n".join(
        [
            f"## {fixture.title} fixture",
            "",
            note,
            "",
            board,
            "",
            f"[Pass / propose finish]({issue_url('pass', fixture)})",
        ]
    )


def _candidate_document(candidate: str) -> str:
    if candidate == "table":
        title = "Candidate A: GFM table"
        description = (
            "Conventional GitHub-flavored Markdown table with visible coordinate "
            "headers. Table cell padding is the main behavior to evaluate."
        )
    elif candidate == "mosaic":
        title = "Candidate B: compact linked-image mosaic"
        description = (
            "Nine adjacent image rows separated by `<br>`. Columns run "
            "`A B C D E F G H J`; rows run `9` at the top to `1` at the bottom."
        )
    else:
        raise ValueError(f"unknown candidate: {candidate!r}")

    return (
        "\n".join(
            [
                f"# {title}",
                "",
                description,
                "",
                "> Rendering spike only: links open correctly formed GitHub issues, "
                "but no workflow processes them yet. Do not submit them during Phase 1.",
                "",
                _fixture_section(empty_fixture(), candidate),
                "",
                _fixture_section(midgame_fixture(), candidate),
                "",
                "The two deliberately unavailable midgame points demonstrate that "
                "legality is represented by absence of an outer link.",
            ]
        )
        + "\n"
    )


def _index_document() -> str:
    return """# README Go rendering spike

This Phase 1 spike compares two GitHub-native ways to make every legal 9×9
intersection an independent link:

- [Candidate A: GFM table](table.md)
- [Candidate B: compact linked-image mosaic](mosaic.md)

Both pages include an empty board and a hard-coded midgame board. The midgame
fixture includes stones, a restrained last-move marker, legal empty points,
and empty points with no link. The assets are generated from standard-library
code and contain no timestamps or metadata.

The Issue links are protocol-realistic but rendering-only. No workflow
processes them in Phase 1, so please inspect without submitting.

## Manual GitHub acceptance gate

- [ ] Every representative legal point opens its own correctly prefilled issue.
- [ ] Occupied and deliberately unavailable points have no link.
- [ ] Rows do not wrap and the board remains visually coherent.
- [ ] No horizontal scrolling at a 375 px viewport.
- [ ] Board is understandable and targets are usable at 320 px.
- [ ] GitHub light and dark appearances are clean.
- [ ] Images work in current Firefox, Chrome, and Safari.
- [ ] Keyboard focus and alt text make legal actions understandable.
- [ ] Corners, edges, star points, stones, and last-move marker are correct.

The table is preferred if every gate passes. Otherwise the compact mosaic is
selected if it passes. If neither passes, Phase 1 stops for review.

## Reproduce locally

```console
python3.12 spike/render_board.py --write
python3.12 spike/render_board.py --check
python3.12 -m unittest discover -s . -p 'test_*.py' -v
```
"""


def render_documents() -> dict[str, str]:
    return {
        "README.md": _index_document(),
        "mosaic.md": _candidate_document("mosaic"),
        "table.md": _candidate_document("table"),
    }


def _artifact_bytes() -> dict[str, bytes]:
    artifacts = {
        name: content.encode("utf-8")
        for name, content in render_documents().items()
    }
    for filename, content in expected_assets().items():
        artifacts[f"{ASSET_PREFIX}/{filename}"] = content
    return artifacts


def write_spike(root: Path) -> None:
    for relative_path, content in _artifact_bytes().items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def stale_artifacts(root: Path) -> list[str]:
    stale = []
    for relative_path, expected in _artifact_bytes().items():
        path = root / relative_path
        if not path.is_file() or path.read_bytes() != expected:
            stale.append(relative_path)
    return sorted(stale)


def _main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--write", action="store_true", help="write spike artifacts")
    operation.add_argument("--check", action="store_true", help="check spike artifacts")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="spike output directory",
    )
    arguments = parser.parse_args()

    if arguments.write:
        write_spike(arguments.root)
        digest = hashlib.sha256(
            b"".join(
                name.encode("utf-8") + content
                for name, content in sorted(_artifact_bytes().items())
            )
        ).hexdigest()
        print(f"Wrote {len(_artifact_bytes())} deterministic artifacts ({digest}).")
        return 0

    stale = stale_artifacts(arguments.root)
    if stale:
        for path in stale:
            print(f"stale: {path}")
        return 1
    print(f"All {len(_artifact_bytes())} rendering-spike artifacts are current.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
