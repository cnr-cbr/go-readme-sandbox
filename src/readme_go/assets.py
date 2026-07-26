from __future__ import annotations

import binascii
from pathlib import Path
import struct
import zlib


SUPPORTED_TILE_SIZES = (24, 30)
SUPERSAMPLE = 3
STAR_POINT_RADIUS = 10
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

_DIRECTIONS = {
    "corner_nw": frozenset({"right", "down"}),
    "corner_ne": frozenset({"left", "down"}),
    "corner_sw": frozenset({"right", "up"}),
    "corner_se": frozenset({"left", "up"}),
    "edge_n": frozenset({"left", "right", "down"}),
    "edge_e": frozenset({"left", "up", "down"}),
    "edge_s": frozenset({"left", "right", "up"}),
    "edge_w": frozenset({"right", "up", "down"}),
    "interior": frozenset({"left", "right", "up", "down"}),
    "star": frozenset({"left", "right", "up", "down"}),
}


class AssetError(ValueError):
    pass


def _require_tile_size(tile_size: int) -> int:
    if isinstance(tile_size, bool) or tile_size not in SUPPORTED_TILE_SIZES:
        raise AssetError(f"unsupported tile size: {tile_size!r}")
    return tile_size


def _scaled(value: int, tile_size: int) -> int:
    return max(1, round(value * tile_size / 30))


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


def _supersampled_tile(
    geometry: str,
    content: str,
    tile_size: int,
) -> tuple[int, bytearray]:
    tile_size = _require_tile_size(tile_size)
    try:
        directions = _DIRECTIONS[geometry]
    except KeyError as error:
        raise AssetError(f"unknown tile geometry: {geometry!r}") from error
    if content not in CONTENTS:
        raise AssetError(f"unknown tile content: {content!r}")

    size = tile_size * SUPERSAMPLE
    pixels = bytearray(BOARD_COLOR * (size * size))
    center = size // 2
    half_line = _scaled(2, tile_size)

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
        _draw_circle(
            pixels,
            size,
            center,
            center,
            _scaled(STAR_POINT_RADIUS, tile_size),
            GRID_COLOR,
        )

    if content != "empty":
        color_name = content.removesuffix("_last")
        edge = BLACK_EDGE if color_name == "black" else WHITE_EDGE
        fill = BLACK_COLOR if color_name == "black" else WHITE_COLOR
        _draw_circle(
            pixels,
            size,
            center,
            center,
            _scaled(33, tile_size),
            edge,
        )
        _draw_circle(
            pixels,
            size,
            center,
            center,
            _scaled(29, tile_size),
            fill,
        )

        highlight = (
            (67, 70, 69)
            if color_name == "black"
            else (255, 255, 249)
        )
        highlight_offset = _scaled(10, tile_size)
        _draw_circle(
            pixels,
            size,
            center - highlight_offset,
            center - highlight_offset,
            _scaled(5, tile_size),
            highlight,
        )

        if content.endswith("_last"):
            _draw_circle(
                pixels,
                size,
                center,
                center,
                _scaled(8, tile_size),
                LAST_RING,
            )
            _draw_circle(
                pixels,
                size,
                center,
                center,
                _scaled(5, tile_size),
                LAST_COLOR,
            )

    return size, pixels


def tile_rgb(
    geometry: str,
    content: str,
    tile_size: int,
) -> tuple[int, int, bytes]:
    tile_size = _require_tile_size(tile_size)
    source_size, source = _supersampled_tile(
        geometry,
        content,
        tile_size,
    )
    output = bytearray()

    for output_y in range(tile_size):
        for output_x in range(tile_size):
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

    return tile_size, tile_size, bytes(output)


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    checksum = binascii.crc32(kind)
    checksum = binascii.crc32(data, checksum) & 0xFFFFFFFF
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", checksum)
    )


def encode_png(width: int, height: int, pixels: bytes) -> bytes:
    if len(pixels) != width * height * 3:
        raise AssetError("RGB byte count does not match PNG dimensions")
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


def png_bytes(geometry: str, content: str, tile_size: int) -> bytes:
    width, height, pixels = tile_rgb(geometry, content, tile_size)
    return encode_png(width, height, pixels)


def png_dimensions(content: bytes) -> tuple[int, int]:
    if not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise AssetError("not a PNG file")
    if content[12:16] != b"IHDR":
        raise AssetError("PNG does not begin with IHDR")
    return struct.unpack(">II", content[16:24])


def asset_filename(geometry: str, content: str) -> str:
    if geometry not in GEOMETRIES or content not in CONTENTS:
        raise AssetError(
            f"unsupported tile variant: {geometry!r}, {content!r}"
        )
    return f"{geometry}-{content}.png"


def expected_assets(tile_size: int) -> dict[str, bytes]:
    tile_size = _require_tile_size(tile_size)
    return {
        asset_filename(geometry, content): png_bytes(
            geometry,
            content,
            tile_size,
        )
        for geometry in GEOMETRIES
        for content in CONTENTS
    }


def generate_assets(directory: Path, tile_size: int) -> tuple[Path, ...]:
    if not isinstance(directory, Path):
        raise AssetError("asset directory must be a path")
    directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for filename, content in expected_assets(tile_size).items():
        path = directory / filename
        path.write_bytes(content)
        paths.append(path)
    return tuple(paths)
