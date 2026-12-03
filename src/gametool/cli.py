from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal

import cv2
import numpy as np

from gametool.adapters import AdbClient, AdbFrameSource, AdbInput
from gametool.campaign_arrange import arrange_formation, start_auto_battle
from gametool.campaign_board_assignment import (
    assign_families,
    suppress_recall_for_complete_board,
)
from gametool.campaign_board_memory import (
    infer_inventory_from_board_memory,
    infer_inventory_from_prior_board,
    load_board_memory,
    rank_from_board_memory,
    save_board_memory,
    save_observed_board_memory,
)
from gametool.campaign_card_cache import CampaignCardCache
from gametool.campaign_deploy import deploy_missing, missing_deployments
from gametool.campaign_recall import (
    CampaignSlot,
    confirm_recall_count,
    recall_slot_reason,
    select_recall_candidates,
)
from gametool.campaign_retry import (
    CampaignLossLimitReached,
    CampaignLossTracker,
    CampaignRetryOutcome,
    retry_if_defeated,
)
from gametool.campaign_runtime import CampaignRuntime
from gametool.capture_diagnostics import CaptureMonitor, CaptureTrace
from gametool.config import FlowConfig, compile_flow, load_flow
from gametool.core import Frame, InputController, Point
from gametool.cozy_farm import load_growth_threshold, load_uids
from gametool.desktop import (
    DesktopControl,
    check_density,
    check_resolution,
    data_root,
    discover_ldplayer,
    write_log_event,
)
from gametool.engine import ClickGate, GatedInput, RealClock
from gametool.vision import FrameNormalizer
from gametool.windows import (
    DxcamSource,
    PostMessageInput,
    SendInputInput,
    WgcSource,
    WindowOrAdbInput,
    locate_viewport,
)

PAUSE_FILENAME_FORMAT = "paused_%Y%m%d_%H%M%S.png"
ERROR_FILENAME_FORMAT = "error_%Y%m%d_%H%M%S.png"


def _record_failure(
    output: Path,
    kind: Literal["pause", "error"],
    reason: str,
    frame: Frame | None,
    trace: Path | None = None,
) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    event: dict[str, Any] = {"event": kind, "reason": reason}
    if trace is not None:
        event["trace"] = str(trace)
    if frame is not None:
        image_path = output / time.strftime(
            PAUSE_FILENAME_FORMAT if kind == "pause" else ERROR_FILENAME_FORMAT
        )
        if not cv2.imwrite(str(image_path), frame.image):
            raise OSError(f"Could not save screenshot: {image_path}")
        event["frame"] = str(image_path)
    write_log_event(output, event)
    return event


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
    runner = compile_flow(
        flow,
        asset_root,
        GatedInput(_NoInput(), ClickGate(clock)),
        clock,
        text_value=(
            load_uids(data_root() / "cozy_farm/settings.json")[0]
            if flow.module == "cozy_farm"
            else None
        ),
    )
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
        sub.add_argument("--backend", choices=("adb", "dxcam", "wgc", "mac"), default="adb")
        sub.add_argument("--input", choices=("postmessage", "sendinput"), default="postmessage")
        sub.add_argument("--window-title", default="LDPlayer")
        if name == "run":
            sub.add_argument("--output", type=Path, default=Path("output"))
            sub.add_argument("--max-frames", type=int)
            sub.add_argument("--forever", action="store_true")
        else:
            sub.add_argument("--output", type=Path, required=True)
    for name in ("diagnose", "bench"):
        sub = command.add_parser(name)
        sub.add_argument("--config", type=Path, default=argparse.SUPPRESS)
        sub.add_argument("--assets", type=Path, default=argparse.SUPPRESS)
        sub.add_argument("--image", type=Path, required=True)
        if name == "bench":
            sub.add_argument("--iterations", type=int, default=30)
    trace = command.add_parser("diagnose-trace")
    trace.add_argument("--config", type=Path, default=argparse.SUPPRESS)
    trace.add_argument("--assets", type=Path, default=argparse.SUPPRESS)
    trace.add_argument("--trace", type=Path, required=True)
    campaign = command.add_parser("campaign-recall")
    campaign.add_argument("--assets", type=Path, default=argparse.SUPPRESS)
    campaign.add_argument("--adb")
    campaign.add_argument("--serial")
    campaign.add_argument("--dry-run", action="store_true")
    campaign.add_argument("--max-recalls", type=int, default=15)
    campaign.add_argument("--max-passes", type=int, default=3)
    campaign.add_argument("--max-deploy-attempts", type=int, default=12)
    campaign.add_argument("--max-deploy-seconds", type=float, default=120)
    campaign.add_argument("--watch-battle", action="store_true")
    campaign.add_argument("--output", type=Path, default=Path("output/campaign_e2e"))
    arrange = command.add_parser("campaign-arrange")
    arrange.add_argument("--assets", type=Path, default=argparse.SUPPRESS)
    arrange.add_argument("--adb")
    arrange.add_argument("--serial")
    arrange.add_argument("--output", type=Path, default=Path("output/campaign_e2e"))
    return parser


