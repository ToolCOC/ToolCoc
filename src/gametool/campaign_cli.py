"""Run one campaign deployment and battle entry on an AVD."""

from __future__ import annotations

import argparse
import json
import queue
import threading
import time
from collections.abc import Sequence
from pathlib import Path

from gametool.desktop import DesktopControl, find_adb
from gametool.gui import GameToolWindow


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Test the current campaign worker on an AVD")
    parser.add_argument("serial", nargs="?", default="emulator-5554")
    parser.add_argument("--adb", type=Path)
    parser.add_argument("--output", type=Path, default=Path("output/campaign_e2e"))
    parser.add_argument("--timeout", type=float, default=600)
    args = parser.parse_args(argv)

    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = queue.Queue()
    window.campaign_control = DesktopControl()
    thread = threading.Thread(
        target=window.run_campaign_worker,
        kwargs={"device": (args.adb or find_adb(), args.serial, "AVD"), "output": args.output},
        daemon=True,
    )
    thread.start()
    deadline = time.monotonic() + args.timeout
    result = 1
    try:
        while time.monotonic() < deadline:
            try:
                event = window.messages.get(timeout=0.5)
            except queue.Empty:
                if not thread.is_alive():
                    break
                continue
            print(json.dumps(event, ensure_ascii=False, default=str), flush=True)
            if event["event"] == "campaign_battle":
                result = 0 if event["started"] else 1
                break
            if event["event"] in (
                "error",
                "campaign_formation_missing",
                "campaign_stage_unknown",
                "campaign_deployment_timeout",
                "worker_done",
            ):
                break
        else:
            print(json.dumps({"event": "error", "reason": "Campaign AVD test timed out"}))
    finally:
        window.campaign_control.stop_event.set()
        thread.join(timeout=5)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
