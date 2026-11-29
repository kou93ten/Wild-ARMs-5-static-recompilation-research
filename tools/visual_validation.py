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


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CATALOG = ROOT / "visual_validation_catalog.json"
OUTPUT = ROOT / "work/visual-validation"
RUNNER = ROOT / "external/ps2-native-recomp/build/native-wildarms5/ps2run.exe"
ELF = ROOT / "external/ps2-native-recomp/games/wildarms5/disc/SLUS_216.15"
DISC = Path(r"D:\Emulation\PS2\Wild Arms V\WildArmsV.iso")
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
    lines.extend(["Evidence: `capture.log`, `check.log`, `timeline.csv` when available.", ""])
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
            relative = os.path.relpath(frame[key], folder).replace("\\", "/")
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
    summary["check_command"] = checker
    print(f"Checking paired sequence: {manifest}", flush=True)
    with (folder / "check.log").open("w", encoding="utf-8") as log:
        result = subprocess.run(checker, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=False)
    if result.returncode:
        lines = (folder / "check.log").read_text(encoding="utf-8", errors="replace").splitlines()
        tail = lines[-1] if lines else "checker produced no output"
        raise RuntimeError(f"sequence check failed: {tail}")
    summary["verdict"] = "pass"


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
    except (OSError, RuntimeError, ValueError) as exc:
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
                               cpu_core_pct=report["process_cpu_core_pct_median"],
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("preflight")
    run = commands.add_parser("run")
    run.add_argument("scenario", help="catalog scenario ID")
    commands.add_parser("run-all")
    analyze = commands.add_parser("analyze")
    analyze.add_argument("scenario", help="catalog scenario ID")
    analyze.add_argument("capture", type=Path, help="existing capture.json to recheck without replay")
    performance = commands.add_parser("performance")
    performance.add_argument("scenario", help="catalog scenario ID")
    performance.add_argument("--repeats", type=int, default=3, help="paired Exact/GS runs, default 3")
    args = parser.parse_args()
    scenarios = catalog_scenarios(args.catalog)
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
    if args.scenario not in scenarios:
        parser.error(f"unknown scenario {args.scenario}; choose from {', '.join(scenarios)}")
    if args.command == "analyze":
        return analyze_scenario(scenarios[args.scenario], args.capture)
    if args.command == "performance":
        if not 1 <= args.repeats <= 5:
            parser.error("--repeats must be from 1 through 5")
        return run_performance(scenarios[args.scenario], args.repeats)
    return run_scenario(scenarios[args.scenario])


if __name__ == "__main__":
    raise SystemExit(main())