def _campaign_progress(message: str, elapsed_ms: float | None = None) -> None:
    duration = f" · {elapsed_ms:.1f} ms" if elapsed_ms is not None else ""
    print(f"[Chiến dịch] {message}{duration}", file=sys.stderr, flush=True)


def _wait_for_deployment_bar(
    source: AdbFrameSource,
    frame: Frame,
    visible: Callable[[np.ndarray], bool],
    *,
    game_home_battle: Callable[[np.ndarray], Point | None] | None = None,
    auto_battle: Callable[[np.ndarray], bool] | None = None,
    boss_entry: Callable[[np.ndarray], Point | None] | None = None,
    continue_button: Callable[[np.ndarray], Point | None] | None = None,
    unlock_button: Callable[[np.ndarray], Point | None] | None = None,
    unlock_close_button: Callable[[np.ndarray], Point | None] | None = None,
    unlock_battle_button: Callable[[np.ndarray], Point | None] | None = None,
    retry_button: Callable[[np.ndarray], Point | None] | None = None,
    read_stage: Callable[[np.ndarray], tuple[int, int] | None] | None = None,
    loss_tracker: CampaignLossTracker | None = None,
    stage_hint: str | None = None,
    on_retry: Callable[[CampaignRetryOutcome], None] | None = None,
    controller: InputController | None = None,
    timeout_s: float = 180,
) -> Frame:
    deadline = time.monotonic() + timeout_s
    transition_deadline: float | None = None
    next_notice = 0.0
    boss_clicked = False
    game_home_clicked = False
    continue_clicked = False
    unlock_phase: Literal["close", "battle", "waiting_deployment"] | None = None
    last_stage = stage_hint
    while not visible(frame.image):
        now = time.monotonic()
        if auto_battle is not None and auto_battle(frame.image):
            deadline = now + timeout_s
            transition_deadline = now + 60
        if now >= deadline or (
            transition_deadline is not None and now >= transition_deadline
        ):
            raise TimeoutError("Deployment bar did not appear before the wait limit")
        home_point = game_home_battle(frame.image) if game_home_battle is not None else None
        if home_point is None:
            game_home_clicked = False
        elif controller is not None and not game_home_clicked:
            _campaign_progress("Đã thấy hai thanh kiếm; đang mở Chiến dịch...")
            controller.tap(home_point)
            game_home_clicked = True
            transition_deadline = time.monotonic() + 60
            time.sleep(0.5)
            refreshed = source.latest()
            if refreshed is None:
                raise RuntimeError("AVD did not provide a screenshot after opening campaign")
            frame = refreshed
            continue
        if read_stage is not None and (observed_stage := read_stage(frame.image)) is not None:
            observed = f"{observed_stage[0]}-{observed_stage[1]}"
            if last_stage is not None and observed != last_stage and loss_tracker is not None:
                loss_tracker.clear(last_stage)
            last_stage = observed
        if unlock_phase is None and unlock_button is not None and controller is not None:
            unlock_point = unlock_button(frame.image)
            if unlock_point is not None:
                _campaign_progress("Đã thấy phần thưởng mở khóa; đang nhận và đóng popup...")
                controller.tap(unlock_point)
                time.sleep(1)
                controller.tap(Point(50, 350))
                unlock_phase = "close"
        elif unlock_phase == "close" and unlock_close_button is not None and controller is not None:
            close_point = unlock_close_button(frame.image)
            if close_point is not None:
                controller.tap(close_point)
                unlock_phase = "battle"
        elif unlock_phase == "battle" and unlock_battle_button is not None and controller is not None:
            battle_point = unlock_battle_button(frame.image)
            if battle_point is not None:
                controller.tap(battle_point)
                unlock_phase = "waiting_deployment"
                transition_deadline = time.monotonic() + 60
        if (
            unlock_phase is None
            and retry_button is not None
            and read_stage is not None
            and loss_tracker is not None
            and controller is not None
        ):
            retry = retry_if_defeated(
                frame,
                source,
                controller,
                retry_button,
                visible,
                read_stage,
                loss_tracker,
                stage_hint=last_stage,
            )
            if retry is not None:
                _campaign_progress(
                    f"Ải {retry.stage or '?'} thua {retry.losses}/3 · {retry.reason}"
                )
                if retry.reason == "loss_limit":
                    raise CampaignLossLimitReached(retry)
                if retry.reason != "retry":
                    raise RuntimeError(f"Campaign retry was not verified: {retry.reason}")
                if on_retry is not None:
                    on_retry(retry)
                frame = retry.frame
                continue
        if unlock_phase is None:
            continue_point = continue_button(frame.image) if continue_button is not None else None
            boss_point = boss_entry(frame.image) if boss_entry is not None else None
            if continue_point is not None and controller is not None and not continue_clicked:
                if last_stage is not None and loss_tracker is not None:
                    loss_tracker.clear(last_stage)
                _campaign_progress("Đã thấy nút Tiếp Tục; đang mở màn kế tiếp...")
                controller.tap(continue_point)
                continue_clicked = True
                transition_deadline = time.monotonic() + 60
            elif continue_point is None:
                continue_clicked = False
            if continue_point is None and boss_point is not None and controller is not None and not boss_clicked:
                _campaign_progress("Đã thấy nút Trùm; đang mở màn xếp đội hình...")
                controller.tap(boss_point)
                boss_clicked = True
                transition_deadline = time.monotonic() + 60
            elif boss_point is None:
                boss_clicked = False
        if now >= next_notice:
            _campaign_progress("Đang chờ thanh số lượng đội hình; không thao tác khi chiến đấu...")
            next_notice = now + 10
        time.sleep(0.5)
        refreshed = source.latest()
        if refreshed is None:
            raise RuntimeError("AVD did not provide a screenshot while waiting")
        frame = refreshed
    return frame


