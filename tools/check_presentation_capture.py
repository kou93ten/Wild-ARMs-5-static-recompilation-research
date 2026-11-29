"""Check every paired GPU presentation in a capture_native_present sequence.

Uses only the Python standard library, including for RGBA PNG decoding.
The dialogue check compares the detected GS panel rectangle pixel for pixel;
the rest of the exact-size scene may legitimately differ from the GS image.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import struct
import zlib
from pathlib import Path


COMPOSITE = re.compile(
    r"\[present-capture\] composite frame (\d+) index (\d+) ready (\d+) "
    r"flags (\d+) scene-drawn (\d+) dialogue (\d+),(\d+)-(\d+),(\d+)"
)
FALLBACK = 4096 | 8192 | 65536 | 4194304 | 33554432
PANEL = 262144


def png_pixels(path: Path) -> tuple[int, int, int, bytes]:
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Invalid PNG: {path}")
    position = 8
    compressed = bytearray()
    width = height = channels = 0
    while position < len(data):
        length = struct.unpack_from(">I", data, position)[0]
        kind = data[position + 4 : position + 8]
        chunk = data[position + 8 : position + 8 + length]
        position += length + 12
        if kind == b"IHDR":
            width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", chunk)
            if depth != 8 or color not in (2, 6) or compression or filtering or interlace:
                raise ValueError(f"Unsupported PNG format: {path}")
            channels = 4 if color == 6 else 3
        elif kind == b"IDAT":
            compressed.extend(chunk)
        elif kind == b"IEND":
            break
    stride = width * channels
    raw = zlib.decompress(compressed)
    if len(raw) != height * (stride + 1):
        raise ValueError(f"Incorrect PNG data length: {path}")
    if all(raw[y * (stride + 1)] == 0 for y in range(height)):
        # The diagnostic runner writes unfiltered rows. Copying those rows in
        # C avoids a per-channel Python filter loop for hundreds of frames.
        pixels = b"".join(raw[y * (stride + 1) + 1 : (y + 1) * (stride + 1)]
                          for y in range(height))
        return width, height, channels, pixels
    pixels = bytearray(height * stride)
    previous = bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        filtering = raw[start]
        row = bytearray(raw[start + 1 : start + 1 + stride])
        for i in range(stride):
            left = row[i - channels] if i >= channels else 0
            above = previous[i]
            upper_left = previous[i - channels] if i >= channels else 0
            if filtering == 1:
                row[i] = (row[i] + left) & 255
            elif filtering == 2:
                row[i] = (row[i] + above) & 255
            elif filtering == 3:
                row[i] = (row[i] + (left + above) // 2) & 255
            elif filtering == 4:
                prediction = left + above - upper_left
                distances = (abs(prediction - left), abs(prediction - above), abs(prediction - upper_left))
                predictor = (left, above, upper_left)[distances.index(min(distances))]
                row[i] = (row[i] + predictor) & 255
            elif filtering != 0:
                raise ValueError(f"Unsupported PNG row filter {filtering}: {path}")
        pixels[y * stride : (y + 1) * stride] = row
        previous = row
    return width, height, channels, bytes(pixels)


def panel_equal(
    present: tuple[int, int, int, bytes],
    reference: tuple[int, int, int, bytes],
    bounds: tuple[int, int, int, int],
    aspect: float,
) -> bool:
    width, height, channels, pixels = present
    if (width, height, channels) != reference[:3]:
        return False
    vw = min(float(width), float(height) * aspect)
    vh = vw / aspect
    left, top = (width - vw) / 2, (height - vh) / 2
    x0, y0, x1, y1 = bounds
    left_px = max(0, math.ceil(left + x0 / 512 * vw - 0.5))
    right_px = min(width, math.ceil(left + x1 / 512 * vw - 0.5))
    top_px = max(0, math.ceil(top + y0 / 448 * vh - 0.5))
    bottom_px = min(height, math.ceil(top + y1 / 448 * vh - 0.5))
    if right_px <= left_px or bottom_px <= top_px:
        return False
    for y in range(top_px, bottom_px):
        start = (y * width + left_px) * channels
        end = (y * width + right_px) * channels
        if pixels[start:end] != reference[3][start:end]:
            return False
    return True


def region_error(
    present: tuple[int, int, int, bytes],
    reference: tuple[int, int, int, bytes],
    region: tuple[int, int, int, int, float],
) -> float:
    width, height, channels, pixels = present
    x0, y0, x1, y1, _ = region
    left = round(x0 * width / 1920)
    top = round(y0 * height / 1080)
    right = round(x1 * width / 1920)
    bottom = round(y1 * height / 1080)
    if not (0 <= left < right <= width and 0 <= top < bottom <= height):
        raise ValueError(f"Invalid scaled region: {region}")
    error = 0
    for y in range(top, bottom):
        for x in range(left, right):
            offset = (y * width + x) * channels
            error += sum(abs(pixels[offset + c] - reference[3][offset + c]) for c in range(3))
    return error / ((right - left) * (bottom - top) * 3)


def tile_luminance(image: tuple[int, int, int, bytes]) -> tuple[float, ...]:
    """Small spatial summary for paired frame-to-frame change checks."""
    width, height, channels, pixels = image
    values = []
    for tile_y in range(9):
        for tile_x in range(16):
            total = 0
            for sample_y in range(8):
                y = min(height - 1, ((tile_y * 8 + sample_y) * height * 2 + height) // (9 * 8 * 2))
                for sample_x in range(8):
                    x = min(width - 1, ((tile_x * 8 + sample_x) * width * 2 + width) // (16 * 8 * 2))
                    offset = (y * width + x) * channels
                    total += sum(pixels[offset + color] for color in range(3))
            values.append(total / (8 * 8 * 3))
    return tuple(values)


def check(manifest_path: Path, expect: str, regions: tuple[tuple[int, int, int, int, float], ...] = (),
          continuous_ready: bool = False, synchronized_static_gs: bool = False,
          timeline: Path | None = None, max_temporal_residual: float | None = None,
          min_gameplay_frames: int = 0, temporal_metric: str = "max",
          seam_checks: tuple[tuple[int, int, int, int, int, float], ...] = (),
          min_regions: tuple[tuple[int, int, int, int, float], ...] = ()) -> None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    captures = manifest["captures"]
    if not captures or len(captures) != manifest["capture_count"]:
        raise ValueError("Incomplete presentation sequence")
    log = Path(manifest["log"]).read_text(encoding="utf-8", errors="replace")
    if re.search(r"WebGPU validation error|Validation Error", log, re.IGNORECASE):
        raise ValueError("WebGPU validation error in runner log")
    states = {int(m[2]): m for m in COMPOSITE.finditer(log)}
    ratio = manifest["aspect"].split(":")
    aspect = int(ratio[0]) / int(ratio[1])
    ready_count = panel_count = exact_count = fallback_count = equal_count = 0
    previous_frame = -1
    previous_present = previous_reference = None
    previous_ready = False
    previous_tiles = previous_reference_tiles = None
    timeline_rows = []
    temporal_failures = []
    first_frame = captures[0]["frame"]
    for expected_index, capture in enumerate(captures):
        index = capture["index"]
        if index != expected_index:
            raise ValueError(f"Missing or out-of-order presentation {expected_index}")
        if capture["frame"] < previous_frame:
            raise ValueError(f"Presentation {index} moved backward in game frames")
        previous_frame = capture["frame"]
        state = states.get(index)
        if state is None:
            raise ValueError(f"Presentation {index} has no composite log")
        if int(state[1]) != capture["frame"]:
            raise ValueError(f"Presentation {index} has an incorrect frame label")
        present = png_pixels(Path(capture["present"]))
        reference = png_pixels(Path(capture["reference"]))
        if present[:3] != reference[:3]:
            raise ValueError(f"Presentation {index} dimensions differ")
        for left, line, right, top, bottom, minimum in seam_checks:
            width, height, channels, pixels = present
            if not (0 <= left < line < right < width and 0 <= top < bottom <= height):
                raise ValueError("Seam check lies outside the captured image")
            contrast = 0.0
            for y in range(top, bottom):
                def luma(x: int) -> float:
                    offset = (y * width + x) * channels
                    return sum(pixels[offset:offset + 3]) / 3
                contrast += luma(line) - (luma(left) + luma(right)) / 2
            contrast /= bottom - top
            if contrast < minimum:
                raise ValueError(f"Presentation {index} vertical seam at x={line}: "
                                 f"contrast {contrast:.2f} below {minimum}")
        if timeline is not None or max_temporal_residual is not None:
            exact_tiles = tile_luminance(present)
            gs_tiles = tile_luminance(reference)
            spatial_error = sum(abs(a - b) for a, b in zip(exact_tiles, gs_tiles)) / len(exact_tiles)
            if previous_tiles is None:
                residual_max = residual_p95 = 0.0
            else:
                residuals = sorted(abs((a - p) - (b - q)) for a, p, b, q in
                                   zip(exact_tiles, previous_tiles, gs_tiles, previous_reference_tiles))
                residual_max = residuals[-1]
                residual_p95 = residuals[int(0.95 * (len(residuals) - 1))]
            timeline_rows.append({"index": index, "frame": capture["frame"],
                                  "spatial_luma_error": round(spatial_error, 3),
                                  "temporal_residual_p95": round(residual_p95, 3),
                                  "temporal_residual_max": round(residual_max, 3),
                                  "matches_gs": capture["matches_gs"]})
            selected_residual = residual_max if temporal_metric == "max" else residual_p95
            if max_temporal_residual is not None and selected_residual > max_temporal_residual:
                temporal_failures.append((index, capture["frame"], selected_residual))
            previous_tiles, previous_reference_tiles = exact_tiles, gs_tiles
        matches = present[3] == reference[3]
        equal_count += matches
        if matches != capture["matches_gs"]:
            raise ValueError(f"Presentation {index} manifest comparison is stale")
        ready, flags = int(state[3]), int(state[4])
        if continuous_ready and ready_count and not ready:
            raise ValueError(f"Presentation {index} dropped the exact scene after it became ready")
        if (synchronized_static_gs and ready and previous_ready and
            reference[3] == previous_reference[3] and present[3] != previous_present[3]):
            raise ValueError(f"Presentation {index} changed native pixels while GS held its previous picture")
        if ready:
            ready_count += 1
            if not flags & FALLBACK:
                for region in min_regions:
                    error = region_error(present, reference, region)
                    if error < region[4]:
                        raise ValueError(f"Presentation {index} region {region[:4]} error {error:.3f} below {region[4]}")
                for region in regions:
                    error = region_error(present, reference, region)
                    if error > region[4]:
                        raise ValueError(f"Presentation {index} region {region[:4]} error {error:.3f} exceeds {region[4]}")
                    print(f"  region {region[:4]} MAE={error:.3f}")
            if flags & FALLBACK:
                fallback_count += 1
                if not matches:
                    raise ValueError(f"Presentation {index} should preserve the GS fallback")
            elif flags & PANEL:
                panel_count += 1
                bounds = tuple(int(state[n]) for n in range(6, 10))
                if not panel_equal(present, reference, bounds, aspect):
                    raise ValueError(f"Presentation {index} changes pixels inside the dialogue panel")
                if not matches:
                    exact_count += 1
            elif not matches:
                exact_count += 1
        elif not matches:
            raise ValueError(f"Presentation {index} differs from GS before the exact scene is ready")
        print(f"p{index} f{capture['frame']} ready={ready} flags={flags} GS={'equal' if matches else 'different'}")
        previous_present, previous_reference, previous_ready = present, reference, bool(ready)
    # A display presentation can repeat one game frame near a vblank. Allow a
    # small number of repeats while still rejecting a 30 Hz game presented
    # twice per frame and counting all requested 60 Hz pictures.
    min_span = min_gameplay_frames - max(2, min_gameplay_frames // 50)
    if min_gameplay_frames and (len(captures) < min_gameplay_frames or
                                captures[-1]["frame"] - first_frame < min_span):
        raise ValueError(f"Capture does not span {min_gameplay_frames} presentations at gameplay cadence: "
                         f"{len(captures)} presentations, frames {first_frame}-{captures[-1]['frame']}")
    if timeline is not None:
        timeline.parent.mkdir(parents=True, exist_ok=True)
        with timeline.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=timeline_rows[0].keys())
            writer.writeheader()
            writer.writerows(timeline_rows)
    if expect == "gs-only" and (ready_count or equal_count != len(captures)):
        raise ValueError("GS-only menu unexpectedly entered the exact scene or diverged from GS")
    if ready_count == 0 and expect != "gs-only":
        raise ValueError("The sequence never presented a ready exact scene")
    if expect == "fallback" and fallback_count != ready_count:
        raise ValueError("A presentation left the expected GS fallback")
    if expect == "panel" and (panel_count != ready_count or exact_count == 0):
        raise ValueError("The dialogue panel or surrounding exact scene was not maintained")
    if expect == "exact" and (fallback_count or panel_count or exact_count == 0):
        raise ValueError("The ordinary exact scene was replaced by a fallback")
    if temporal_failures:
        sample = ", ".join(f"p{i}/f{frame}={residual:.1f}" for i, frame, residual in temporal_failures[:8])
        raise ValueError(f"{len(temporal_failures)} temporal {temporal_metric} residuals exceed "
                         f"{max_temporal_residual}: {sample}")
    print(f"PASS: {len(captures)} presentations; ready={ready_count}, fallback={fallback_count}, panel={panel_count}, exact={exact_count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--expect", choices=("mixed", "fallback", "panel", "exact", "gs-only"), default="mixed")
    parser.add_argument("--roi", action="append", default=[],
                        help="x0,y0,x1,y1,max-MAE at a 1920x1080 reference size; checks every ready exact presentation")
    parser.add_argument("--min-roi-error", action="append", default=[],
                        help="x0,y0,x1,y1,min-MAE; verifies that exact pixels replace GS in a specified region")
    parser.add_argument("--continuous-ready", action="store_true",
                        help="reject a GS-only presentation after the exact scene first becomes ready")
    parser.add_argument("--synchronized-static-gs", action="store_true",
                        help="reject native image changes when the paired GS image repeats unchanged")
    parser.add_argument("--timeline", type=Path, help="write sampled paired-frame luminance and temporal differences as CSV")
    parser.add_argument("--max-temporal-residual", type=float,
                        help="maximum selected Exact-vs-GS frame-change residual; use scenario-specific limits")
    parser.add_argument("--temporal-metric", choices=("max", "p95"), default="max",
                        help="max detects localized blinking; p95 tolerates sharp edges in moving cameras")
    parser.add_argument("--min-gameplay-frames", type=int, default=0,
                        help="require this many presentations and a game-frame span within 2 percent")
    parser.add_argument("--seam", action="append", default=[],
                        help="left-x,line-x,right-x,top-y,bottom-y,min-contrast; detects dark vertical sprite seams")
    args = parser.parse_args()
    regions = tuple(tuple(map(float, value.split(","))) for value in args.roi)
    if any(len(region) != 5 or any(int(v) != v for v in region[:4]) for region in regions):
        parser.error("--roi requires x0,y0,x1,y1,max-MAE")
    min_regions = tuple(tuple(map(float, value.split(","))) for value in args.min_roi_error)
    if any(len(region) != 5 or any(int(v) != v for v in region[:4]) for region in min_regions):
        parser.error("--min-roi-error requires x0,y0,x1,y1,min-MAE")
    seams = tuple(tuple(map(float, value.split(","))) for value in args.seam)
    if any(len(seam) != 6 or any(int(v) != v for v in seam[:5]) for seam in seams):
        parser.error("--seam requires left-x,line-x,right-x,top-y,bottom-y,min-contrast")
    seams = tuple((*map(int, seam[:5]), seam[5]) for seam in seams)
    check(args.manifest, args.expect, regions, args.continuous_ready, args.synchronized_static_gs,
          args.timeline, args.max_temporal_residual, args.min_gameplay_frames, args.temporal_metric,
          seams, min_regions)
