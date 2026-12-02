"""Upscale collected original portraits and rebuild the local runtime cache."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys

from portrait_texture import convert
from check_presentation_capture import png_pixels


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, default=ROOT / "work/portraits/inventory")
    parser.add_argument("--upscaled", type=Path, default=ROOT / "work/portraits/upscaled-auto")
    parser.add_argument("--output", type=Path, default=ROOT / "work/portraits/cache/portraits.bin")
    parser.add_argument("--waifu2x", type=Path, default=ROOT / "work/portraits/waifu2x/waifu2x-ncnn-vulkan-20250915-windows/waifu2x-ncnn-vulkan.exe")
    args = parser.parse_args()
    if not args.waifu2x.is_file():
        parser.error(f"Missing waifu2x-ncnn-vulkan: {args.waifu2x}")
    groups = sorted(folder for folder in args.inventory.iterdir() if folder.is_dir() and list(folder.glob("*_tex.pgm")))
    if not groups:
        parser.error(f"No portrait dumps under {args.inventory}")
    seen: dict[str, Path] = {}
    for group in groups:
        output_group = args.upscaled / group.name
        output_group.mkdir(parents=True, exist_ok=True)
        for pgm in sorted(group.glob("*_tex.pgm")):
            name = pgm.name.removesuffix("_tex.pgm")
            match = re.search(r"-(\d+)x(\d+)$", name)
            if not match:
                raise ValueError(f"Portrait dump has no dimensions: {pgm}")
            width, height = map(int, match.groups())
            source = convert(group / name, height)
            output = output_group / (name + ".png")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            # Large 128x128 dialogue and 256x128 party art use 2x. The
            # ncnn 4x path yielded zero alpha for these textures in testing.
            scale, denoise = (4, 1) if width == 128 and height == 54 else (2, 0)
            if output.is_file():
                out_width, out_height, channels, rgba = png_pixels(output)
                if (out_width, out_height, channels) == (width * scale, height * scale, 4) and any(rgba[3::4]):
                    seen.setdefault(digest, output)
                    continue
                output.unlink()
            if digest in seen:
                shutil.copyfile(seen[digest], output)
                continue
            result = subprocess.run([str(args.waifu2x), "-i", str(source), "-o", str(output),
                                     "-n", str(denoise), "-s", str(scale)],
                                    cwd=args.waifu2x.parent, capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(f"waifu2x failed for {source}: {result.stderr}")
            out_width, out_height, channels, rgba = png_pixels(output)
            if (out_width, out_height, channels) != (width * scale, height * scale, 4) or not any(rgba[3::4]):
                raise ValueError(f"Invalid restored portrait output: {output}")
            seen[digest] = output
            print(f"Restored {source.name} at {scale}x")
    command = [sys.executable, str(ROOT / "tools/build_portrait_cache.py")]
    for group in groups:
        command.extend(["--inventory", str(group), "--upscaled", str(args.upscaled / group.name)])
    command.extend(["--output", str(args.output)])
    subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
