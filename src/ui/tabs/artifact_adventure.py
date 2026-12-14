"""Build the artifact adventure tab."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

from gametool.desktop.session import DesktopSettings

if TYPE_CHECKING:
    from gametool.ui.app import GameToolWindow


def build(self: GameToolWindow, adventure_tab: ttk.Frame, settings: DesktopSettings) -> None:
    ttk.Label(adventure_tab, text="Tự động Phiêu Lưu Cổ Vật", style="Muted.TLabel").pack(
        anchor="w", pady=(0, 10)
    )

    options = ttk.LabelFrame(adventure_tab, text="Điều khiển", padding=10)
    options.pack(fill="x")
    self.start_button = ttk.Button(
        options, text="Start", command=self.start, style="Accent.TButton"
    )
    self.start_button.grid(row=0, column=0, padx=(0, 8))
    self.stop_button = ttk.Button(
        options, text="Stop", command=self.stop, state="disabled", style="Stop.TButton"
    )
    self.stop_button.grid(row=0, column=1, padx=(0, 28))
    ttk.Label(options, text="Timeout click (ms):").grid(row=0, column=2, padx=(0, 6))
    self.timeout_var = tk.StringVar(value=str(self.control.timeout_ms))
    self.timeout_entry = ttk.Entry(options, textvariable=self.timeout_var, width=10)
    self.timeout_entry.grid(row=0, column=3, padx=(0, 8))
    ttk.Button(options, text="Apply", command=self.apply).grid(row=0, column=4)
    ttk.Button(options, text="Xóa log", command=self.clear_logs).grid(row=0, column=5, padx=(12, 0))
    ttk.Label(options, text="Nghỉ giữa lượt (ms):").grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(10, 0)
    )
    self.interval_var = tk.StringVar(value=str(settings.session_interval_ms))
    ttk.Entry(options, textvariable=self.interval_var, width=10).grid(
        row=1, column=2, sticky="w", pady=(10, 0)
    )
    ttk.Label(options, text="Số lượt:").grid(row=1, column=3, sticky="e", pady=(10, 0))
    self.run_count_var = tk.StringVar(value=str(settings.run_count))
    self.run_count_entry = ttk.Entry(options, textvariable=self.run_count_var, width=8)
    self.run_count_entry.grid(row=1, column=4, sticky="w", pady=(10, 0))
    self.forever_var = tk.BooleanVar(value=settings.run_forever)
    ttk.Checkbutton(
        options, text="Chạy vô hạn", variable=self.forever_var, command=self._toggle_run_count
    ).grid(row=1, column=5, sticky="w", padx=(12, 0), pady=(10, 0))
    options.grid_columnconfigure(6, weight=1)
    self._toggle_run_count()
    ttk.Label(options, text="Rút lui khi tỷ lệ:").grid(
        row=2, column=0, columnspan=2, sticky="w", pady=(10, 0)
    )
    self.retreat_var = tk.StringVar(
        value={"yellow": "Vàng", "red": "Đỏ", "never": "Khô máu"}[settings.retreat_at]
    )
    ttk.Combobox(
        options,
        textvariable=self.retreat_var,
        values=("Vàng", "Đỏ", "Khô máu"),
        state="readonly",
        width=12,
    ).grid(row=2, column=2, columnspan=2, sticky="w", pady=(10, 0))

    self.status_var = tk.StringVar(value="Sẵn sàng. Bấm Start để tìm LDPlayer.")
    ttk.Label(adventure_tab, textvariable=self.status_var, style="Status.TLabel").pack(
        fill="x", pady=(12, 8)
    )

    log_frame = ttk.LabelFrame(adventure_tab, text="Log", padding=8)
    log_frame.pack(fill="both", expand=True)
    self.log = self._make_log(log_frame)
