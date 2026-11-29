"""Run opt-in, headless Exact-versus-GS visual scenarios from local states.

The checked-in catalog contains only fixture paths and hashes. States, cards,
captures, logs, and input plans stay under ignored work/ directories.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys

from check_presentation_capture import png_pixels


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CATALOG = ROOT / "visual_validation_catalog.json"
OUTPUT = ROOT / "work/visual-validation"
RUNNER_DIR = ROOT / "external/ps2-native-recomp/build/native-wildarms5"
DEFAULT_RUNNER = RUNNER_DIR / "ps2run.exe"
STAGED_RUNNER = RUNNER_DIR / "ps2run-next.exe"
RUNNER = Path(os.environ["WA5_VISUAL_RUNNER"]) if os.environ.get("WA5_VISUAL_RUNNER") else (
    STAGED_RUNNER if STAGED_RUNNER.is_file() and (
        not DEFAULT_RUNNER.is_file() or STAGED_RUNNER.stat().st_mtime > DEFAULT_RUNNER.stat().st_mtime
    ) else DEFAULT_RUNNER
)
ELF = ROOT / "external/ps2-native-recomp/games/wildarms5/disc/SLUS_216.15"
DISC = Path(r"D:\Emulation\PS2\Wild Arms V\WildArmsV.iso")
EVIDENCE_ROOT = Path(os.environ.get("WA5_VISUAL_CAPTURE_ROOT", str(DISC.parent / "visual-validation-evidence")))
POWERSHELL = shutil.which("pwsh.exe") or shutil.which("powershell.exe")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def catalog_scenarios(path: Path) -> dict[str, dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("version") != 1 or not isinstance(data.get("scenarios"), list):
        raise ValueError("Expected visual catalog version 1 with scenarios")
    scenarios = {}
    for item in data["scenarios"]:
        name = item["id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name) or name in scenarios:
            raise ValueError(f"Invalid or repeated scenario ID: {name}")
        if item["presentations"] < item["target_fps"] * 5 or item["presentations"] > 600:
            raise ValueError(f"{name}: capture must be at least five seconds and at most 600 presentations")
        if item["capture_frame"] <= item["source_frame"]:
            raise ValueError(f"{name}: capture must begin after the source frame")
        for key in ("state", "card"):
            candidate = Path(item[key])
            if candidate.is_absolute() or ".." in candidate.parts or candidate.parts[0] != "work":
                raise ValueError(f"{name}: {key} must be a relative work/ path")
        scenarios[name] = item
    return scenarios


def preflight(item: dict) -> list[str]:
    errors = []
    if not POWERSHELL:
        errors.append("PowerShell executable not found")
    for label, path in (("runner", RUNNER), ("game ELF", ELF), ("disc", DISC)):
        if not path.is_file():
            errors.append(f"missing {label}: {path}")
    for key in ("state", "card"):
        path = ROOT / item[key]
        if not path.is_file():
            errors.append(f"missing {key}: {path}")
            continue
        if sha256(path) != item[f"{key}_sha256"].lower():
            errors.append(f"{key} hash mismatch: {path}")
    state = ROOT / item["state"]
    if state.is_file():
        with state.open("rb") as stream:
            header = stream.read(12)
        if len(header) != 12 or header[:8] != b"PS2STATE" or not 4 <= int.from_bytes(header[8:], "little") <= 9:
            errors.append(f"state is not native PS2STATE v4-v9: {state}")
    return errors


def write_summary(folder: Path, summary: dict) -> None:
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    lines = [f"# Visual validation: {summary['scenario']}", "", f"Verdict: **{summary['verdict']}**", ""]
    if summary.get("error"):
        lines.extend([f"Failure: {summary['error']}", ""])
    lines.extend([f"Source: `{summary['state']}`", f"Input: `{summary['input_plan']}`", ""])
    if summary.get("capture_manifest"):
        lines.extend([f"Paired frames: `{summary['capture_manifest']}`", ""])
    if summary.get("gs_anchors"):
        lines.extend([f"Independent GS replays: `{summary['gs_anchors']}`", ""])
    if summary.get("compaction"):
        compact = summary["compaction"]
        lines.extend([f"Lossless PNG evidence: {compact['bytes_before']:,} → {compact['bytes_after']:,} bytes.", ""])
    lines.extend(["Evidence: `capture.log`, `check.log`, `timeline.csv`, and `review.html` when available.", ""])
    (folder / "summary.md").write_text("\n".join(lines), encoding="utf-8")


def write_review(folder: Path, manifest: Path) -> None:
    timeline = folder / "timeline.csv"
    if not timeline.is_file():
        return
    frames = json.loads(manifest.read_text(encoding="utf-8-sig"))["captures"]
    with timeline.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        return
    ranked = sorted(rows, key=lambda row: float(row["temporal_residual_max"]), reverse=True)
    indices = {0, len(frames) // 2, len(frames) - 1}
    indices.update(int(row["index"]) for row in ranked[:12])
    parts = ["<!doctype html><meta charset='utf-8'><title>Paired visual review</title>",
             "<style>body{font:16px sans-serif;background:#191919;color:#eee}"
             "img{width:48%;height:auto}section{margin:2em 0;border-top:1px solid #777}"
             "a{color:#9cf}</style>", "<h1>Exact / GS paired review</h1>",
             "<p>First, middle, last, and twelve largest sampled frame-change differences.</p>"]
    for index in sorted(indices):
        if index >= len(frames):
            continue
        frame, row = frames[index], rows[index]
        links = []
        for key in ("present", "reference"):
            try:
                relative = os.path.relpath(frame[key], folder).replace("\\", "/")
            except ValueError:
                relative = Path(frame[key]).resolve().as_uri()
            links.append(f"<img src='{html.escape(relative, quote=True)}' alt='{key} frame {frame['frame']}'>")
        parts.append(f"<section><h2>Presentation {index}, game frame {frame['frame']}</h2>"
                     f"<p>Temporal residual {row['temporal_residual_max']}; sampled spatial error "
                     f"{row['spatial_luma_error']}</p>{''.join(links)}</section>")
    (folder / "review.html").write_text("\n".join(parts) + "\n", encoding="utf-8")


def check_capture(item: dict, manifest: Path, folder: Path, summary: dict) -> None:
    capture = json.loads(manifest.read_text(encoding="utf-8-sig"))
    for key, capture_key in (("state", "state_sha256"), ("card", "card_source_sha256")):
        actual = capture.get(capture_key) or sha256(ROOT / item[key])
        if actual.lower() != item[f"{key}_sha256"].lower():
            raise RuntimeError(f"{key} hash differs from the catalog")
    if (Path(capture["state"]).resolve() != (ROOT / item["state"]).resolve() or
        Path(capture["card_source"]).resolve() != (ROOT / item["card"]).resolve() or
        capture["capture_count"] != item["presentations"] or
        capture["frame_requested"] != item["capture_frame"] or
        capture["axes"] != item["axes"] or capture["presses"] != item["presses"] or
        capture["requested_resolution"] != f"{item['resolution'][0]}x{item['resolution'][1]}" or
        capture["aspect"] != item["aspect"] or not capture["scene_probe"]):
        raise RuntimeError("capture metadata differs from the catalog scenario")
    checker = [sys.executable, str(ROOT / "tools/check_presentation_capture.py"), str(manifest),
               "--expect", item["expect"], "--continuous-ready", "--synchronized-static-gs",
               "--min-gameplay-frames", str(item["target_fps"] * 5),
               "--timeline", str(folder / "timeline.csv"),
               "--max-temporal-residual", str(item["max_temporal_residual"]),
               "--temporal-metric", item.get("temporal_metric", "max")]
    for roi in item["roi"]:
        checker.extend(("--roi", roi))
    for roi in item.get("min_roi_error", []):
        checker.extend(("--min-roi-error", roi))
    for seam in item.get("seams", []):
        checker.extend(("--seam", seam))
    summary["check_command"] = checker
    print(f"Checking paired sequence: {manifest}", flush=True)
    with (folder / "check.log").open("w", encoding="utf-8") as log:
        result = subprocess.run(checker, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=False)
    if result.returncode:
        lines = (folder / "check.log").read_text(encoding="utf-8", errors="replace").splitlines()
        tail = lines[-1] if lines else "checker produced no output"
        raise RuntimeError(f"sequence check failed: {tail}")
    summary["verdict"] = "pass"


def compare_gs_anchor(exact: dict, gs: dict) -> dict:
    if (gs["scene_probe"] or gs["gs_scale"] != exact["gs_scale"] or
        gs["runner_sha256"] != exact["runner_sha256"] or
        gs["requested_resolution"] != exact["requested_resolution"] or
        gs["aspect"] != exact["aspect"] or gs["axes"] != exact["axes"] or
        gs["presses"] != exact["presses"]):
        raise RuntimeError("independent GS replay settings differ from the Exact capture")
    def pixel_digest(path: Path) -> str:
        width, height, channels, pixels = png_pixels(path)
        digest = hashlib.sha256()
        digest.update(f"{width}x{height}x{channels}:".encode("ascii"))
        digest.update(pixels)
        return digest.hexdigest()

    gs_frames = [entry["frame"] for entry in gs["captures"]]
    references = [(entry["frame"], entry["index"], pixel_digest(Path(entry["reference"])))
                  for entry in exact["captures"]
                  if min(gs_frames) - 3 <= entry["frame"] <= max(gs_frames) + 3]
    matches = []
    for entry in gs["captures"]:
        digest = pixel_digest(Path(entry["present"]))
        nearby = [(abs(frame - entry["frame"]), index, frame) for frame, index, reference_digest in references
                  if abs(frame - entry["frame"]) <= 3 and digest == reference_digest]
        nearest = min(nearby) if nearby else None
        matches.append({"gs_index": entry["index"], "gs_frame": entry["frame"],
                        "exact_index": nearest[1] if nearest else None,
                        "exact_frame": nearest[2] if nearest else None,
                        "pixel_equal": nearest is not None})
    if sum(match["pixel_equal"] for match in matches) < 4:
        raise RuntimeError(f"independent GS replay matched only "
                           f"{sum(match['pixel_equal'] for match in matches)}/{len(matches)} images")
    return {"matches": matches, "matched": sum(match["pixel_equal"] for match in matches)}


def verify_independent_gs(item: dict, exact_manifest: Path, folder: Path, plan: Path) -> None:
    exact = json.loads(exact_manifest.read_text(encoding="utf-8-sig"))
    entries = exact["captures"]
    if len(entries) < 12:
        raise RuntimeError("independent GS anchors require at least twelve Exact presentations")
    result_file = folder / "gs-anchors.json"
    report = {"exact_capture": str(exact_manifest), "anchors": []}
    width, height = item["resolution"]
    for number, index in enumerate((0, len(entries) // 2, len(entries) - 12), 1):
        frame = max(item["source_frame"] + 1, entries[index]["frame"] - 1)
        command = [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                   str(ROOT / "tools/capture_native_present.ps1"), "-State", str(ROOT / item["state"]),
                   "-CardSource", str(ROOT / item["card"]), "-Frame", str(frame),
                   "-Width", str(width), "-Height", str(height), "-Aspect", item["aspect"],
                   "-ConsecutiveFrames", "6", "-Scale", str(exact["gs_scale"]),
                   "-OutputDirectory", str(EVIDENCE_ROOT),
                   "-RunnerPath", str(RUNNER),
                   "-InputPlan", str(plan)]
        log = folder / f"gs-anchor-{number}.log"
        print(f"Checking independent GS anchor {number}/3 near game frame {frame}", flush=True)
        with log.open("w", encoding="utf-8") as stream:
            process = subprocess.run(command, cwd=ROOT, stdout=stream,
                                     stderr=subprocess.STDOUT, check=False)
        output = log.read_text(encoding="utf-8", errors="replace")
        match = re.search(r"(?m)^Presentations captured: \d+ in (.+)\s*$", output)
        if process.returncode or not match:
            raise RuntimeError(f"independent GS anchor {number} capture failed; inspect {log}")
        gs_manifest = Path(match.group(1).strip()) / "capture.json"
        gs = json.loads(gs_manifest.read_text(encoding="utf-8-sig"))
        anchor = compare_gs_anchor(exact, gs)
        anchor.update({"requested_frame": frame, "gs_capture": str(gs_manifest)})
        report["anchors"].append(anchor)
        result_file.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Independent GS anchors: {result_file}")


def run_scenario(item: dict) -> int:
    name = item["id"]
    folder = OUTPUT / f"{datetime.now():%Y%m%d-%H%M%S}-{name}"
    folder.mkdir(parents=True, exist_ok=False)
    plan = folder / "input.json"
    plan.write_text(json.dumps({"axes": item["axes"], "presses": item["presses"]}, indent=2) + "\n",
                    encoding="utf-8")
    summary = {"scenario": name, "verdict": "fail", "state": str(ROOT / item["state"]),
               "state_sha256": item["state_sha256"], "card": str(ROOT / item["card"]),
               "card_sha256": item["card_sha256"], "input_plan": str(plan),
               "target_fps": item["target_fps"], "presentations": item["presentations"],
               "resolution": item["resolution"], "aspect": item["aspect"],
               "runner_sha256": sha256(RUNNER) if RUNNER.is_file() else None}
    errors = preflight(item)
    if errors:
        summary.update(verdict="blocked by missing fixture", error="; ".join(errors))
        write_summary(folder, summary)
        print(f"BLOCKED {name}: {summary['error']}\n{folder / 'summary.md'}")
        return 2
    width, height = item["resolution"]
    command = [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
               str(ROOT / "tools/capture_native_present.ps1"), "-State", str(ROOT / item["state"]),
               "-CardSource", str(ROOT / item["card"]), "-Frame", str(item["capture_frame"]),
               "-Width", str(width), "-Height", str(height), "-Aspect", item["aspect"],
               "-ConsecutiveFrames", str(item["presentations"]), "-SceneProbe", "-PairReference",
               "-OutputDirectory", str(EVIDENCE_ROOT),
               "-RunnerPath", str(RUNNER),
               "-InputPlan", str(plan)]
    summary["capture_command"] = command
    print(f"Capturing {name}: {item['presentations']} paired presentations", flush=True)
    try:
        with (folder / "capture.log").open("w", encoding="utf-8") as log:
            result = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=False)
        capture_text = (folder / "capture.log").read_text(encoding="utf-8", errors="replace")
        match = re.search(r"(?m)^Presentations captured: \d+ in (.+)\s*$", capture_text)
        if result.returncode or not match:
            raise RuntimeError(f"capture exited {result.returncode}; see capture.log")
        manifest = Path(match.group(1).strip()) / "capture.json"
        if not manifest.is_file():
            raise RuntimeError(f"capture manifest missing: {manifest}")
        summary["capture_manifest"] = str(manifest)
        check_capture(item, manifest, folder, summary)
        verify_independent_gs(item, manifest, folder, plan)
        summary["gs_anchors"] = str(folder / "gs-anchors.json")
        with (folder / "compaction.log").open("w", encoding="utf-8") as log:
            compact = subprocess.run([sys.executable, str(ROOT / "tools/compact_visual_capture.py"),
                                      str(manifest)], cwd=ROOT, stdout=log,
                                     stderr=subprocess.STDOUT, check=False)
        if compact.returncode:
            raise RuntimeError("capture compaction failed; inspect compaction.log")
        summary["compaction"] = json.loads((manifest.parent / "compaction.json").read_text(encoding="utf-8"))
    except (OSError, RuntimeError, ValueError) as exc:
        summary["verdict"] = "fail"
        summary["error"] = str(exc)
    if summary.get("capture_manifest"):
        try:
            write_review(folder, Path(summary["capture_manifest"]))
        except (OSError, ValueError, KeyError, IndexError) as exc:
            summary["review_error"] = str(exc)
    write_summary(folder, summary)
    print(f"{summary['verdict'].upper()} {name}: {folder / 'summary.md'}")
    return 0 if summary["verdict"] == "pass" else 1


def analyze_scenario(item: dict, manifest: Path) -> int:
    folder = OUTPUT / f"{datetime.now():%Y%m%d-%H%M%S}-{item['id']}-reanalyzed"
    folder.mkdir(parents=True, exist_ok=False)
    plan = folder / "input.json"
    plan.write_text(json.dumps({"axes": item["axes"], "presses": item["presses"]}) + "\n", encoding="utf-8")
    summary = {"scenario": item["id"], "verdict": "fail", "state": str(ROOT / item["state"]),
               "input_plan": str(plan), "capture_manifest": str(manifest.resolve()),
               "reanalysis": True}
    try:
        check_capture(item, manifest.resolve(), folder, summary)
    except (OSError, RuntimeError, ValueError) as exc:
        summary["error"] = str(exc)
    write_review(folder, manifest.resolve())
    write_summary(folder, summary)
    print(f"{summary['verdict'].upper()} {item['id']}: {folder / 'summary.md'}")
    return 0 if summary["verdict"] == "pass" else 1


def run_performance(item: dict, repeats: int) -> int:
    name = item["id"]
    folder = OUTPUT / f"{datetime.now():%Y%m%d-%H%M%S}-{name}-performance"
    folder.mkdir(parents=True, exist_ok=False)
    errors = preflight(item)
    summary = {"scenario": name, "verdict": "incomplete", "repeats": repeats,
               "state_sha256": item["state_sha256"], "card_sha256": item["card_sha256"],
               "runner_sha256": sha256(RUNNER) if RUNNER.is_file() else None,
               "runs": []}
    if errors:
        summary.update(verdict="blocked by missing fixture", error="; ".join(errors))
    else:
        width, height = item["resolution"]
        gs_scale = 1 if height <= 480 else 2 if height <= 720 else 3 if height <= 1080 else 4
        for repeat in range(1, repeats + 1):
            for renderer in ("exact", "gs"):
                label = f"{renderer}-{repeat}"
                command = [sys.executable, str(ROOT / "tools/performance_diagnosis.py"),
                           "--state", str(ROOT / item["state"]), "--card", str(ROOT / item["card"]),
                           "--start-frame", str(item["source_frame"]),
                           "--target-fps", str(item["target_fps"]),
                           "--window-size", f"{width}x{height}", "--display-mode", "windowed",
                           "--aspect", item["aspect"], "--renderer", renderer,
                           "--gs-scale", str(gs_scale)]
                for axis in item["axes"]:
                    command.extend(("--axis", axis))
                for press in item["presses"]:
                    command.extend(("--press", press))
                print(f"Measuring {name}: {label}, five seconds after warmup", flush=True)
                with (folder / f"{label}.log").open("w", encoding="utf-8") as log:
                    process = subprocess.run(command, cwd=ROOT, stdout=log,
                                             stderr=subprocess.STDOUT, check=False)
                output = (folder / f"{label}.log").read_text(encoding="utf-8", errors="replace")
                match = re.search(r"(?m)^Report: (.+?report\.md) \(", output)
                run = {"renderer": renderer, "repeat": repeat, "command": command,
                       "exit_code": process.returncode, "log": str(folder / f"{label}.log")}
                if match and Path(match.group(1)).is_file():
                    report_path = Path(match.group(1)).with_suffix(".json")
                    report = json.loads(report_path.read_text(encoding="utf-8"))
                    run.update(report=str(report_path), complete=report["five_second_capture_complete"],
                               measured_frames=report["measured_frames"],
                               frame_p95_ms=report["frame_wall_ms"]["p95"],
                               frame_p99_ms=report["frame_wall_ms"]["p99"],
                               frames_over_budget_by_1ms=report["frames_over_budget_by_1ms"],
                               cpu_core_pct=report["process_cpu_core_pct_aggregate"],
                               gpu_device_pct=report["gpu_device_pct"],
                               gpu_timestamped_frames=report["gpu_timestamped_frames"],
                               worst_frames=report["worst_frames"][:3])
                else:
                    run["error"] = "performance report missing; inspect run log"
                summary["runs"].append(run)
        if all(r.get("complete") and r["exit_code"] == 0 and
               r.get("gpu_device_pct", {}).get("samples", 0) > 0 and
               r.get("gpu_timestamped_frames", 0) > 0 for r in summary["runs"]):
            summary["verdict"] = "captured"
            summary["paired_median_p95_ms"] = {
                renderer: round(statistics.median(r["frame_p95_ms"] for r in summary["runs"]
                                                  if r["renderer"] == renderer), 3)
                for renderer in ("exact", "gs")
            }
        elif any(r.get("complete") and r.get("gpu_timestamped_frames", 0) == 0
                 for r in summary["runs"]):
            summary["error"] = "GPU timestamps unavailable; capture is retained but GPU cause is unverified"
    (folder / "performance.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    lines = [f"# Paired performance: {name}", "", f"Verdict: **{summary['verdict']}**", "",
             "Each run measures at least five seconds after warmup. GPU device percentage covers the whole device.",
             "The frame, picture, and GPU lanes overlap; inspect each linked report before assigning a cause.", ""]
    if summary.get("error"):
        lines.extend([summary["error"], ""])
    for run in summary["runs"]:
        lines.append(f"- {run['renderer']} repeat {run['repeat']}: "
                     f"p95 {run.get('frame_p95_ms', 'n/a')} ms; "
                     f"CPU {run.get('cpu_core_pct', 'n/a')}% of one core; "
                     f"GPU device {run.get('gpu_device_pct', {}).get('median', 'n/a')}%; "
                     f"GPU timestamped frames {run.get('gpu_timestamped_frames', 'n/a')}; "
                     f"report `{run.get('report', run['log'])}`")
        for event in run.get("worst_frames", [])[:2]:
            lines.append(f"  - Frame {event['frame']}: {event['wall_ms']:.2f} ms; "
                         f"{event['likely_cause']}")
    (folder / "performance.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{summary['verdict'].upper()} {name}: {folder / 'performance.md'}")
    return 0 if summary["verdict"] == "captured" else 1


def suite_status(scenarios: dict[str, dict]) -> int:
    """Report verified visual evidence separately from absent or failed fixtures."""
    entries = []
    runner_hash = sha256(RUNNER) if RUNNER.is_file() else None
    for item in scenarios.values():
        name = item["id"]
        errors = preflight(item)
        result = {"scenario": name, "kind": item["kind"],
                  "verdict": "blocked by missing fixture" if errors else "not tested",
                  "error": "; ".join(errors) if errors else None}
        if errors:
            entries.append(result)
            continue
        reports = sorted(OUTPUT.glob(f"*-{name}*/summary.json"), reverse=True)
        for report_path in reports:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            manifest_path = Path(report.get("capture_manifest", ""))
            if not manifest_path.is_file():
                continue
            capture = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
            capture_state_hash = capture.get("state_sha256") or sha256(Path(capture["state"]))
            capture_card_hash = capture.get("card_source_sha256") or sha256(Path(capture["card_source"]))
            if (capture_state_hash != item["state_sha256"] or
                capture_card_hash != item["card_sha256"] or
                capture.get("runner_sha256") != runner_hash or
                capture.get("capture_count") != item["presentations"] or
                capture.get("frame_requested") != item["capture_frame"]):
                continue
            result.update(verdict=report["verdict"], summary=str(report_path),
                          capture=str(manifest_path), error=report.get("error"))
            if report["verdict"] == "pass":
                anchor_path = Path(report.get("gs_anchors", ""))
                if not anchor_path.is_file():
                    for candidate in sorted(OUTPUT.glob(f"*-{name}-gs-check/gs-anchors.json"),
                                            reverse=True):
                        anchor = json.loads(candidate.read_text(encoding="utf-8"))
                        if Path(anchor["exact_capture"]).resolve() == manifest_path.resolve():
                            anchor_path = candidate
                            break
                if anchor_path.is_file():
                    anchor = json.loads(anchor_path.read_text(encoding="utf-8"))
                    counts = [part["matched"] for part in anchor["anchors"]]
                    if len(counts) == 3 and min(counts) >= 4:
                        result["gs_anchors"] = str(anchor_path)
                    else:
                        result.update(verdict="fail", error=f"incomplete GS anchors: {counts}")
                else:
                    result.update(verdict="not tested", error="independent GS replay missing")
            break
        entries.append(result)
    output = {"runner_sha256": runner_hash, "scenarios": entries}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "suite-status.json").write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    lines = ["# Visual validation coverage", "", f"Runner SHA-256: `{runner_hash}`", "",
             "| Scenario | Type | Visual verdict | Evidence |", "|---|---|---|---|"]
    for entry in entries:
        evidence = f"`{entry.get('summary', '')}`" if entry.get("summary") else entry.get("error") or "—"
        lines.append(f"| {entry['scenario']} | {entry['kind']} | {entry['verdict']} | {evidence} |")
        if entry.get("error") and entry.get("summary"):
            lines.append(f"\n{entry['scenario']}: {entry['error']}\n")
    (OUTPUT / "suite-status.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Suite status: {OUTPUT / 'suite-status.md'}")
    for entry in entries:
        print(f"{entry['scenario']}: {entry['verdict']}")
    return 0 if all(entry["verdict"] == "pass" for entry in entries) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("preflight")
    commands.add_parser("status")
    run = commands.add_parser("run")
    run.add_argument("scenario", help="catalog scenario ID")
    commands.add_parser("run-all")
    commands.add_parser("run-missing", help="capture only scenarios without current-build evidence")
    analyze = commands.add_parser("analyze")
    analyze.add_argument("scenario", help="catalog scenario ID")
    analyze.add_argument("capture", type=Path, help="existing capture.json to recheck without replay")
    verify = commands.add_parser("verify-gs")
    verify.add_argument("scenario", help="catalog scenario ID")
    verify.add_argument("capture", type=Path, help="existing Exact capture.json")
    performance = commands.add_parser("performance")
    performance.add_argument("scenario", help="catalog scenario ID")
    performance.add_argument("--repeats", type=int, default=3, help="paired Exact/GS runs, default 3")
    args = parser.parse_args()
    scenarios = catalog_scenarios(args.catalog)
    if args.command == "status":
        return suite_status(scenarios)
    if args.command == "preflight":
        failures = 0
        for item in scenarios.values():
            errors = preflight(item)
            print(f"{item['id']}: {'READY' if not errors else 'BLOCKED'}")
            for error in errors:
                print(f"  {error}")
            failures += bool(errors)
        return 0 if not failures else 2
    if args.command == "run-all":
        results = []
        for item in scenarios.values():
            code = run_scenario(item)
            reports = sorted(OUTPUT.glob(f"*-{item['id']}/summary.json"))
            results.append({"scenario": item["id"], "exit_code": code,
                            "summary": str(reports[-1]) if reports else None})
        index = OUTPUT / f"suite-{datetime.now():%Y%m%d-%H%M%S}.json"
        index.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        print(f"Suite index: {index}")
        return 0 if all(result["exit_code"] == 0 for result in results) else 1
    if args.command == "run-missing":
        suite_status(scenarios)
        status = json.loads((OUTPUT / "suite-status.json").read_text(encoding="utf-8"))
        wanted = [entry["scenario"] for entry in status["scenarios"]
                  if entry["verdict"] == "not tested"]
        results = [{"scenario": name, "exit_code": run_scenario(scenarios[name])}
                   for name in wanted]
        index = OUTPUT / f"suite-missing-{datetime.now():%Y%m%d-%H%M%S}.json"
        index.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        suite_status(scenarios)
        print(f"Missing-run index: {index}")
        return 0 if all(result["exit_code"] == 0 for result in results) else 1
    if args.scenario not in scenarios:
        parser.error(f"unknown scenario {args.scenario}; choose from {', '.join(scenarios)}")
    if args.command == "analyze":
        return analyze_scenario(scenarios[args.scenario], args.capture)
    if args.command == "verify-gs":
        item = scenarios[args.scenario]
        errors = preflight(item)
        if errors:
            parser.error("; ".join(errors))
        folder = OUTPUT / f"{datetime.now():%Y%m%d-%H%M%S}-{item['id']}-gs-check"
        folder.mkdir(parents=True, exist_ok=False)
        plan = folder / "input.json"
        plan.write_text(json.dumps({"axes": item["axes"], "presses": item["presses"]}) + "\n",
                        encoding="utf-8")
        verify_independent_gs(item, args.capture.resolve(), folder, plan)
        return 0
    if args.command == "performance":
        if not 1 <= args.repeats <= 5:
            parser.error("--repeats must be from 1 through 5")
        return run_performance(scenarios[args.scenario], args.repeats)
    return run_scenario(scenarios[args.scenario])


if __name__ == "__main__":
    raise SystemExit(main())
