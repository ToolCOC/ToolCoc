"""Build the rally tab."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from gametool.ui.app import GameToolWindow


def build(self: GameToolWindow, rally_tab: ttk.Frame) -> None:
    ttk.Label(rally_tab, text="Vào Săn Vàng trong game rồi bấm Start.", style="Muted.TLabel").pack(
        anchor="w", pady=(0, 10)
    )
    rally_options = ttk.LabelFrame(rally_tab, text="Tổng Tấn Công", padding=10)
    rally_options.pack(fill="x")
    self.rally_start_button = ttk.Button(
        rally_options, text="Start", command=self.start_rally, style="Accent.TButton"
    )
    self.rally_start_button.pack(side="left", padx=(0, 8))
    self.rally_stop_button = ttk.Button(
        rally_options, text="Stop", command=self.stop, state="disabled", style="Stop.TButton"
    )
    self.rally_stop_button.pack(side="left", padx=(0, 18))
    self.rally_count_var = tk.StringVar(value="Đã bấm Tham gia: 0")
    ttk.Label(rally_options, textvariable=self.rally_count_var).pack(side="left")
    self.rally_status_var = tk.StringVar(value="Sẵn sàng")
    ttk.Label(rally_tab, textvariable=self.rally_status_var, style="Status.TLabel").pack(
        fill="x", pady=(12, 8)
    )
    rally_log_frame = ttk.LabelFrame(rally_tab, text="Log", padding=8)
    rally_log_frame.pack(fill="both", expand=True)
    self.rally_log = self._make_log(rally_log_frame)


def handle_event(self: GameToolWindow, event: dict[str, Any]) -> bool:
    match event["event"]:
        case "rally_update":
            self.rally_status_var.set(event["message"])
            self.rally_count_var.set(f"Đã bấm Tham gia: {event['joined']}")
            self.append_log("Săn vàng", event["message"], module="rally")
        case _:
            return False
    return True
