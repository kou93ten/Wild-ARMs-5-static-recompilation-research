"""Convert a PSMT8 portrait dump and its GS palette into a source RGBA PNG."""

from __future__ import annotations

import argparse
from pathlib import Path
import struct
import zlib


def chunk(name: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + name + payload + struct.pack(">I", zlib.crc32(name + payload))


def convert(prefix: Path, height: int) -> Path:
    source = prefix.with_name(prefix.name + "_tex.pgm").read_bytes()
    magic, dims, peak, indices = source.split(b"\n", 3)
    if magic != b"P5" or peak != b"255":
        raise ValueError(f"Unsupported portrait texture dump: {prefix}")
    width, stored_height = map(int, dims.split())
    if height < 1 or height > stored_height:
        raise ValueError(f"Height {height} exceeds the texture dump: {prefix}")
    palette = [int(line.split()[1], 16) for line in prefix.with_name(prefix.name + "_clut.txt").read_text().splitlines()]
    rows = []
    for y in range(height):
        row = bytearray(b"\0")
        for index in indices[y * width:(y + 1) * width]:
            color = palette[index]
            row.extend((color & 255, (color >> 8) & 255, (color >> 16) & 255,
                        min(255, ((color >> 24) & 255) * 2)))
        rows.append(row)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
    png += chunk(b"IEND", b"")
    out = prefix.with_suffix(".png")
    out.write_bytes(png)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("--height", type=int, required=True)
    args = parser.parse_args()
    print(convert(args.prefix, args.height))


if __name__ == "__main__":
    main()
