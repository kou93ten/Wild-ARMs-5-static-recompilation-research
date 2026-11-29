"""Losslessly recompress a diagnostic PNG sequence after validation.

Only files named by a capture manifest are touched. The manifest's pixel
comparisons remain valid because the image dimensions and pixels are checked
before each atomic replacement.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import struct
import zlib

from check_presentation_capture import png_pixels


SIGNATURE = b"\x89PNG\r\n\x1a\n"


def chunk(kind: bytes, payload: bytes) -> bytes:
    return (struct.pack(">I", len(payload)) + kind + payload +
            struct.pack(">I", zlib.crc32(kind + payload) & 0xffffffff))


def compact_png(path: Path) -> tuple[int, int]:
    width, height, channels, pixels = png_pixels(path)
    stride = width * channels
    rows = (b"\0" + pixels[y * stride:(y + 1) * stride] for y in range(height))
    compressed = zlib.compress(b"".join(rows), 3)
    content = (SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8,
                                                    6 if channels == 4 else 2, 0, 0, 0)) +
               chunk(b"IDAT", compressed) + chunk(b"IEND", b""))
    original = path.stat().st_size
    if len(content) >= original:
        return original, original
    temporary = path.with_name(path.name + ".recompressing")
    try:
        temporary.write_bytes(content)
        if png_pixels(temporary) != (width, height, channels, pixels):
            raise ValueError(f"Pixel verification failed: {path}")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return original, len(content)


def compact_manifest(manifest: Path) -> dict:
    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    files = {Path(entry[key]).resolve() for entry in data["captures"]
             for key in ("present", "reference") if entry.get(key)}
    folder = manifest.parent.resolve()
    if any(folder not in path.parents or path.suffix.lower() != ".png" for path in files):
        raise ValueError("Capture manifest points to a PNG outside its own folder")
    before = after = 0
    for index, path in enumerate(sorted(files), 1):
        start, end = compact_png(path)
        before += start
        after += end
        if index % 100 == 0:
            print(f"Recompressed {index}/{len(files)} images", flush=True)
    report = {"manifest": str(manifest.resolve()), "images": len(files),
              "bytes_before": before, "bytes_after": after}
    (folder / "compaction.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    result = compact_manifest(parser.parse_args().manifest)
    print(f"{result['images']} images: {result['bytes_before']:,} -> {result['bytes_after']:,} bytes")
