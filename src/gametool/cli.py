from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from gametool.adapters import AdbClient, AdbFrameSource, AdbInput
from gametool.config import FlowConfig, compile_flow, load_flow
from gametool.core import Frame, InputController, Point
from gametool.engine import ClickGate, GatedInput, RealClock
from gametool.vision import FrameNormalizer
from gametool.windows import DxcamSource, PostMessageInput, SendInputInput, locate_viewport

PAUSE_FILENAME_FORMAT = "paused_%Y%m%d_%H%M%S.png"


class _NoInput:
    def tap(self, point: Point) -> None:
        raise RuntimeError("Diagnostic cannot send input")

    def swipe(self, start: Point, end: Point, duration_ms: int) -> None:
        raise RuntimeError("Diagnostic cannot send input")


class _NoopInput:
    def tap(self, point: Point) -> None:
        pass

    def swipe(self, start: Point, end: Point, duration_ms: int) -> None:
        pass


def diagnose_frame(image: np.ndarray, flow: FlowConfig, asset_root: Path) -> dict[str, Any]:
    clock = RealClock()
    runner = compile_flow(flow, asset_root, GatedInput(_NoInput(), ClickGate(clock)), clock)
    frame = Frame(image, clock.now(), 1)
    report: dict[str, Any] = {"screens": {}, "interrupts": {}}
    for name, entry in runner.screens.items():
        started = time.perf_counter()
        results = [detector.explain(frame) for detector in entry["detectors"]]
        found = [result.match for result in results if result.found and result.match is not None]
        if entry.get("match_mode") == "any":
            matches = found[:1] or None
        else:
            matches = found if len(found) == len(results) else None
        candidates = [
            {
                "found": result.found,
                "score": round(result.match.score, 4) if result.match else None,
                "rect": list(vars(result.match.rect).values()) if result.match else None,
                "reason": result.reason,
            }
            for result in results
        ]
        report["screens"][name] = {
            "found": matches is not None,
            "scores": [candidate["score"] for candidate in candidates],
            "candidates": candidates,
            "center": list(vars(matches[0].rect.center).values()) if matches else None,
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
        }
        selected = matches[0] if matches else None
        action = entry.get("action")
        if matches and "decide" in entry:
            decision = entry["decide"]
            anchor_index = decision.get("relative_to")
            rect = None
            if anchor_index is not None:
                anchor = matches[anchor_index].rect
                dx, dy, width, height = decision["rect"]
                rect = (anchor.x + dx, anchor.y + dy, width, height)
            color = decision["classifier"].classify(image, rect)
            report["screens"][name]["color"] = {
                "label": color.label,
                "distance": color.distance,
                "pixels": color.pixel_count,
            }
            target = decision["map"].get(color.label)
            if target is not None:
                selected = matches[target]
                action = {"type": "click"}
            else:
                selected = None
        click = None
        if selected is not None and action is not None:
            if action["type"] == "click":
                center = selected.rect.center
                dx, dy = action.get("offset", [0, 0])
                click = [center.x + dx, center.y + dy]
            elif action["type"] == "click_anywhere":
                x, y = action.get("point", [0.5, 0.5])
                click = [round(image.shape[1] * x), round(image.shape[0] * y)]
        report["screens"][name]["click"] = click
    for item in runner.interrupts:
        result = item["detectors"][0].explain(frame)
        report["interrupts"][item["name"]] = {
            "found": result.found,
            "score": round(result.match.score, 4) if result.match else None,
            "rect": list(vars(result.match.rect).values()) if result.match else None,
            "reason": result.reason,
        }
    return report


