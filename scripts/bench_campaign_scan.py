"""Benchmark campaign board detection on screenshots in one folder."""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

import cv2

from gametool.features.campaign.board.assignment import verified_campaign_inventory
from gametool.features.campaign.board.memory import CampaignBoardMemory, infer_inventory_from_prior_board
from gametool.features.campaign.runtime import CampaignRuntime
from gametool.vision.templates import normalize_campaign_screenshot


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder",
        nargs="?",
        type=Path,
        default=root / "tests/campaign_captures",
        help="Folder containing 540×960 campaign screenshots",
    )
    parser.add_argument("--stage", help="Use this stage for all images, for example 35-75")
    parser.add_argument("--count", type=int, help="Use this deployed count for all images")
    parser.add_argument("--runs", type=int, default=1, help="Repeat each image to measure warm runs")
    parser.add_argument(
        "--compare", action="store_true", help="Also time the full catalog scan on every image"
    )
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    if not args.folder.is_dir():
        parser.error(f"Screenshot folder does not exist: {args.folder}")
    paths = sorted(
        path for path in args.folder.iterdir()
        if path.is_file() and path.suffix.casefold() in {".png", ".jpg", ".jpeg", ".webp"}
    )
    if not paths:
        parser.error(f"No screenshots in {args.folder}")
    cases_path = args.folder / "cases.json"
    cases = json.loads(cases_path.read_text(encoding="utf-8")) if cases_path.is_file() else {}

    started = time.perf_counter()
    runtime = CampaignRuntime(root / "assets")
    print(f"Loaded assets in {time.perf_counter() - started:.3f}s (excluded from scan times)")
    durations: list[float] = []
    full_durations: list[float] = []
    failures = 0
    for path in paths:
        captured = cv2.imread(str(path))
        if captured is None:
            print(f"{path.name}: SKIP (unreadable image)")
            failures += 1
            continue
        try:
            image = normalize_campaign_screenshot(captured)
        except ValueError as error:
            print(f"{path.name}: SKIP ({error})")
            failures += 1
            continue
        stage = args.stage
        if stage is None:
            detected = runtime.stage.read(image)
            stage = f"{detected[0]}-{detected[1]}" if detected is not None else None
        if stage is None:
            print(f"{path.name}: SKIP (stage unknown; pass --stage)")
            failures += 1
            continue
        lookup = runtime.formation(stage)
        if lookup.formation is None:
            print(f"{path.name}: SKIP (formation unavailable for {stage})")
            failures += 1
            continue
        count = args.count if args.count is not None else runtime.count.read(image)
        if count is None:
            print(f"{path.name}: SKIP (count unknown; pass --count)")
            failures += 1
            continue
        recommended = {placement.tatari.family.casefold() for placement in lookup.positions}
        preferred_names = {placement.tatari.name.casefold() for placement in lookup.positions}
        target_count = len(lookup.positions)
        expected = cases.get(path.name)
        for run in range(1, args.runs + 1):
            started = time.perf_counter()
            assigned = verified_campaign_inventory(
                image, runtime.board, recommended, preferred_names, count
            )
            method = "verified"
            slots = None
            inventory = set(assigned.values()) if assigned is not None else None
            if inventory is None and expected is not None and "prior_board" in expected:
                state = json.loads(
                    (args.folder / expected["prior_board"]).read_text(encoding="utf-8")
                )
                prior_image = cv2.imread(str(args.folder / expected["prior_board"].replace(".json", ".png")))
                if prior_image is not None:
                    memory = CampaignBoardMemory(
                        state["stage"],
                        {(row, column): family for row, column, family in state["positions"]},
                        prior_image,
                    )
                    inventory = infer_inventory_from_prior_board(
                        memory, image, runtime.board, recommended, preferred_names, count
                    )
                    if inventory is not None:
                        method = "prior_board"
            if inventory is None:
                slots = runtime.board.rank_slots(image, recommended)
                method = "full"
            elapsed = time.perf_counter() - started
            durations.append(elapsed)
            recognized = (
                len(assigned) if assigned is not None
                else count if inventory is not None
                else sum(bool(slot.candidates) for slot in slots or ())
            )
            missing = sorted(recommended - inventory) if inventory is not None else []
            matches_expected = expected is None or (
                stage == expected["stage"]
                and count == expected["count"]
                and (
                    "missing" not in expected
                    or (inventory is not None and missing == sorted(expected["missing"]))
                )
            )
            if not matches_expected:
                failures += 1
            if expected is None:
                check = "unlabeled"
            elif not matches_expected:
                check = "MISMATCH"
            elif "missing" in expected:
                check = "OK"
            else:
                check = "stage/count OK"
            print(
                f"{path.name} run={run} stage={stage} count={count}/{target_count} "
                f"method={method} recognized_slots={recognized} time={elapsed:.4f}s "
                f"check={check}"
                + (f" missing={','.join(missing)}" if inventory is not None else "")
            )
            if args.compare:
                started = time.perf_counter()
                full_slots = runtime.board.rank_slots(image, recommended)
                full_elapsed = time.perf_counter() - started
                full_durations.append(full_elapsed)
                print(
                    f"  full scan: {full_elapsed:.3f}s, "
                    f"recognized={sum(bool(slot.candidates) for slot in full_slots)}"
                )

    if durations:
        print(
            f"Actual path: {len(durations)} runs, median={statistics.median(durations):.3f}s, "
            f"max={max(durations):.3f}s"
        )
    if full_durations:
        print(
            f"Full scan: {len(full_durations)} runs, "
            f"median={statistics.median(full_durations):.3f}s, max={max(full_durations):.3f}s"
        )
    return 1 if failures or not durations else 0


if __name__ == "__main__":
    raise SystemExit(main())