def _campaign_arrange_command(args: argparse.Namespace) -> int:
    _campaign_progress("Đang nạp mẫu Tatari và đội hình...")
    runtime = CampaignRuntime(args.assets)
    adb = AdbClient(args.adb, args.serial)
    source = AdbFrameSource(adb)
    source.start()
    try:
        frame = source.latest()
        if frame is None:
            raise RuntimeError("AVD did not provide a screenshot")
        controller = AdbInput(adb, source)
        frame = _wait_for_deployment_bar(
            source,
            frame,
            runtime.home.deployment_bar_visible,
            game_home_battle=(
                runtime.game_home_battle.detect if hasattr(runtime, "game_home_battle") else None
            ),
            auto_battle=runtime.auto_battle.detect if hasattr(runtime, "auto_battle") else None,
            boss_entry=runtime.boss.detect,
            continue_button=runtime.continue_button.detect,
            unlock_button=runtime.unlock.unlock_button,
            unlock_close_button=runtime.unlock.close_button,
            unlock_battle_button=runtime.unlock.battle_button,
            retry_button=runtime.retry_button.detect,
            read_stage=runtime.stage.read,
            loss_tracker=CampaignLossTracker(args.output / "losses.json", args.serial or "default"),
            controller=controller,
        )
        check_resolution(source.raw_width, source.raw_height)
        check_density(adb.display_density())
        if runtime.home.detect(frame.image) is None:
            raise RuntimeError("Campaign home was not detected")
        stage = runtime.stage.read(frame.image)
        if stage is None:
            raise RuntimeError("Campaign stage was not recognized")
        lookup = runtime.formation(f"{stage[0]}-{stage[1]}")
        target_count = len(lookup.positions)
        if target_count == 0 or runtime.count.read(frame.image) != target_count:
            raise RuntimeError(f"Campaign formation requires {target_count} deployed Tatari")
        _campaign_progress(f"Đang xếp {target_count} Tatari theo nhóm kéo thả...")
        arrangement = arrange_formation(
            frame,
            lookup,
            source,
            controller,
            runtime.board,
            runtime.count.read,
            can_act=runtime.home.deployment_bar_visible,
            prior_board=load_board_memory(args.output, args.serial or "default", runtime),
            on_observed_board=lambda positions, image: save_observed_board_memory(
                args.output, args.serial or "default", f"{stage[0]}-{stage[1]}", positions, image
            ),
        )
        args.output.mkdir(parents=True, exist_ok=True)
        screenshot = args.output / "arrangement_after.png"
        if not cv2.imwrite(str(screenshot), arrangement.frame.image):
            raise OSError(f"Could not save screenshot: {screenshot}")
        report: dict[str, Any] = {
            "stage": f"{stage[0]}-{stage[1]}",
            "verified": arrangement.verified,
            "reason": arrangement.reason,
            "planned": len(arrangement.planned),
            "sent": len(arrangement.sent),
            "unresolved": list(arrangement.unresolved),
            "frame": str(screenshot),
        }
        if arrangement.verified:
            save_board_memory(
                args.output,
                args.serial or "default",
                f"{stage[0]}-{stage[1]}",
                lookup,
                arrangement.frame.image,
            )
            _campaign_progress("Đội hình đúng; đang mở Tự động chiến đấu để lưu...")
            battle = start_auto_battle(
                source, controller, runtime.home.deployment_bar_visible
            )
            report["battle_started"] = battle.started
            battle_frame = args.output / "battle_after.png"
            if not cv2.imwrite(str(battle_frame), battle.frame.image):
                raise OSError(f"Could not save screenshot: {battle_frame}")
            report["battle_frame"] = str(battle_frame)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if arrangement.verified and report.get("battle_started") else 2
    finally:
        source.stop()