def _read_frame(path: Path) -> np.ndarray:
    image = cv2.imread(str(path))
    if image is None:
        raise FileNotFoundError(path)
    return FrameNormalizer().normalize(image)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gametool")
    parser.add_argument("--config", type=Path, default=Path("config/artifact_adventure.yaml"))
    parser.add_argument("--assets", type=Path, default=Path("assets"))
    command = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "capture"):
        sub = command.add_parser(name)
        sub.add_argument("--config", type=Path, default=argparse.SUPPRESS)
        sub.add_argument("--assets", type=Path, default=argparse.SUPPRESS)
        sub.add_argument("--adb")
        sub.add_argument("--serial")
        sub.add_argument("--backend", choices=("adb", "dxcam"), default="adb")
        sub.add_argument("--input", choices=("postmessage", "sendinput"), default="postmessage")
        sub.add_argument("--window-title", default="LDPlayer")
        if name == "run":
            sub.add_argument("--output", type=Path, default=Path("output"))
            sub.add_argument("--max-frames", type=int)
        else:
            sub.add_argument("--output", type=Path, required=True)
    for name in ("diagnose", "bench"):
        sub = command.add_parser(name)
        sub.add_argument("--config", type=Path, default=argparse.SUPPRESS)
        sub.add_argument("--assets", type=Path, default=argparse.SUPPRESS)
        sub.add_argument("--image", type=Path, required=True)
        if name == "bench":
            sub.add_argument("--iterations", type=int, default=30)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        flow = load_flow(args.config, args.assets)
        if args.command == "diagnose":
            print(
                json.dumps(
                    diagnose_frame(_read_frame(args.image), flow, args.assets),
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        if args.command == "bench":
            if args.iterations < 1:
                raise ValueError("Iterations must be positive")
            image = _read_frame(args.image)
            clock = RealClock()
            runner = compile_flow(
                flow, args.assets, GatedInput(_NoInput(), ClickGate(clock)), clock
            )
            exhaustive = []
            for index in range(args.iterations):
                frame = Frame(image, clock.now(), index)
                started = time.perf_counter()
                for entry in runner.interrupts + list(runner.screens.values()):
                    runner._matches(entry, frame)
                exhaustive.append((time.perf_counter() - started) * 1000)
            routed = compile_flow(
                flow, args.assets, GatedInput(_NoopInput(), ClickGate(clock)), clock
            )
            runtime = []
            for index in range(args.iterations):
                frame = Frame(image, clock.now(), index + 1)
                started = time.perf_counter()
                routed.process(frame)
                runtime.append((time.perf_counter() - started) * 1000)
            print(
                json.dumps(
                    {
                        "iterations": args.iterations,
                        "exhaustive_mean_ms": round(statistics.mean(exhaustive), 3),
                        "runtime_route_mean_ms": round(statistics.mean(runtime), 3),
                        "runtime_first_ms": round(runtime[0], 3),
                        "runtime_max_ms": round(max(runtime), 3),
                    },
                    indent=2,
                )
            )
            return 0
        controller: InputController
        source: AdbFrameSource | DxcamSource
        if args.backend == "adb":
            adb = AdbClient(args.adb, args.serial)
            source = AdbFrameSource(adb)
            controller = AdbInput(adb, source)
        else:
            viewport = locate_viewport(args.window_title)
            source = DxcamSource(viewport, locator=lambda: locate_viewport(args.window_title))
            controller = (
                PostMessageInput(viewport, delay_s=0.02)
                if args.input == "postmessage"
                else SendInputInput(viewport)
            )
        source.start()
        try:
            if args.command == "capture":
                captured = source.latest()
                assert captured is not None
                args.output.parent.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(args.output), captured.image)
                print(args.output.resolve())
                return 0
            clock = RealClock()
            safety = flow.safety
            gate = ClickGate(
                clock,
                safety.min_click_interval_ms / 1000,
                (safety.click_jitter_ms[0] / 1000, safety.click_jitter_ms[1] / 1000),
            )
            runner = compile_flow(flow, args.assets, GatedInput(controller, gate), clock)
            args.output.mkdir(parents=True, exist_ok=True)
            log_path = args.output / "events.jsonl"
            durations = []
            last_frame = None
            with log_path.open("a", encoding="utf-8") as log:
                while not runner.paused_reason and not runner.finished:
                    if args.max_frames is not None and runner.last_index >= args.max_frames:
                        break
                    last_frame = source.latest()
                    if last_frame is None:
                        continue
                    started = time.perf_counter()
                    runner.process(last_frame)
                    durations.append((time.perf_counter() - started) * 1000)
                    while runner.events:
                        event = runner.events.pop(0)
                        log.write(json.dumps(event, ensure_ascii=False) + "\n")
                        log.flush()
                        print(json.dumps(event, ensure_ascii=False))
            if runner.paused_reason and last_frame is not None:
                image_path = args.output / time.strftime(PAUSE_FILENAME_FORMAT)
                cv2.imwrite(str(image_path), last_frame.image)
                print(f"Paused: {runner.paused_reason}; frame: {image_path}")
            if durations:
                print(
                    f"Detection mean={statistics.mean(durations):.2f}ms max={max(durations):.2f}ms"
                )
            return 2 if runner.paused_reason else 0
        finally:
            source.stop()
    except (FileNotFoundError, RuntimeError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
