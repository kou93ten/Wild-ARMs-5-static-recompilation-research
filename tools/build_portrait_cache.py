"""Pack locally extracted, upscaled Wild ARMs 5 portraits for the GS sampler.

The input PNGs come from PS2_DUMP_PORTRAITS_DIR and must be upscales of those
exact dumps. The cache is local game artwork and is intentionally not checked in.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

from check_presentation_capture import png_pixels


MAGIC = 0x50354157  # WA5P in little endian
SAMPLE_POINTS = ((1, 8, 1, 4), (3, 8, 1, 2), (5, 8, 3, 4), (7, 8, 1, 3))


def source_pixels(prefix: Path, width: int, height: int) -> tuple[bytes, list[int]]:
    pgm = prefix.with_name(prefix.name + "_tex.pgm").read_bytes()
    magic, dimensions, peak, indices = pgm.split(b"\n", 3)
    if magic != b"P5" or peak != b"255":
        raise ValueError(f"Unsupported texture dump: {prefix}")
    dump_width, dump_height = map(int, dimensions.split())
    if (dump_width != width or dump_height < height):
        raise ValueError(f"Unexpected source dimensions: {prefix}")
    palette = [int(line.split()[1], 16) for line in prefix.with_name(prefix.name + "_clut.txt").read_text().splitlines()]
    return indices, palette


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, action="append", required=True)
    parser.add_argument("--upscaled", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if len(args.inventory) != len(args.upscaled):
        parser.error("Each inventory needs a matching upscaled directory")

    assets: list[dict] = []
    signatures: dict[tuple[int, ...], str] = {}
    for inventory, upscaled in zip(args.inventory, args.upscaled):
        for pgm in sorted(inventory.glob("*_tex.pgm")):
            name = pgm.name.removesuffix("_tex.pgm")
            match = re.search(r"-(\d+)x(\d+)$", name)
            if match is None:
                raise ValueError(f"Missing source dimensions in {pgm.name}")
            width, height = map(int, match.groups())
            prefix = inventory / name
            indices, palette = source_pixels(prefix, width, height)
            signature = tuple(
                palette[indices[(height * yn // yd) * width + width * xn // xd]]
                for xn, xd, yn, yd in SAMPLE_POINTS
            )
            key = (width, height, *signature)
            source_rgba = b"".join(struct.pack("<I", palette[index]) for index in indices[:width * height])
            source_hash = hashlib.sha256(source_rgba).hexdigest()
            if key in signatures:
                if signatures[key] != source_hash:
                    raise ValueError(f"Portrait signature collision: {prefix}")
                continue
            signatures[key] = source_hash
            png = upscaled / (name + ".png")
            out_width, out_height, channels, pixels = png_pixels(png)
            if channels != 4 or out_width % width or out_height % height or out_width // width != out_height // height:
                raise ValueError(f"Upscaled PNG must be RGBA with equal integer scale: {png}")
            scale = out_width // width
            if scale not in (2, 4):
                raise ValueError(f"Unsupported upscale factor {scale}: {png}")
            if not any(pixels[3::4]):
                raise ValueError(f"Upscaled PNG lost its alpha: {png}")
            rgba = []
            for offset in range(0, len(pixels), 4):
                r, g, b, a = pixels[offset:offset + 4]
                rgba.append(r | (g << 8) | (b << 16) | (min(128, (a + 1) // 2) << 24))
            assets.append(dict(name=name, source=[width, height], scale=scale,
                               signature=signature, pixels=rgba, upscaled=str(png)))

    if not assets:
        raise ValueError("No portrait textures were found")
    header_words = 1 + len(assets) * 8
    words = [len(assets)] + [0] * (len(assets) * 8)
    for asset_index, asset in enumerate(assets):
        start = 1 + asset_index * 8
        width, height = asset["source"]
        words[start:start + 8] = [width, height, asset["scale"], *asset["signature"], len(words)]
        words.extend(asset["pixels"])
    assert len(words) > header_words
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(struct.pack("<III", MAGIC, 1, len(words)) + struct.pack(f"<{len(words)}I", *words))
    report = [{k: v for k, v in asset.items() if k != "pixels"} for asset in assets]
    args.output.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Packed {len(assets)} portraits into {args.output} ({args.output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(1) from exc