def _campaign_recall(
    args: argparse.Namespace,
    runtime: CampaignRuntime | None = None,
    loss_tracker: CampaignLossTracker | None = None,
) -> int:
    if (
        args.max_recalls < 1
        or args.max_passes < 1
        or args.max_deploy_attempts < 1
        or args.max_deploy_seconds <= 0
    ):
        raise ValueError("Campaign limits must be positive")
    _campaign_progress("Đang nạp đội hình và mẫu Tatari từ assets...")
    started = time.perf_counter()
    runtime = runtime or CampaignRuntime(args.assets)
    loss_tracker = loss_tracker or CampaignLossTracker(
        args.output / "losses.json", args.serial or "default"
    )
    preload_ms = round((time.perf_counter() - started) * 1000, 1)
    _campaign_progress("Đã nạp dữ liệu", preload_ms)
    _campaign_progress(f"Đang kiểm tra AVD {args.serial or 'mặc định'}...")
    device_started = time.perf_counter()
    adb = AdbClient(args.adb, args.serial)
    source = AdbFrameSource(adb)
    source.start()
    _campaign_progress("AVD đã sẵn sàng", (time.perf_counter() - device_started) * 1000)
    frame: Frame | None = None
    slots: tuple[CampaignSlot, ...] | None = None
    recommended: set[str] | None = None
    try:
        _campaign_progress("Đang chụp ảnh màn hình AVD...")
        capture_started = time.perf_counter()
        frame = source.latest()
        if frame is None:
            raise RuntimeError("AVD did not provide a screenshot")
        controller = AdbInput(adb, source)
        frame = _wait_for_deployment_bar(
            source,
            frame,
            runtime.home.deployment_bar_visible,
            game_home_battle=(
                runtime.game_home_battle.detect if hasattr(runtime, "game_home_battle") else None
            ),
            auto_battle=runtime.auto_battle.detect if hasattr(runtime, "auto_battle") else None,
            boss_entry=runtime.boss.detect,
            continue_button=runtime.continue_button.detect,
            unlock_button=runtime.unlock.unlock_button,
            unlock_close_button=runtime.unlock.close_button,
            unlock_battle_button=runtime.unlock.battle_button,
            retry_button=runtime.retry_button.detect if hasattr(runtime, "retry_button") else None,
            read_stage=runtime.stage.read,
            loss_tracker=loss_tracker,
            controller=controller,
        )
        _campaign_progress(
            f"Đã chụp ảnh {source.raw_width}×{source.raw_height}",
            (time.perf_counter() - capture_started) * 1000,
        )
        _campaign_progress("Đang kiểm tra độ phân giải và DPI...")
        display_started = time.perf_counter()
        check_resolution(source.raw_width, source.raw_height)
        check_density(adb.display_density())
        _campaign_progress("Màn hình AVD hợp lệ", (time.perf_counter() - display_started) * 1000)
        _campaign_progress("Đang nhận diện màn, đọc số triển khai và lấy đội hình...")
        lookup_started = time.perf_counter()
        if runtime.home.detect(frame.image) is None:
            raise RuntimeError("Campaign home was not detected")
        stage = runtime.stage.read(frame.image)
        if stage is None:
            raise RuntimeError("Campaign stage was not recognized")
        lookup = runtime.formation(f"{stage[0]}-{stage[1]}")
        if lookup.formation is None:
            raise RuntimeError(f"No formation for {stage[0]}-{stage[1]}: {lookup.errors}")
        recommended = {placement.tatari.family.casefold() for placement in lookup.positions}
        target_count = len(lookup.positions)
        count_before = runtime.count.read(frame.image)
        _campaign_progress(
            f"Màn {stage[0]}-{stage[1]} · đã triển khai {count_before}/15 · "
            f"đội hình {len(recommended)} Tatari từ {lookup.provider}",
            (time.perf_counter() - lookup_started) * 1000,
        )
        report: dict[str, Any] = {
            "stage": f"{stage[0]}-{stage[1]}",
            "preload_ms": preload_ms,
            "dry_run": args.dry_run,
            "deployed_before": count_before,
            "deployed_after": None,
            "verified": None,
            "recalled": [],
            "deployed": [],
            "missing": [],
            "passes": [],
            "stopped_reason": "pass_limit",
        }
        if count_before is None:
            report["count_diagnostics_before"] = runtime.count.diagnose(frame.image)
        args.output.mkdir(parents=True, exist_ok=True)
        memory = load_board_memory(args.output, args.serial or "default", runtime)
        known_inventory: set[str] | None = None
        handled_slots: set[tuple[int, int]] = set()
        for pass_number in range(1, args.max_passes + 1):
            _campaign_progress(f"Lượt {pass_number}: đang quét Tatari trên bàn...")
            matching_started = time.perf_counter()
            slots = rank_from_board_memory(
                frame.image, runtime.count.read(frame.image), memory, runtime
            )
            memory_used = slots is not None
            if slots is None:
                slots = runtime.board.rank_slots(frame.image, recommended)
            else:
                known_inventory = {
                    slot.candidates[0].tatari.family.casefold()
                    for slot in slots
                    if slot.candidates
                }
            recall_candidates = select_recall_candidates(slots, recommended, handled_slots)
            recall_candidates = suppress_recall_for_complete_board(
                frame.image,
                runtime.board,
                recommended,
                runtime.count.read(frame.image),
                recall_candidates,
                from_verified_memory=memory_used,
            )
            matching_ms = round((time.perf_counter() - matching_started) * 1000, 1)
            _campaign_progress(
                f"Lượt {pass_number}: quét xong, {len(recall_candidates)} ô có thể thu hồi",
                matching_ms,
            )
            targeted_rescan_ms = None
            if not recall_candidates and not args.dry_run and not memory_used:
                _campaign_progress(
                    f"Lượt {pass_number}: đang lấy ảnh mới và quét lại ô nghi vấn..."
                )
                time.sleep(0.25)
                refreshed = source.latest()
                if refreshed is None:
                    raise RuntimeError("AVD did not provide a retry screenshot")
                if (
                    runtime.home.detect(refreshed.image) is None
                    or runtime.stage.read(refreshed.image) != stage
                ):
                    raise RuntimeError("Campaign screen changed before retry")
                retry_started = time.perf_counter()
                slots = runtime.board.rank_slots(refreshed.image, recommended, slots)
                targeted_rescan_ms = round((time.perf_counter() - retry_started) * 1000, 1)
                recall_candidates = select_recall_candidates(slots, recommended, handled_slots)
                frame = refreshed
                recall_candidates = suppress_recall_for_complete_board(
                    frame.image,
                    runtime.board,
                    recommended,
                    runtime.count.read(frame.image),
                    recall_candidates,
                    from_verified_memory=memory_used,
                )
                _campaign_progress(
                    f"Lượt {pass_number}: quét lại xong, {len(recall_candidates)} ô có thể thu hồi",
                    targeted_rescan_ms,
                )
            pass_report: dict[str, Any] = {
                "pass": pass_number,
                "matching_ms": matching_ms,
                "targeted_rescan_ms": targeted_rescan_ms,
                "deployed_before": runtime.count.read(frame.image),
                "slots": [
                    {
                        "row": slot.row,
                        "column": slot.column,
                        "badge_pixels": slot.badge_pixels,
                        "reason": recall_slot_reason(slot, recommended, handled_slots),
                        "candidates": [
                            {"name": item.tatari.name, "score": round(item.score, 3)}
                            for item in slot.candidates[:3]
                        ],
                    }
                    for slot in slots
                ],
                "recall_candidates": [
                    {
                        "name": item.tatari.name,
                        "row": slot.row,
                        "column": slot.column,
                        "score": round(item.score, 3),
                        "point": [item.point.x, item.point.y],
                    }
                    for slot, item in recall_candidates
                ],
                "recalled": [],
                "deployed_after": None,
            }
            report["passes"].append(pass_report)
            _campaign_progress(f"Lượt {pass_number}: đang lưu ảnh trước thu hồi...")
            save_started = time.perf_counter()
            cv2.imwrite(str(args.output / f"before_{pass_number}.png"), frame.image)
            _campaign_progress(
                f"Lượt {pass_number}: đã lưu ảnh", (time.perf_counter() - save_started) * 1000
            )
            if args.dry_run:
                report["stopped_reason"] = "dry_run"
                if not recall_candidates:
                    diagnosis = runtime.save_diagnosis(
                        args.output,
                        frame.image,
                        "no_confident_candidates",
                        slots,
                        recommended,
                        handled_slots,
                    )
                    report["diagnosis"] = str(diagnosis)
                    _campaign_progress(f"Đã lưu lý do từng ô: {diagnosis}")
                _campaign_progress("Đã chạy thử; không gửi click")
                break
            if not recall_candidates:
                report["stopped_reason"] = "no_confident_candidates"
                diagnosis = runtime.save_diagnosis(
                    args.output,
                    frame.image,
                    "no_confident_candidates",
                    slots,
                    recommended,
                    handled_slots,
                )
                report["diagnosis"] = str(diagnosis)
                _campaign_progress(f"Đã lưu lý do từng ô: {diagnosis}")
                _campaign_progress("Dừng: không còn ô dư đủ chắc chắn để click")
                break
            remaining = args.max_recalls - len(report["recalled"])
            selected = recall_candidates[:remaining]
            for index, (slot, item) in enumerate(selected):
                _campaign_progress(
                    f"Lượt {pass_number}: đang click {item.tatari.name} "
                    f"tại {slot.row}-{slot.column}..."
                )
                click_started = time.perf_counter()
                controller.tap(item.point)
                _campaign_progress(
                    f"Lượt {pass_number}: đã click {item.tatari.name}",
                    (time.perf_counter() - click_started) * 1000,
                )
                report["recalled"].append(item.tatari.name)
                pass_report["recalled"].append(item.tatari.name)
                handled_slots.add((slot.row, slot.column))
                if index < len(selected) - 1:
                    time.sleep(0.4)
            count_before_pass = pass_report["deployed_before"]
            if count_before_pass is None:
                raise RuntimeError("Cannot verify recall without an initial deployment count")
            expected = count_before_pass - len(pass_report["recalled"])
            _campaign_progress(
                f"Lượt {pass_number}: đang chụp lại cho tới khi đạt {expected}/15..."
            )
            confirmation = confirm_recall_count(
                source,
                runtime.count,
                expected,
                timeout_s=12,
                on_read=lambda value, elapsed: _campaign_progress(
                    f"Lượt {pass_number}: ảnh mới đọc {value}/15; cần {expected}/15",  # noqa: B023 - synchronous callback
                    elapsed,
                ),
            )
            after = confirmation.frame
            if after is None:
                raise RuntimeError("AVD did not provide a screenshot after recall")
            pass_report["count_readings"] = confirmation.readings
            pass_report["confirmation_ms"] = round(confirmation.elapsed_ms, 1)
            cv2.imwrite(str(args.output / f"after_{pass_number}.png"), after.image)
            if runtime.home.detect(after.image) is None:
                raise RuntimeError("Campaign home disappeared after recall")
            if runtime.stage.read(after.image) != stage:
                raise RuntimeError("Campaign stage changed after recall")
            count_after = confirmation.count
            if count_after is None:
                report["count_diagnostics_after"] = runtime.count.diagnose(after.image)
            pass_report["deployed_after"] = count_after
            report["deployed_after"] = count_after
            verified = confirmation.verified
            report["verified"] = verified
            _campaign_progress(
                f"Lượt {pass_number}: {pass_report['deployed_before']} → {count_after}/15 · "
                f"{'đã xác nhận' if verified else 'chưa xác nhận'}",
                confirmation.elapsed_ms,
            )
            if not verified:
                report["stopped_reason"] = "count_mismatch"
                diagnosis = runtime.save_diagnosis(
                    args.output, after.image, "count_mismatch", slots, recommended, handled_slots
                )
                report["diagnosis"] = str(diagnosis)
                _campaign_progress(f"Đã lưu chẩn đoán sai số triển khai: {diagnosis}")
                break
            if known_inventory is not None:
                known_inventory.difference_update(
                    item.tatari.family.casefold() for _, item in selected
                )
            if len(report["recalled"]) >= args.max_recalls:
                report["stopped_reason"] = "recall_limit"
                frame = after
                break
            frame = after
        if slots is not None:
            report["missing"] = (
                [
                    placement.tatari.name
                    for placement in lookup.positions
                    if placement.tatari.family.casefold() not in known_inventory
                ]
                if known_inventory is not None
                else list(missing_deployments(lookup, slots, handled_slots))
            )
        count_ready = runtime.count.read(frame.image) if frame is not None else None
        if known_inventory is None and slots is not None:
            observed = {
                slot.candidates[0].tatari.family.casefold()
                for slot in slots
                if (slot.row, slot.column) not in handled_slots
                and recall_slot_reason(slot, recommended) == "recommended"
            }
            if len(observed) == count_ready:
                known_inventory = observed
            elif count_ready is not None and count_ready < target_count:
                assigned = assign_families(
                    frame.image, runtime.board, recommended, count=count_ready
                )
                if assigned is not None and len(assigned) == count_ready:
                    known_inventory = set(assigned.values())
                    report["missing"] = [
                        placement.tatari.name
                        for placement in lookup.positions
                        if placement.tatari.family.casefold() not in known_inventory
                    ]
                if known_inventory is None:
                    known_inventory = infer_inventory_from_board_memory(
                        memory, slots, recommended, count_ready
                    )
                    if known_inventory is not None:
                        report["missing"] = [
                            placement.tatari.name
                            for placement in lookup.positions
                            if placement.tatari.family.casefold() not in known_inventory
                        ]
        inventory_ready = (
            known_inventory is not None
            and len(known_inventory) == count_ready
            and known_inventory <= recommended
        )
        if not inventory_ready and count_ready is not None and count_ready < target_count:
            recovered = infer_inventory_from_prior_board(
                memory,
                frame.image,
                runtime.board,
                recommended,
                {placement.tatari.name.casefold() for placement in lookup.positions},
                count_ready,
            )
            if recovered is not None:
                known_inventory = recovered
                report["missing"] = [
                    placement.tatari.name
                    for placement in lookup.positions
                    if placement.tatari.family.casefold() not in recovered
                ]
                inventory_ready = True
        arrange_ready = (
            not args.dry_run
            and report["stopped_reason"] == "no_confident_candidates"
            and count_ready == target_count
        )
        if (
            not args.dry_run
            and frame is not None
            and slots is not None
            and report["stopped_reason"] == "no_confident_candidates"
            and count_ready is not None
            and count_ready < target_count
            and inventory_ready
        ):
            _campaign_progress(f"Đang bổ sung {len(report['missing'])} Tatari còn thiếu...")
            deployment = deploy_missing(
                frame,
                lookup,
                slots,
                handled_slots,
                source,
                controller,
                runtime.board,
                runtime.count,
                known_families=known_inventory,
                can_act=runtime.home.deployment_bar_visible,
                on_progress=_campaign_progress,
                max_attempts=args.max_deploy_attempts,
                max_duration_s=args.max_deploy_seconds,
                card_cache=CampaignCardCache(args.output / "card_cache", args.serial or "default"),
            )
            frame = deployment.frame
            report["deployed"] = list(deployment.deployed)
            report["missing"] = list(deployment.missing)
            report["deployment_attempts"] = deployment.attempts
            report["deployed_after"] = runtime.count.read(frame.image)
            report["stopped_reason"] = deployment.reason
            cv2.imwrite(str(args.output / "deployment_after.png"), frame.image)
            arrange_ready = (
                deployment.reason in ("complete", "capacity")
                and report["deployed_after"] == target_count
            )
        elif (
            not args.dry_run
            and report["stopped_reason"] == "no_confident_candidates"
            and count_ready is not None
            and count_ready < target_count
            and not inventory_ready
        ):
            report["stopped_reason"] = "inventory_unverified"
            _campaign_progress("Dừng: chưa xác minh đủ quân đang trên bàn trước khi thêm thẻ")
        if arrange_ready and frame is not None:
            _campaign_progress("Đang xếp đội hình bằng kéo thả...")
            arrangement = arrange_formation(
                frame,
                lookup,
                source,
                controller,
                runtime.board,
                runtime.count.read,
                can_act=runtime.home.deployment_bar_visible,
                prior_board=memory,
                on_observed_board=lambda positions, image: save_observed_board_memory(
                    args.output, args.serial or "default", report["stage"], positions, image
                ),
            )
            frame = arrangement.frame
            report["arrangement"] = {
                "verified": arrangement.verified,
                "reason": arrangement.reason,
                "planned": len(arrangement.planned),
                "sent": len(arrangement.sent),
                "unresolved": list(arrangement.unresolved),
            }
            report["deployed_after"] = runtime.count.read(frame.image)
            screenshot = args.output / "arrangement_after.png"
            if not cv2.imwrite(str(screenshot), frame.image):
                raise OSError(f"Could not save screenshot: {screenshot}")
            report["arrangement"]["frame"] = str(screenshot)
            if arrangement.verified:
                report["missing"] = []
                save_board_memory(
                    args.output,
                    args.serial or "default",
                    report["stage"],
                    lookup,
                    arrangement.frame.image,
                )
                _campaign_progress("Đội hình đúng; đang mở Tự động chiến đấu để lưu...")
                battle = start_auto_battle(
                    source, controller, runtime.home.deployment_bar_visible
                )
                report["battle_started"] = battle.started
                battle_frame = args.output / "battle_after.png"
                if not cv2.imwrite(str(battle_frame), battle.frame.image):
                    raise OSError(f"Could not save screenshot: {battle_frame}")
                report["battle_frame"] = str(battle_frame)
                report["stopped_reason"] = "complete" if battle.started else "battle_unverified"
                if battle.started and getattr(args, "watch_battle", False):
                    retry_events: list[CampaignRetryOutcome] = []
                    try:
                        _wait_for_deployment_bar(
                            source,
                            battle.frame,
                            runtime.home.deployment_bar_visible,
                            game_home_battle=(
                                runtime.game_home_battle.detect
                                if hasattr(runtime, "game_home_battle") else None
                            ),
                            auto_battle=(
                                runtime.auto_battle.detect
                                if hasattr(runtime, "auto_battle") else None
                            ),
                            boss_entry=runtime.boss.detect,
                            continue_button=runtime.continue_button.detect,
                            unlock_button=runtime.unlock.unlock_button,
                            unlock_close_button=runtime.unlock.close_button,
                            unlock_battle_button=runtime.unlock.battle_button,
                            retry_button=runtime.retry_button.detect,
                            read_stage=runtime.stage.read,
                            loss_tracker=loss_tracker,
                            stage_hint=report["stage"],
                            on_retry=retry_events.append,
                            controller=controller,
                            timeout_s=600,
                        )
                    except TimeoutError:
                        report["battle_watch"] = "timeout"
                        _campaign_progress("Hết thời gian theo dõi; trận vẫn có thể đang chạy")
                    else:
                        report["battle_watch"] = "retry" if retry_events else "next_deployment"
                        if retry_events:
                            _campaign_progress("Đã mở Thử Lại; đang áp dụng lại đội hình đề xuất...")
                            source.stop()
                            return _campaign_recall(args, runtime, loss_tracker)
            else:
                report["stopped_reason"] = f"arrangement_{arrangement.reason}"
                diagnosis = runtime.save_diagnosis(args.output, frame.image, arrangement.reason)
                report["arrangement"]["diagnosis"] = str(diagnosis)
        _campaign_progress(
            f"Hoàn tất: thu hồi {len(report['recalled'])}, thêm {len(report['deployed'])} · {report['stopped_reason']}"
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if args.dry_run or report["stopped_reason"] == "complete" else 2
    except CampaignLossLimitReached as error:
        report = {
            "stage": error.outcome.stage,
            "losses": error.outcome.losses,
            "stopped_reason": "loss_limit",
        }
        _campaign_progress(f"Dừng ải {error.outcome.stage}: đã thua 3 lần")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2
    except Exception as error:
        if frame is not None:
            try:
                diagnosis = runtime.save_diagnosis(
                    args.output, frame.image, str(error), slots, recommended
                )
                _campaign_progress(f"Đã lưu chẩn đoán lỗi: {diagnosis}")
            except OSError:
                pass
        raise
    finally:
        source.stop()


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    last_frame: Frame | None = None
    capture_monitor: CaptureMonitor | None = None
    diagnostic_runner: Any | None = None
    try:
        if args.command == "campaign-recall":
            return _campaign_recall(args)
        if args.command == "campaign-arrange":
            return _campaign_arrange_command(args)
        flow = load_flow(args.config, args.assets)
        if args.command == "diagnose-trace":
            saved = json.loads((args.trace / "trace.json").read_text(encoding="utf-8"))
            frames = [
                {
                    **item,
                    "detection": diagnose_frame(
                        _read_frame(args.trace / Path(item["image"]).name), flow, args.assets
                    ),
                }
                for item in saved["frames"]
            ]
            print(
                json.dumps(
                    {"reason": saved["reason"], "frames": frames}, ensure_ascii=False, indent=2
                )
            )
            return 0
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
        if args.command == "run" and args.forever and flow.module != "fishing":
            raise ValueError("Continuous terminal runs are available for fishing")
        controller: InputController
        source: AdbFrameSource | DxcamSource | WgcSource
        if flow.module == "cozy_farm" and args.backend != "adb":
            raise ValueError("CozyFarm terminal run requires ADB")
        if args.backend in ("adb", "mac"):
            adb = AdbClient(args.adb, args.serial)
            if args.backend == "mac":
                from gametool.macos import MacFrameSource

                source = MacFrameSource(adb)
            else:
                source = AdbFrameSource(adb)
            controller = AdbInput(adb, source, zoom_out=adb.zoom_out)
        else:
            viewport = locate_viewport(args.window_title)
            locator = lambda: locate_viewport(args.window_title)
            window_controller = (
                PostMessageInput(viewport, delay_s=0.01)
                if args.input == "postmessage"
                else SendInputInput(viewport)
            )
            if args.backend == "wgc":
                if args.adb is None or args.serial is None:
                    adb_path, serial, _ = discover_ldplayer()
                    adb = AdbClient(args.adb or str(adb_path), args.serial or serial)
                else:
                    adb = AdbClient(args.adb, args.serial)
                fallback = AdbFrameSource(adb)
                source = WgcSource(viewport, locator=locator, fallback=fallback)
                controller = WindowOrAdbInput(source, window_controller, AdbInput(adb, fallback))
            else:
                source = DxcamSource(viewport, locator=locator)
                controller = window_controller
        source.start()
        try:
            if args.command == "capture":
                captured = source.latest()
                deadline = time.monotonic() + 5
                while captured is None and time.monotonic() < deadline:
                    time.sleep(0.01)
                    captured = source.latest()
                if captured is None:
                    raise RuntimeError("LDPlayer window capture did not return a frame")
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
            if flow.module == "cozy_farm":
                from gametool.gui import GameToolWindow

                assert isinstance(source, AdbFrameSource)
                settings_path = data_root() / "cozy_farm/settings.json"
                uids = load_uids(settings_path)
                runner = GameToolWindow._compile_runner(
                    args.config,
                    args.assets,
                    adb,
                    source,
                    DesktopControl(),
                    uids[0],
                    adb.zoom_out,
                    load_growth_threshold(settings_path),
                    uids,
                )
            else:
                runner = compile_flow(flow, args.assets, GatedInput(controller, gate), clock)
            diagnostic_runner = runner
            args.output.mkdir(parents=True, exist_ok=True)
            capture_monitor = CaptureMonitor(CaptureTrace(args.output))
            durations = []
            checked_display = False
            frame_count = 0
            while not runner.paused_reason and (args.forever or not runner.finished):
                if args.max_frames is not None and frame_count >= args.max_frames:
                    break
                capture_started = time.monotonic()
                last_frame = source.latest()
                if last_frame is None:
                    continue
                details, diagnostics = capture_monitor.observe(
                    last_frame, source, (time.monotonic() - capture_started) * 1000
                )
                for event in diagnostics:
                    write_log_event(args.output, event)
                    print(json.dumps(event, ensure_ascii=False), file=sys.stderr, flush=True)
                frame_count += 1
                if runner.finished:
                    if runner.screens["init"]["detectors"][0].detect(last_frame) is None:
                        continue
                    runner = compile_flow(flow, args.assets, GatedInput(controller, gate), clock)
                    diagnostic_runner = runner
                if isinstance(source, AdbFrameSource) and not checked_display:
                    check_resolution(source.raw_width, source.raw_height)
                    check_density(adb.display_density())
                    checked_display = True
                started = time.perf_counter()
                runner.process(last_frame)
                durations.append((time.perf_counter() - started) * 1000)
                while runner.events:
                    event = runner.events.pop(0)
                    capture_monitor.record_event(event)
                    if event["event"] == "pause":
                        continue
                    if event["event"] == "click":
                        event["capture_backend"] = details["backend"]
                        event["frame_index"] = last_frame.index
                        event["frame_age_ms"] = details["age_ms"]
                    write_log_event(args.output, event)
                    print(json.dumps(event, ensure_ascii=False))
            if runner.paused_reason and last_frame is not None:
                trace_path = capture_monitor.trace.save(runner.paused_reason, runner)
                event = _record_failure(
                    args.output, "pause", runner.paused_reason, last_frame, trace_path
                )
                print(
                    f"Paused: {runner.paused_reason}; frame: {event['frame']}; trace: {trace_path}"
                )
            if durations:
                print(
                    f"Detection mean={statistics.mean(durations):.2f}ms max={max(durations):.2f}ms"
                )
            return 2 if runner.paused_reason else 0
        finally:
            source.stop()
    except Exception as error:  # noqa: BLE001 - persist terminal run failures with the last frame
        if args.command == "run":
            trace_path = None
            if capture_monitor is not None and capture_monitor.trace.frames:
                try:
                    trace_path = capture_monitor.trace.save(str(error), diagnostic_runner)
                except OSError:
                    pass
            _record_failure(args.output, "error", str(error), last_frame, trace_path)
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
