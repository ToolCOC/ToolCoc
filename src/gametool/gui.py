from __future__ import annotations

import logging
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any, Literal, cast

import cv2

from gametool import __version__
from gametool.adapters import AdbClient, AdbFrameSource, AdbInput
from gametool.campaign_arrange import arrange_formation, start_auto_battle
from gametool.campaign_board_assignment import (
    suppress_recall_for_complete_board,
    verified_campaign_inventory,
    verified_partial_recommended_inventory,
)
from gametool.campaign_board_memory import (
    CampaignBoardMemory,
    infer_inventory_from_board_memory,
    infer_inventory_from_prior_board,
    load_board_memory,
    rank_from_board_memory,
    save_board_memory,
)
from gametool.campaign_card_cache import CampaignCardCache
from gametool.campaign_deploy import deploy_missing
from gametool.campaign_recall import (
    campaign_board_grid,
    confirm_recall_count,
    confirm_recall_with_adb_retry,
    recall_slot_reason,
    select_recall_candidates,
)
from gametool.campaign_retry import CampaignLossTracker, retry_if_defeated
from gametool.campaign_runtime import CampaignRuntimeCache
from gametool.campaign_selection import CampaignFormationSelection
from gametool.common_vision import make_close_button_detector
from gametool.config import compile_flow, load_flow
from gametool.core import InputController, Rect
from gametool.cozy_farm import (
    claim_utc_slot,
    load_growth_threshold,
    load_last_utc_slot,
    load_uids,
    load_utc_schedule,
    parse_growth_threshold,
    parse_uids,
    parse_utc_times,
    save_cozy_settings,
)
from gametool.cozy_farm_growth import CozyFarmGrowthRunner
from gametool.cozy_farm_vision import (
    GrowthPanelReader,
    make_plant_badge_detector,
    make_supported_detector,
)
from gametool.desktop import (
    DesktopControl,
    StopAwareInput,
    check_density,
    check_resolution,
    clear_output,
    data_root,
    discover_ldplayer,
    find_ldplayer_windows,
    load_settings,
    resource_root,
    run_repeated_sessions,
    run_session,
    save_settings,
    wait_for_start,
    write_log_event,
)
from gametool.engine import ClickGate, GatedInput, RealClock, Runner
from gametool.house import make_house_arrival_detector
from gametool.tatari_assets import TatariCatalog, TatariReference
from gametool.updater import AssetsInstaller, JsonStateStore
from gametool.updater.http import fetch_manifest
from gametool.updater.service import UpdateService
from gametool.updater.trusted_keys import PUBLIC_KEYS
from gametool.updater.windows_exe import WindowsExeInstaller, confirm_update, post_update_guard
from gametool.windows import (
    LdPlayerZoom,
    PostMessageInput,
    WgcSource,
    WindowOrAdbInput,
    locate_viewport,
)


def _draw_rounded_rectangle(
    canvas: tk.Canvas,
    left: int,
    top: int,
    right: int,
    bottom: int,
    radius: int,
    fill: str,
    tag: str,
) -> None:
    for x, y in (
        (left, top),
        (right - radius * 2, top),
        (left, bottom - radius * 2),
        (right - radius * 2, bottom - radius * 2),
    ):
        canvas.create_oval(x, y, x + radius * 2, y + radius * 2, fill=fill, outline=fill, tags=tag)
    canvas.create_rectangle(
        left + radius, top, right - radius, bottom, fill=fill, outline=fill, tags=tag
    )
    canvas.create_rectangle(
        left, top + radius, right, bottom - radius, fill=fill, outline=fill, tags=tag
    )


class RoundedButton(tk.Canvas):
    def __init__(
        self,
        parent: tk.Misc,
        *,
        text: str,
        command: Callable[[], None],
        width: int,
        height: int,
        radius: int,
        fill: str,
        hover_fill: str,
        foreground: str,
        background: str,
        font: tuple[str, int, str],
    ) -> None:
        super().__init__(
            parent,
            width=width,
            height=height,
            background=background,
            borderwidth=0,
            highlightthickness=0,
            cursor="hand2",
            takefocus=True,
        )
        self._command = command
        self._width = width
        self._height = height
        self._radius = radius
        self._fill = fill
        self._hover_fill = hover_fill
        self._foreground = foreground
        self._font = font
        self._text = text
        self._paint(fill)
        self.bind("<Enter>", lambda _event: self._paint(self._hover_fill))
        self.bind("<Leave>", lambda _event: self._paint(self._fill))
        self.bind("<Button-1>", lambda _event: self.invoke())
        self.bind("<Return>", lambda _event: self.invoke())
        self.bind("<space>", lambda _event: self.invoke())

    def _paint(self, fill: str) -> None:
        self.delete("all")
        _draw_rounded_rectangle(self, 0, 0, self._width, self._height, self._radius, fill, "button")
        self.create_text(
            self._width // 2,
            self._height // 2,
            text=self._text,
            fill=self._foreground,
            font=self._font,
        )

    def invoke(self) -> None:
        self._command()


class GameToolWindow:
    @staticmethod
    def _configure_style(root: tk.Tk) -> None:
        root.configure(background="#f4f7fb")
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TFrame", background="#f4f7fb")
        style.configure("TLabel", background="#f4f7fb", foreground="#213047", font=("Segoe UI", 10))
        style.configure(
            "Title.TLabel",
            background="#f4f7fb",
            foreground="#17263d",
            font=("Segoe UI", 21, "bold"),
        )
        style.configure(
            "Muted.TLabel", background="#f4f7fb", foreground="#65758b", font=("Segoe UI", 10)
        )
        style.configure(
            "Status.TLabel",
            background="#eaf2ff",
            foreground="#1c4a8d",
            padding=(10, 8),
            font=("Segoe UI", 10, "bold"),
        )
        style.configure(
            "TButton",
            background="#ffffff",
            foreground="#253650",
            bordercolor="#cbd7e5",
            padding=(10, 7),
            font=("Segoe UI", 10),
        )
        style.map(
            "TButton",
            background=[("pressed", "#e5edf8"), ("active", "#eef4fd")],
            foreground=[("disabled", "#9aa8b9")],
        )
        style.configure(
            "Accent.TButton",
            background="#2469d8",
            foreground="#ffffff",
            bordercolor="#2469d8",
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "Accent.TButton",
            background=[("pressed", "#174ca7"), ("active", "#3479e8")],
            foreground=[("disabled", "#edf2f8")],
        )
        style.configure(
            "Stop.TButton",
            background="#fff3f2",
            foreground="#bd3c35",
            bordercolor="#eac3c0",
            font=("Segoe UI", 10, "bold"),
        )
        style.map("Stop.TButton", background=[("pressed", "#f9dfdc"), ("active", "#fff0ee")])
        style.configure("TNotebook", background="#f4f7fb", borderwidth=0, padding=0)
        style.configure(
            "TNotebook.Tab",
            background="#e8eef6",
            foreground="#52647d",
            padding=(17, 9),
            font=("Segoe UI", 10, "bold"),
            borderwidth=0,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", "#ffffff"), ("active", "#f1f5fb")],
            foreground=[("selected", "#1d5fc1"), ("active", "#294b7c")],
        )
        style.configure(
            "TLabelframe",
            background="#f4f7fb",
            bordercolor="#d4dfed",
            relief="solid",
            borderwidth=1,
        )
        style.configure(
            "TLabelframe.Label",
            background="#f4f7fb",
            foreground="#344b68",
            font=("Segoe UI", 10, "bold"),
        )
        style.configure(
            "Treeview",
            background="#ffffff",
            fieldbackground="#ffffff",
            foreground="#26374f",
            bordercolor="#dbe4ef",
            rowheight=28,
            font=("Segoe UI", 10),
        )
        style.map(
            "Treeview", background=[("selected", "#dbeaff")], foreground=[("selected", "#173d77")]
        )
        style.configure(
            "Treeview.Heading",
            background="#eaf0f7",
            foreground="#344b68",
            relief="flat",
            padding=(6, 7),
            font=("Segoe UI", 10, "bold"),
        )
        style.configure("TEntry", padding=(6, 5))
        style.configure("TCombobox", padding=(6, 5))
        style.configure("TCheckbutton", background="#f4f7fb", foreground="#253650")
        style.configure("Horizontal.TProgressbar", background="#2469d8", troughcolor="#e4ebf4")

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("GameTool")
        self.root.geometry(
            f"{min(940, root.winfo_screenwidth() - 40)}x{min(760, root.winfo_screenheight() - 80)}"
        )
        self.root.minsize(800, 580)
        self.root.resizable(True, True)
        self._configure_style(root)
        settings = load_settings(data_root() / "settings.json")
        self.control = DesktopControl(
            settings.click_timeout_ms,
            session_interval_ms=settings.session_interval_ms,
            run_count=settings.run_count,
            run_forever=settings.run_forever,
            retreat_at=settings.retreat_at,
        )
        self.cozy_control = DesktopControl()
        self.campaign_control = DesktopControl()
        self.campaign_runtime_cache = CampaignRuntimeCache(resource_root() / "assets")
        self._campaign_warm_started = False
        self._campaign_editor = CampaignFormationSelection()
        self._campaign_resume = threading.Event()
        self._campaign_waiting_for_edit = False
        self._campaign_wait_notice_logged = False
        self._campaign_images: dict[Path, tk.PhotoImage] = {}
        self._campaign_catalog: TatariCatalog | None = None
        fishing_settings = load_settings(
            data_root() / "fishing/settings.json", default_interval_ms=150
        )
        self.fishing_control = DesktopControl(
            fishing_settings.click_timeout_ms,
            session_interval_ms=fishing_settings.session_interval_ms,
            run_count=fishing_settings.run_count,
            run_forever=fishing_settings.run_forever,
        )
        self.fishing_timing_clicks = 0
        self.fishing_success_count = 0
        self.fishing_failed_count = 0
        self.fishing_caught_this_round = False
        self.fishing_round_completed = False
        self.fishing_counts_var = tk.StringVar(value="Thành công: 0 · Thất bại: 0")
        self.cozy_uids = load_uids(data_root() / "cozy_farm/settings.json")
        self.cozy_min_growth_percent = load_growth_threshold(
            data_root() / "cozy_farm/settings.json"
        )
        self.cozy_schedule_enabled, self.cozy_schedule_times = load_utc_schedule(
            data_root() / "cozy_farm/settings.json"
        )
        self._last_cozy_schedule_slot = load_last_utc_slot(
            data_root() / "cozy_farm/schedule_state.json"
        )
        self.active_module: Literal["artifact_adventure", "cozy_farm", "fishing", "campaign"] = (
            "artifact_adventure"
        )
        self.messages: queue.Queue[dict[str, Any]] = queue.Queue()
        self.worker: threading.Thread | None = None
        self._clear_after_stop = False
        self.update_state = JsonStateStore(data_root() / "state.json")
        self.assets_installer = AssetsInstaller(data_root() / "assets")
        self.update_state.update(assets_version=self.assets_installer.current_version())
        self.updates = UpdateService(
            lambda: fetch_manifest("https://toolcoc.firebaseapp.com/version.json"),
            PUBLIC_KEYS,
            self.update_state,
            __version__,
            self.messages.put,
        )
        self._pending_update: tuple[str, Any] | None = None
        self._update_blocked = False
        self._restarting = False
        self._donate_popup: tk.Toplevel | None = None
        self._donate_popup_seen = False

        content = ttk.Frame(root, padding=20)
        content.pack(fill="both", expand=True)
        title_row = ttk.Frame(content)
        title_row.pack(fill="x")
        ttk.Label(title_row, text="GameTool", style="Title.TLabel").pack(side="left")
        self.donate_button = RoundedButton(
            title_row,
            text="💗 Donate",
            command=self.show_donate_popup,
            width=110,
            height=36,
            radius=18,
            fill="#ec5f83",
            hover_fill="#f27696",
            foreground="#ffffff",
            background="#f4f7fb",
            font=("Segoe UI", 10, "bold"),
        )
        self.donate_button.pack(side="left", padx=(14, 0))
        self.standard_label = ttk.Label(
            content, text="LDPlayer · 1080 × 1920 · 480 DPI", style="Muted.TLabel"
        )
        self.standard_label.pack(anchor="w", pady=(0, 10))
        self.notebook = ttk.Notebook(content)
        adventure_tab = ttk.Frame(self.notebook, padding=8)
        cozy_tab = ttk.Frame(self.notebook, padding=8)
        fishing_tab = ttk.Frame(self.notebook, padding=8)
        campaign_tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(adventure_tab, text="Phiêu Lưu Cổ Vật")
        self.notebook.add(cozy_tab, text="CozyFarm")
        self.notebook.add(fishing_tab, text="Câu Cá")
        self.notebook.add(campaign_tab, text="Chiến dịch")
        self.notebook.bind("<<NotebookTabChanged>>", lambda _: self._on_campaign_tab())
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
        ttk.Button(options, text="Xóa log", command=self.clear_logs).grid(
            row=0, column=5, padx=(12, 0)
        )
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

        ttk.Label(
            cozy_tab, text="Tìm UID → vào nhà → chọn Tatari đạt ngưỡng", style="Muted.TLabel"
        ).pack(anchor="w", pady=(0, 10))
        ttk.Label(cozy_tab, text="Danh sách UID (cách nhau bằng dấu phẩy):").pack(anchor="w")
        self.cozy_uid_text = tk.Text(cozy_tab, height=3, wrap="word")
        self.cozy_uid_text.insert("1.0", ",".join(self.cozy_uids))
        self.cozy_uid_text.pack(fill="x", pady=(4, 10))
        cozy_threshold_row = ttk.Frame(cozy_tab)
        cozy_threshold_row.pack(fill="x", pady=(0, 8))
        ttk.Label(cozy_threshold_row, text="Ngưỡng tăng trưởng tối thiểu (%):").pack(side="left")
        self.cozy_growth_var = tk.StringVar(value=str(self.cozy_min_growth_percent))
        ttk.Entry(cozy_threshold_row, textvariable=self.cozy_growth_var, width=9).pack(
            side="left", padx=(8, 0)
        )
        cozy_schedule_row = ttk.Frame(cozy_tab)
        cozy_schedule_row.pack(fill="x", pady=(0, 8))
        self.cozy_schedule_var = tk.BooleanVar(value=self.cozy_schedule_enabled)
        ttk.Checkbutton(
            cozy_schedule_row,
            text="Chạy theo lịch",
            variable=self.cozy_schedule_var,
        ).pack(side="left")
        ttk.Label(cozy_schedule_row, text="Giờ UTC (HH:MM, cách nhau bằng dấu phẩy):").pack(
            side="left", padx=(12, 6)
        )
        self.cozy_times_var = tk.StringVar(value=", ".join(self.cozy_schedule_times))
        self.cozy_schedule_entry = ttk.Entry(
            cozy_schedule_row, textvariable=self.cozy_times_var, width=20
        )
        self.cozy_schedule_entry.pack(side="left")
        cozy_options = ttk.LabelFrame(cozy_tab, text="Điều khiển", padding=10)
        cozy_options.pack(fill="x")
        self.cozy_save_button = ttk.Button(
            cozy_options, text="Lưu cấu hình", command=self.save_cozy_uids
        )
        self.cozy_save_button.pack(side="left", padx=(0, 8))
        self.cozy_start_button = ttk.Button(
            cozy_options, text="Start", command=self.start_cozy, style="Accent.TButton"
        )
        self.cozy_start_button.pack(side="left", padx=(0, 8))
        self.cozy_stop_button = ttk.Button(
            cozy_options, text="Stop", command=self.stop, state="disabled", style="Stop.TButton"
        )
        self.cozy_stop_button.pack(side="left")
        self.cozy_status_var = tk.StringVar(value="Sẵn sàng. Mở trang sự kiện CozyFarm.")
        ttk.Label(cozy_tab, textvariable=self.cozy_status_var, style="Status.TLabel").pack(
            fill="x", pady=(12, 8)
        )
        cozy_log_frame = ttk.LabelFrame(cozy_tab, text="Log", padding=8)
        cozy_log_frame.pack(fill="both", expand=True)
        self.cozy_log = self._make_log(cozy_log_frame)

        ttk.Label(
            fishing_tab, text="Mở trang chủ Cuộc Thi Câu Cá rồi bấm Start.", style="Muted.TLabel"
        ).pack(anchor="w", pady=(0, 10))
        fishing_options = ttk.LabelFrame(fishing_tab, text="Điều khiển", padding=10)
        fishing_options.pack(fill="x")
        self.fishing_start_button = ttk.Button(
            fishing_options, text="Start", command=self.start_fishing, style="Accent.TButton"
        )
        self.fishing_start_button.pack(side="left", padx=(0, 8))
        self.fishing_stop_button = ttk.Button(
            fishing_options, text="Stop", command=self.stop, state="disabled", style="Stop.TButton"
        )
        self.fishing_stop_button.pack(side="left", padx=(0, 24))
        ttk.Label(fishing_options, text="Số lượt:").pack(side="left", padx=(0, 6))
        self.fishing_run_count_var = tk.StringVar(value=str(fishing_settings.run_count))
        self.fishing_run_count_entry = ttk.Entry(
            fishing_options, textvariable=self.fishing_run_count_var, width=8
        )
        self.fishing_run_count_entry.pack(side="left", padx=(0, 12))
        self.fishing_forever_var = tk.BooleanVar(value=fishing_settings.run_forever)
        ttk.Checkbutton(
            fishing_options,
            text="Chạy vô hạn",
            variable=self.fishing_forever_var,
            command=self._toggle_fishing_run_count,
        ).pack(side="left")
        self._toggle_fishing_run_count()
        fishing_interval_row = ttk.Frame(fishing_tab)
        fishing_interval_row.pack(fill="x", pady=(8, 0))
        ttk.Label(fishing_interval_row, text="Nghỉ giữa lượt (ms, 0 = không chờ):").pack(
            side="left", padx=(0, 6)
        )
        self.fishing_interval_var = tk.StringVar(value=str(fishing_settings.session_interval_ms))
        ttk.Entry(fishing_interval_row, textvariable=self.fishing_interval_var, width=10).pack(
            side="left"
        )
        ttk.Label(
            fishing_tab, textvariable=self.fishing_counts_var, font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", pady=(10, 0))
        self.fishing_status_var = tk.StringVar(value="Sẵn sàng. Mở trang chủ Câu Cá.")
        ttk.Label(fishing_tab, textvariable=self.fishing_status_var, style="Status.TLabel").pack(
            fill="x", pady=(12, 8)
        )
        fishing_log_frame = ttk.LabelFrame(fishing_tab, text="Log", padding=8)
        fishing_log_frame.pack(fill="both", expand=True)
        self.fishing_log = self._make_log(fishing_log_frame)

        ttk.Label(
            campaign_tab,
            text="Mở màn triển khai Chiến dịch để thu hồi Tatari dư và thêm Tatari còn thiếu.",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(0, 10))
        campaign_options = ttk.LabelFrame(campaign_tab, text="Điều khiển", padding=10)
        campaign_options.pack(fill="x")
        self.campaign_start_button = ttk.Button(
            campaign_options, text="Start", command=self.start_campaign, style="Accent.TButton"
        )
        self.campaign_start_button.pack(side="left", padx=(0, 8))
        self.campaign_stop_button = ttk.Button(
            campaign_options, text="Stop", command=self.stop, state="disabled", style="Stop.TButton"
        )
        self.campaign_stop_button.pack(side="left", padx=(0, 8))
        self.campaign_customize_button = ttk.Button(
            campaign_options, text="Tùy chỉnh", command=self._toggle_campaign_manual
        )
        self.campaign_customize_button.pack(side="left")
        self.campaign_status_var = tk.StringVar(value="Sẵn sàng. Mở trang chủ Chiến dịch.")
        ttk.Label(campaign_tab, textvariable=self.campaign_status_var, style="Status.TLabel").pack(
            fill="x", pady=(12, 8)
        )
        self.campaign_stage_var = tk.StringVar(value="Đội hình đề xuất: chưa đọc mã màn")
        ttk.Label(campaign_tab, textvariable=self.campaign_stage_var).pack(anchor="w")
        self.campaign_source_var = tk.StringVar(value="")
        ttk.Label(campaign_tab, textvariable=self.campaign_source_var).pack(anchor="w", pady=(4, 0))
        campaign_workspace = ttk.Frame(campaign_tab)
        campaign_workspace.pack(fill="both", expand=True, pady=(8, 0))
        board_column = ttk.Frame(campaign_workspace)
        board_column.pack(side="left", anchor="n", padx=(0, 10))
        campaign_board = ttk.LabelFrame(board_column, text="Vị trí đội hình 5 × 5", padding=4)
        campaign_board.pack()
        self.campaign_cells: list[list[ttk.Button]] = []
        for row in range(5):
            cells = []
            for column in range(5):
                cell = ttk.Button(
                    campaign_board,
                    text="·",
                    width=3,
                    compound="top",
                    command=partial(self._choose_campaign_cell, row, column),
                )
                cell.grid(row=row, column=column, sticky="ew", padx=1, pady=1)
                cell.bind("<Enter>", partial(self._show_campaign_cell, row, column))
                cells.append(cell)
            self.campaign_cells.append(cells)
        for column in range(5):
            campaign_board.grid_columnconfigure(column, weight=1)
        self.campaign_hover_var = tk.StringVar(value="Chọn ô để xem Tatari")
        ttk.Label(board_column, textvariable=self.campaign_hover_var).pack(anchor="w", pady=(4, 0))
        campaign_log_frame = ttk.LabelFrame(campaign_workspace, text="Log", padding=8)
        campaign_log_frame.pack(side="left", fill="both", expand=True)
        self.campaign_log = self._make_log(campaign_log_frame, height=12)
        self.campaign_log.column("time", width=65)
        self.campaign_log.column("event", width=90)
        self.campaign_log.column("details", width=250)

        update_row = ttk.Frame(content)
        self.version_var = tk.StringVar(
            value=f"GameTool v{__version__} · Dữ liệu v{self.assets_installer.current_version()}"
        )
        ttk.Label(update_row, textvariable=self.version_var).pack(side="left")
        self.open_logs_button = ttk.Button(
            update_row, text="Mở thư mục log", command=self.open_log_directory
        )
        self.open_logs_button.pack(side="left", padx=(12, 0))
        self.update_button = ttk.Button(
            update_row, text="Kiểm tra cập nhật", command=self.check_updates
        )
        self.update_button.pack(side="right")
        self.cancel_update_button = ttk.Button(
            update_row, text="Hủy tải", command=self.updates.cancel.set, state="disabled"
        )
        self.cancel_update_button.pack(side="right", padx=(0, 8))
        self.update_progress = ttk.Progressbar(content, mode="determinate", maximum=100)
        self.update_progress.pack(side="bottom", fill="x")
        update_row.pack(side="bottom", fill="x", pady=(0, 8))
        self.notebook.pack(fill="both", expand=True, pady=(8, 0))
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll)
        if PUBLIC_KEYS:
            self.root.after(0, lambda: self.check_updates(manual=False))
        self.root.after(700, self._show_initial_donate_popup)

    def _show_initial_donate_popup(self) -> None:
        if not self._donate_popup_seen:
            self.show_donate_popup()

    def show_donate_popup(self) -> None:
        self._donate_popup_seen = True
        existing = getattr(self, "_donate_popup", None)
        if existing is not None and existing.winfo_exists():
            existing.lift()
            existing.focus_set()
            return

        popup = tk.Toplevel(self.root)
        self._donate_popup = popup
        popup.title("Ủng hộ GameTool")
        popup.configure(background="#f4f7fb")
        popup.resizable(False, False)
        popup.transient(self.root)

        def close_popup() -> None:
            popup.grab_release()
            popup.destroy()
            self._donate_popup = None

        popup.protocol("WM_DELETE_WINDOW", close_popup)
        popup.bind("<Escape>", lambda _event: close_popup())

        panel = tk.Frame(
            popup, background="#ffffff", highlightbackground="#d4dfed", highlightthickness=1
        )
        panel.pack(fill="both", expand=True, padx=14, pady=8)

        self._donate_cat_image = tk.PhotoImage(
            file=str(resource_root() / "assets" / "donate_cat.png")
        ).subsample(8)
        tk.Label(panel, image=self._donate_cat_image, background="#ffffff").pack(pady=(0, 4))
        tk.Label(
            panel,
            text="Mình xin 1 ly trà sữa nhé? 🧋",
            background="#ffffff",
            foreground="#17263d",
            font=("Segoe UI", 18, "bold"),
        ).pack(padx=12)
        tk.Label(
            panel,
            text=(
                "Nếu GameTool giúp được bạn, ủng hộ mình một ly trà sữa nhé. "
                "Mình sẽ cố gắng cập nhật thường xuyên ạ 💗"
            ),
            background="#ffffff",
            foreground="#65758b",
            font=("Segoe UI", 10),
            wraplength=370,
            justify="center",
        ).pack(padx=18, pady=(6, 7))

        qr_frame = tk.Frame(
            panel, background="#ffffff", highlightbackground="#f0a6b9", highlightthickness=2
        )
        qr_frame.pack(padx=24)
        self._donate_qr_image = tk.PhotoImage(
            file=str(resource_root() / "assets" / "donate_qr.png")
        ).subsample(2)
        tk.Label(qr_frame, image=self._donate_qr_image, background="#ffffff").pack(padx=8, pady=4)

        bank_card = tk.Canvas(
            panel,
            width=370,
            height=88,
            background="#ffffff",
            borderwidth=0,
            highlightthickness=0,
            takefocus=True,
        )
        bank_card.pack(padx=20, pady=(8, 8))
        _draw_rounded_rectangle(bank_card, 0, 0, 370, 88, 20, "#213047", "bank_card")
        bank_card.create_text(
            20, 17, text="Ngân hàng Vietcombank", anchor="w", fill="#ffffff", font=("Segoe UI", 10)
        )
        account_item = bank_card.create_text(
            20, 44, text="9347665645", anchor="w", fill="#ffffff", font=("Segoe UI", 14, "bold")
        )
        bank_card.create_text(
            20, 70, text="TRUONG TIEN THINH", anchor="w", fill="#ffffff", font=("Segoe UI", 10)
        )
        _draw_rounded_rectangle(bank_card, 262, 24, 356, 64, 20, "#8bc5aa", "copy")
        copy_text = bank_card.create_text(
            309,
            44,
            text="Sao chép",
            fill="#21493b",
            font=("Segoe UI", 10, "bold"),
            tags="copy",
        )

        def copy_account(_event: tk.Event | None = None) -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(bank_card.itemcget(account_item, "text"))  # type: ignore[no-untyped-call]
            bank_card.itemconfigure(copy_text, text="Đã chép")

        bank_card.tag_bind("copy", "<Button-1>", copy_account)
        bank_card.bind("<Return>", copy_account)
        bank_card.bind("<space>", copy_account)
        bank_card.tag_bind("copy", "<Enter>", lambda _event: bank_card.configure(cursor="hand2"))
        bank_card.tag_bind("copy", "<Leave>", lambda _event: bank_card.configure(cursor=""))

        def thank_donor() -> None:
            close_popup()
            messagebox.showinfo("Cảm ơn bạn!", "Cảm ơn bạn đã ủng hộ GameTool 💖", parent=self.root)

        RoundedButton(
            panel,
            text="Thôi được, cho nè 💖",
            command=thank_donor,
            width=250,
            height=48,
            radius=24,
            fill="#ec5f83",
            hover_fill="#f27696",
            foreground="#ffffff",
            background="#ffffff",
            font=("Segoe UI", 12, "bold"),
        ).pack()
        RoundedButton(
            panel,
            text="Để lần sau nhé",
            command=close_popup,
            width=170,
            height=32,
            radius=16,
            fill="#ffffff",
            hover_fill="#fff0f4",
            foreground="#65758b",
            background="#ffffff",
            font=("Segoe UI", 10, "bold"),
        ).pack(pady=(5, 6))

        popup.update_idletasks()
        width = popup.winfo_reqwidth()
        height = popup.winfo_reqheight()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - width) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - height) // 2
        popup.geometry(f"+{max(0, x)}+{max(0, y)}")
        popup.grab_set()
        popup.focus_set()

    @staticmethod
    def _make_log(parent: ttk.LabelFrame, height: int = 14) -> ttk.Treeview:
        log = ttk.Treeview(
            parent, columns=("time", "event", "details"), show="headings", height=height
        )
        for key, title, width in (
            ("time", "Thời gian", 90),
            ("event", "Sự kiện", 145),
            ("details", "Chi tiết", 510),
        ):
            log.heading(key, text=title)
            log.column(key, width=width, anchor="w", stretch=key == "details")
        scroll = ttk.Scrollbar(parent, orient="vertical", command=log.yview)
        horizontal = ttk.Scrollbar(parent, orient="horizontal", command=log.xview)
        log.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        log.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(0, weight=1)
        return log

    def append_log(
        self,
        event: str,
        details: str,
        module: Literal["artifact_adventure", "cozy_farm", "fishing", "campaign"] | None = None,
    ) -> None:
        now = datetime.now().strftime("%H:%M:%S")
        selected = module or getattr(self, "active_module", "artifact_adventure")
        if selected == "cozy_farm":
            log = self.cozy_log
        elif selected == "fishing":
            log = self.fishing_log
        elif selected == "campaign":
            log = self.campaign_log
        else:
            log = self.log
        item = log.insert("", "end", values=(now, event, details))
        log.see(item)

    def _toggle_run_count(self) -> None:
        self.run_count_entry.configure(state="disabled" if self.forever_var.get() else "normal")

    def _toggle_fishing_run_count(self) -> None:
        self.fishing_run_count_entry.configure(
            state="disabled" if self.fishing_forever_var.get() else "normal"
        )

    def _active_control(self) -> DesktopControl:
        module = getattr(self, "active_module", "artifact_adventure")
        if module == "cozy_farm":
            return self.cozy_control
        if module == "fishing":
            return self.fishing_control
        if module == "campaign":
            return self.campaign_control
        return self.control

    def _active_status(self) -> tk.StringVar:
        module = getattr(self, "active_module", "artifact_adventure")
        if module == "cozy_farm":
            return self.cozy_status_var
        if module == "fishing":
            return self.fishing_status_var
        if module == "campaign":
            return self.campaign_status_var
        return self.status_var

    def _update_fishing_counts(self) -> None:
        self.fishing_counts_var.set(
            f"Thành công: {self.fishing_success_count} · Thất bại: {self.fishing_failed_count}"
        )

    def open_log_directory(self) -> None:
        try:
            selected = self.notebook.index(self.notebook.select())  # type: ignore[no-untyped-call]
            output = (
                data_root()
                / ("output", "cozy_farm/output", "fishing/output", "campaign/output")[selected]
            )
            output.mkdir(parents=True, exist_ok=True)
            command = (
                "explorer"
                if sys.platform == "win32"
                else "open"
                if sys.platform == "darwin"
                else "xdg-open"
            )
            subprocess.Popen([command, str(output)])
        except (OSError, IndexError, tk.TclError) as error:
            messagebox.showerror("Không mở được thư mục log", str(error), parent=self.root)

    def _emit_worker_event(self, output: Path, event: dict[str, Any]) -> None:
        if event["event"] in ("error", "retry", "retry_exhausted", "assets_rollback"):
            try:
                write_log_event(output, event)
            except OSError as error:
                self.messages.put({"event": "error", "reason": f"Could not save log: {error}"})
        self.messages.put(event)

    def _set_start_buttons(self, state: str) -> None:
        self.start_button.configure(state=state)
        if hasattr(self, "cozy_start_button"):
            self.cozy_start_button.configure(state=state)
        if hasattr(self, "cozy_save_button"):
            self.cozy_save_button.configure(state=state)
        if hasattr(self, "fishing_start_button"):
            self.fishing_start_button.configure(state=state)
        if hasattr(self, "campaign_start_button"):
            self.campaign_start_button.configure(state=state)

    def apply(self) -> bool:
        try:
            settings = self.control.apply_options(
                self.timeout_var.get(),
                self.interval_var.get(),
                self.run_count_var.get(),
                self.forever_var.get(),
                {"Vàng": "yellow", "Đỏ": "red", "Khô máu": "never"}.get(self.retreat_var.get(), ""),
            )
            save_settings(data_root() / "settings.json", settings)
        except (ValueError, OSError) as error:
            messagebox.showerror("Cấu hình không hợp lệ", str(error), parent=self.root)
            return False
        self.timeout_var.set(str(settings.click_timeout_ms))
        self.interval_var.set(str(settings.session_interval_ms))
        self.run_count_var.set(str(settings.run_count))
        mode = "vô hạn" if settings.run_forever else f"{settings.run_count} lượt"
        retreat = {"yellow": "Vàng", "red": "Đỏ", "never": "Khô máu"}[settings.retreat_at]
        self.append_log(
            "Cấu hình",
            f"Chờ màn hình đổi {settings.click_timeout_ms} ms · nghỉ {settings.session_interval_ms} ms · {mode} · Rút lui: {retreat}",
            module="artifact_adventure",
        )
        return True

    def start(self) -> None:
        if getattr(self, "_update_blocked", False):
            return
        if self.worker is not None and self.worker.is_alive():
            return
        if not self.apply():
            return
        self.active_module = "artifact_adventure"
        self.control.stop_event.clear()
        self._set_start_buttons("disabled")
        self.stop_button.configure(state="normal")
        self.status_var.set("Đang tìm LDPlayer...")
        self.append_log("Start", "Đang tìm LDPlayer và kiểm tra độ phân giải, DPI")
        self.worker = threading.Thread(target=self.run_worker, name="GameToolWorker", daemon=True)
        self.worker.start()

    def save_cozy_uids(self) -> None:
        try:
            uids = parse_uids(self.cozy_uid_text.get("1.0", "end"))
            threshold = parse_growth_threshold(self.cozy_growth_var.get())
            schedule_times = parse_utc_times(self.cozy_times_var.get())
            schedule_enabled = self.cozy_schedule_var.get()
            save_cozy_settings(
                data_root() / "cozy_farm/settings.json",
                uids,
                threshold,
                schedule_enabled,
                schedule_times,
            )
        except (ValueError, OSError) as error:
            messagebox.showerror("Cấu hình CozyFarm không hợp lệ", str(error), parent=self.root)
            return
        self.cozy_uids = uids
        self.cozy_min_growth_percent = threshold
        self.cozy_schedule_enabled = schedule_enabled
        self.cozy_schedule_times = schedule_times
        state = "bật" if schedule_enabled else "tắt"
        self.cozy_status_var.set(f"Đã lưu {len(uids)} UID · ngưỡng {threshold}% · lịch {state}.")
        self.append_log(
            "Lưu cấu hình",
            f"{len(uids)} UID · ngưỡng {threshold}% · lịch {state} ({', '.join(schedule_times)} UTC)",
            module="cozy_farm",
        )

    def start_cozy(self, scheduled: bool = False) -> None:
        if getattr(self, "_update_blocked", False):
            return
        if self.worker is not None and self.worker.is_alive():
            return
        if not scheduled:
            try:
                edited_uids = parse_uids(self.cozy_uid_text.get("1.0", "end"))
                edited_threshold = parse_growth_threshold(self.cozy_growth_var.get())
                edited_schedule_times = parse_utc_times(self.cozy_times_var.get())
            except ValueError as error:
                messagebox.showerror("Cấu hình CozyFarm không hợp lệ", str(error), parent=self.root)
                return
            if (
                edited_uids != self.cozy_uids
                or edited_threshold != self.cozy_min_growth_percent
                or edited_schedule_times != self.cozy_schedule_times
                or self.cozy_schedule_var.get() != self.cozy_schedule_enabled
            ):
                messagebox.showerror(
                    "Cấu hình chưa lưu", "Bấm Lưu cấu hình trước khi Start.", parent=self.root
                )
                return
        self.active_module = "cozy_farm"
        self.cozy_control.stop_event.clear()
        self._set_start_buttons("disabled")
        self.cozy_stop_button.configure(state="normal")
        self.cozy_status_var.set("Đang tìm LDPlayer...")
        self.append_log(
            "Lịch" if scheduled else "Start",
            f"Đang tìm Hỗ Trợ cho UID {self.cozy_uids[0]} (1/{len(self.cozy_uids)})",
        )
        self.worker = threading.Thread(
            target=self.run_cozy_worker, name="CozyFarmWorker", daemon=True
        )
        self.worker.start()

    def start_fishing(self) -> None:
        if getattr(self, "_update_blocked", False):
            return
        if self.worker is not None and self.worker.is_alive():
            return
        try:
            settings = self.fishing_control.apply_options(
                str(self.fishing_control.timeout_ms),
                self.fishing_interval_var.get(),
                self.fishing_run_count_var.get(),
                self.fishing_forever_var.get(),
            )
            save_settings(data_root() / "fishing/settings.json", settings)
        except (ValueError, OSError) as error:
            messagebox.showerror("Cấu hình Câu Cá không hợp lệ", str(error), parent=self.root)
            return
        self.active_module = "fishing"
        self.fishing_timing_clicks = 0
        self.fishing_caught_this_round = False
        self.fishing_round_completed = False
        self.fishing_control.stop_event.clear()
        self._set_start_buttons("disabled")
        self.fishing_stop_button.configure(state="normal")
        self.fishing_status_var.set("Đang tìm LDPlayer...")
        mode = "vô hạn" if settings.run_forever else f"{settings.run_count} lượt"
        self.append_log("Start", f"Đang tìm nút câu cá · {mode}", module="fishing")
        self.worker = threading.Thread(
            target=self.run_fishing_worker, name="FishingWorker", daemon=True
        )
        self.worker.start()

    def _render_campaign_board(self) -> None:
        try:
            lookup = self._campaign_editor.active_lookup()
        except RuntimeError:
            return
        if lookup.formation is None:
            for cell_row in self.campaign_cells:
                for cell in cell_row:
                    cell.configure(image="", text="·")
            return
        for row, values in enumerate(lookup.formation.board):
            for column, unit in enumerate(values):
                image: tk.PhotoImage | str = ""
                if unit is not None:
                    if unit.image_path not in self._campaign_images:
                        self._campaign_images[unit.image_path] = tk.PhotoImage(
                            file=str(unit.image_path)
                        ).subsample(7)
                    image = self._campaign_images[unit.image_path]
                self.campaign_cells[row][column].configure(
                    image=image,
                    text="" if unit else ("+" if self._campaign_editor.manual_enabled else "·"),
                )

    def _show_campaign_cell(self, row: int, column: int, _event: tk.Event) -> None:
        try:
            lookup = self._campaign_editor.active_lookup()
        except RuntimeError:
            return
        if lookup.formation is None:
            return
        unit = lookup.formation.board[row][column]
        self.campaign_hover_var.set(
            f"Ô {row + 1}-{column + 1}: {unit.name}"
            if unit
            else f"Ô {row + 1}-{column + 1}: trống"
        )

    def _toggle_campaign_manual(self) -> None:
        enabled = not self._campaign_editor.manual_enabled
        self._campaign_editor.manual_enabled = enabled
        self.campaign_customize_button.configure(text="Dùng đề xuất" if enabled else "Tùy chỉnh")
        if self._campaign_editor.stage is None:
            self.campaign_status_var.set(
                "Tùy chỉnh đã bật. Bấm Start để nạp đội hình đề xuất."
                if enabled
                else "Sẵn sàng. Mở màn xếp đội hình Chiến dịch."
            )
        elif self._campaign_waiting_for_edit:
            self.campaign_status_var.set(
                "Chọn Tatari trên bảng rồi bấm Start để tiếp tục."
                if enabled
                else "Đã chọn đội hình đề xuất. Bấm Start để tiếp tục."
            )
        self._render_campaign_board()

    def _choose_campaign_cell(self, row: int, column: int) -> None:
        if not self._campaign_editor.manual_enabled:
            messagebox.showinfo(
                "Chưa có đội hình",
                "Bấm Tùy chỉnh để chọn Tatari cho từng ô.",
                parent=self.root,
            )
            return
        if self._campaign_editor.stage is None:
            messagebox.showinfo(
                "Chưa có đội hình",
                "Bấm Start để đọc mã màn và nạp đội hình, sau đó chọn ô này.",
                parent=self.root,
            )
            return
        if (
            self.worker is not None
            and self.worker.is_alive()
            and not self._campaign_waiting_for_edit
        ):
            messagebox.showinfo(
                "Đội hình đang chạy",
                "Bấm Stop và chờ tool dừng trước khi chỉnh đội hình.",
                parent=self.root,
            )
            return
        if self._campaign_catalog is None:
            self._campaign_catalog = TatariCatalog(resource_root() / "assets")
        catalog = self._campaign_catalog
        lookup = self._campaign_editor.active_lookup()
        if lookup.formation is None:
            return
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Tatari · ô {row + 1}-{column + 1}")
        dialog.geometry("680x600")
        dialog.minsize(640, 480)
        dialog.transient(self.root)
        dialog.grab_set()
        content = ttk.Frame(dialog, padding=14)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="Chọn Tatari", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            content, text=f"Ô {row + 1}-{column + 1} · bấm vào hình để chọn", style="Muted.TLabel"
        ).pack(anchor="w", pady=(0, 10))
        ttk.Label(content, text="Tìm tên Tatari", style="Muted.TLabel").pack(
            anchor="w", pady=(0, 4)
        )
        search = tk.StringVar()
        search_entry = ttk.Entry(content, textvariable=search)
        search_entry.pack(fill="x", pady=(0, 10))
        filters = tk.Frame(content, background="#f4f7fb")
        filters.pack(fill="x", pady=(0, 10))
        selected_element = tk.StringVar(value="all")
        filter_buttons: dict[str, tk.Button] = {}

        def filter_command(value: str) -> Callable[[], None]:
            def choose() -> None:
                select_element(value)

            return choose

        for key, label, color in (
            ("all", "Tất cả", "#30264f"),
            ("water", "Nước", "#1684df"),
            ("fire", "Lửa", "#e83d58"),
            ("grass", "Lá", "#49ad38"),
            ("rock", "Đá", "#956637"),
            ("lightning", "Điện", "#d49a0b"),
        ):
            button = tk.Button(
                filters,
                text=label,
                background=color,
                foreground="white",
                activebackground=color,
                activeforeground="white",
                borderwidth=1,
                relief="flat",
                font=("Segoe UI", 9, "bold"),
                padx=10,
                pady=5,
                command=filter_command(key),
            )
            button.pack(side="left", padx=(0, 6))
            filter_buttons[key] = button

        gallery = ttk.Frame(content)
        gallery.pack(fill="both", expand=True)
        canvas = tk.Canvas(gallery, background="#f4f7fb", highlightthickness=0)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(gallery, orient="vertical", command=canvas.yview)
        scrollbar.pack(side="right", fill="y")
        canvas.configure(yscrollcommand=scrollbar.set)
        cards = tk.Frame(canvas, background="#f4f7fb")
        canvas_window = canvas.create_window((0, 0), window=cards, anchor="nw")
        cards.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(canvas_window, width=event.width))
        for index in range(4):
            cards.grid_columnconfigure(index, weight=1)
        photos: dict[Path, tk.PhotoImage] = {}
        placed = {unit.tatari.family.casefold(): unit.tatari for unit in lookup.positions}
        current = lookup.formation.board[row][column]

        def scroll_cards(event: tk.Event) -> None:
            canvas.yview_scroll(-3 if event.delta > 0 else 3, "units")

        canvas.bind("<MouseWheel>", scroll_cards)

        def apply_selection(unit: TatariReference | None) -> None:
            try:
                self._campaign_editor.set_cell(row + 1, column + 1, unit)
            except (RuntimeError, ValueError) as error:
                messagebox.showerror("Đội hình không hợp lệ", str(error), parent=dialog)
                return
            self._render_campaign_board()
            dialog.destroy()

        def selection_click(choice: TatariReference) -> Callable[[tk.Event], None]:
            def choose(_event: tk.Event) -> None:
                apply_selection(choice)

            return choose

        def refresh(*_: object) -> None:
            for widget in cards.winfo_children():
                widget.destroy()
            choices = catalog.family_representatives(
                query=search.get(),
                element=None if selected_element.get() == "all" else selected_element.get(),
            )
            for index, representative in enumerate(choices):
                unit = placed.get(representative.family.casefold(), representative)
                active = current is not None and unit.family.casefold() == current.family.casefold()
                background = {
                    "water": "#e9f5ff", "fire": "#fff0f2", "grass": "#edf9e9",
                    "rock": "#f7f0e8", "lightning": "#fff8df",
                }[unit.element]
                card = tk.Frame(
                    cards, width=136, height=122, background=background,
                    highlightthickness=2,
                    highlightbackground="#2469d8" if active else "#d9e3ef",
                )
                card.grid(row=index // 4, column=index % 4, padx=5, pady=5, sticky="nsew")
                card.pack_propagate(False)
                if unit.image_path not in photos:
                    original = tk.PhotoImage(master=dialog, file=str(unit.image_path))
                    factor = max(1, (max(original.width(), original.height()) + 71) // 72)
                    photos[unit.image_path] = original.subsample(factor)
                portrait = tk.Label(card, image=photos[unit.image_path], background=background)
                portrait.pack(expand=True, pady=(3, 0))
                name = tk.Label(
                    card, text=unit.name, background=background, foreground="#26374f",
                    font=("Segoe UI", 9, "bold"), wraplength=120,
                )
                name.pack(pady=(0, 4))
                choose_card = selection_click(unit)
                for widget in (card, portrait, name):
                    widget.bind("<Button-1>", choose_card)
                    widget.bind("<MouseWheel>", scroll_cards)
                if unit.family.casefold() in placed:
                    check = tk.Label(
                        card, text="✓", background="#2da66f", foreground="white",
                        font=("Segoe UI", 9, "bold"), padx=3,
                    )
                    check.place(relx=1, x=-4, y=4, anchor="ne")
                    check.bind("<Button-1>", choose_card)
            if not choices:
                tk.Label(
                    cards, text="Không tìm thấy Tatari", background="#f4f7fb",
                    foreground="#65758b", font=("Segoe UI", 10),
                ).grid(row=0, column=0, columnspan=4, pady=32)
            canvas.yview_moveto(0)

        def select_element(value: str) -> None:
            selected_element.set(value)
            for key, button in filter_buttons.items():
                button.configure(relief="sunken" if key == value else "flat")
            refresh()

        actions = ttk.Frame(content)
        actions.pack(fill="x", pady=(8, 0))
        ttk.Button(actions, text="Bỏ trống", command=lambda: apply_selection(None)).pack(
            side="left"
        )
        ttk.Button(actions, text="Đóng", command=dialog.destroy).pack(side="right")
        search.trace_add("write", refresh)
        refresh()
        search_entry.focus_set()

    def start_campaign(self) -> None:
        if getattr(self, "_update_blocked", False):
            return
        if self._campaign_waiting_for_edit and self.worker is not None and self.worker.is_alive():
            self._campaign_waiting_for_edit = False
            self._campaign_resume.set()
            self.campaign_start_button.configure(state="disabled")
            self.campaign_customize_button.configure(state="disabled")
            self.campaign_status_var.set("Đang áp dụng đội hình đã chọn...")
            return
        if self.worker is not None and self.worker.is_alive():
            return
        self.active_module = "campaign"
        self.campaign_control.stop_event.clear()
        self._campaign_resume.clear()
        self._campaign_waiting_for_edit = False
        self._campaign_wait_notice_logged = False
        self._set_start_buttons("disabled")
        self.campaign_customize_button.configure(state="disabled")
        self.campaign_stop_button.configure(state="normal")
        self.campaign_status_var.set("Đang tìm LDPlayer...")
        self.append_log("Kiểm tra", "Đang nhận diện màn xếp đội hình Chiến dịch")
        self.worker = threading.Thread(
            target=self.run_campaign_worker, name="CampaignWorker", daemon=True
        )
        self.worker.start()

    def _on_campaign_tab(self) -> None:
        if self.notebook.index(self.notebook.select()) != 3 or self._campaign_warm_started:  # type: ignore[no-untyped-call]
            return
        self._campaign_warm_started = True
        threading.Thread(
            target=self._warm_campaign_runtime, name="CampaignPreload", daemon=True
        ).start()

    def _warm_campaign_runtime(self) -> None:
        try:
            self.campaign_runtime_cache.get()
            self.messages.put({"event": "campaign_runtime_ready"})
        except Exception as error:  # noqa: BLE001 - report background preload failures
            self.messages.put({"event": "campaign_runtime_error", "reason": str(error)})

    def _tick_cozy_schedule(self, now: datetime | None = None) -> None:
        if not getattr(self, "cozy_schedule_enabled", False):
            return
        current = now or datetime.now(UTC)
        if current.tzinfo is None:
            raise ValueError("Schedule clock must include a timezone")
        utc = current.astimezone(UTC)
        time_text = utc.strftime("%H:%M")
        if time_text not in self.cozy_schedule_times:
            return
        slot = utc.strftime("%Y-%m-%dT%H:%MZ")
        if slot == self._last_cozy_schedule_slot:
            return
        try:
            claimed = claim_utc_slot(data_root() / "cozy_farm/schedule_state.json", slot)
        except OSError as error:
            self.append_log("Lịch lỗi", str(error), module="cozy_farm")
            return
        self._last_cozy_schedule_slot = slot
        if not claimed:
            return
        if (self.worker is not None and self.worker.is_alive()) or self._update_blocked:
            self.append_log("Lịch", f"Đã bỏ qua {time_text} UTC: tool đang bận", module="cozy_farm")
            return
        self.start_cozy(scheduled=True)

    def stop(self) -> None:
        self._active_control().stop_event.set()
        module = getattr(self, "active_module", "artifact_adventure")
        if module == "cozy_farm":
            stop_button = self.cozy_stop_button
        elif module == "fishing":
            stop_button = self.fishing_stop_button
        elif module == "campaign":
            stop_button = self.campaign_stop_button
            if getattr(self, "_campaign_waiting_for_edit", False):
                self._campaign_resume.set()
                self._campaign_waiting_for_edit = False
                self.campaign_start_button.configure(state="disabled")
        else:
            stop_button = self.stop_button
        stop_button.configure(state="disabled")
        self._active_status().set("Đang dừng...")
        self.append_log("Stop", "Đang chờ thao tác ADB hiện tại kết thúc")

    def check_updates(self, manual: bool = True) -> None:
        if self.update_button.instate(["disabled"]):
            return
        if not PUBLIC_KEYS:
            if manual:
                messagebox.showinfo(
                    "Cập nhật", "Chưa cấu hình khóa phát hành công khai.", parent=self.root
                )
            return

        def worker() -> None:
            try:
                self.updates.check(manual)
            finally:
                self.messages.put({"event": "update_check_done"})

        threading.Thread(target=worker, daemon=True).start()

    def _download_update(self, kind: str) -> None:
        def worker() -> None:
            try:
                self.updates.download_release(kind, data_root())
            except Exception as error:  # noqa: BLE001 - report background update failures to GUI
                self.messages.put({"event": "update_error", "message": str(error)})

        threading.Thread(target=worker, daemon=True).start()

    def _apply_update(self) -> None:
        if getattr(self, "_pending_update", None) is None:
            return
        pending = self._pending_update
        assert pending is not None
        kind, path = pending
        if self.worker is not None and self.worker.is_alive():
            return
        self._pending_update = None
        try:
            if kind == "assets":
                self.updates.apply_assets(path, data_root())
                self.version_var.set(
                    f"GameTool v{__version__} · Dữ liệu v{self.assets_installer.current_version()}"
                )
            elif kind == "app":
                manifest = self.updates.manifest
                assert manifest is not None
                WindowsExeInstaller().apply(path, self.update_state, manifest.app.latest_version)
                self._restarting = True
                self.root.destroy()
                return
        except Exception as error:  # noqa: BLE001 - keep current installation on update failure
            self.append_log("Cập nhật lỗi", str(error))
            messagebox.showerror("Cập nhật lỗi", str(error), parent=self.root)

    def clear_logs(self) -> None:
        if (
            self.worker is not None
            and self.worker.is_alive()
            and getattr(self, "active_module", "artifact_adventure") == "artifact_adventure"
        ):
            self._clear_after_stop = True
            if not self._active_control().stop_event.is_set():
                self.stop()
            self._active_status().set("Đang dừng để xóa log và ảnh chụp...")
            return
        self._clear_logs_now()

    def _clear_logs_now(self) -> None:
        try:
            clear_output(data_root() / "output")
        except OSError as error:
            messagebox.showerror("Không xóa được log", str(error), parent=self.root)
            return
        for row in self.log.get_children():
            self.log.delete(row)
        self.status_var.set("Đã xóa log và ảnh chụp")

    @staticmethod
    def _compile_runner(
        flow_path: Path,
        template_root: Path,
        adb: AdbClient,
        source: AdbFrameSource | WgcSource,
        control: DesktopControl,
        text_value: str | None = None,
        zoom_out: Callable[[], None] | None = None,
        min_growth_percent: int = 220,
        uids: tuple[str, ...] | None = None,
        controller: InputController | None = None,
    ) -> Runner:
        flow = load_flow(flow_path, template_root)
        if flow.module == "cozy_farm" and zoom_out is None:
            raise ValueError("LDPlayer zoom control is unavailable")
        clock = RealClock()
        gate = ClickGate(
            clock,
            flow.safety.min_click_interval_ms / 1000,
            (
                flow.safety.click_jitter_ms[0] / 1000,
                flow.safety.click_jitter_ms[1] / 1000,
            ),
        )
        runner = compile_flow(
            flow,
            template_root,
            GatedInput(
                StopAwareInput(
                    controller
                    if controller is not None
                    else AdbInput(adb, cast(AdbFrameSource, source), zoom_out=zoom_out),
                    control.stop_event,
                ),
                gate,
            ),
            clock,
            text_value=text_value,
        )
        if flow.module == "cozy_farm":
            selected_uids = uids if uids is not None else ((text_value,) if text_value else ())
            if not selected_uids:
                raise ValueError("CozyFarm UID list is empty")
            return CozyFarmGrowthRunner(
                runner,
                make_house_arrival_detector(template_root),
                make_plant_badge_detector(template_root),
                GrowthPanelReader(template_root),
                min_growth_percent,
                make_supported_detector(template_root),
                make_close_button_detector(template_root, Rect(205, 875, 130, 80)),
                selected_uids,
            )
        return runner

    def run_worker(self) -> None:
        output = data_root() / "output"

        def emit(event: dict[str, Any]) -> None:
            self._emit_worker_event(output, event)

        try:
            adb_path, serial, title = discover_ldplayer()
            emit({"event": "device", "title": title, "serial": serial})
            adb = AdbClient(str(adb_path), serial)
            density = adb.display_density()
            source = AdbFrameSource(adb)

            def make_runner() -> Runner:
                base = resource_root()
                current = self.assets_installer.current_paths()

                flow_path, template_root = current or (
                    base / "config/artifact_adventure.yaml",
                    base / "assets",
                )
                try:
                    return self._compile_runner(flow_path, template_root, adb, source, self.control)
                except Exception as error:
                    if current is None:
                        raise
                    previous = self.assets_installer.rollback_previous()
                    self.update_state.update(assets_version=previous)
                    emit({"event": "assets_rollback", "message": str(error), "version": previous})
                    flow_path, template_root = self.assets_installer.current_paths() or (
                        base / "config/artifact_adventure.yaml",
                        base / "assets",
                    )
                    return self._compile_runner(flow_path, template_root, adb, source, self.control)

            run_repeated_sessions(
                lambda: run_session(
                    source,
                    make_runner,
                    self.control,
                    emit,
                    output,
                    density,
                ),
                lambda: wait_for_start(source, make_runner, self.control),
                self.control,
                emit,
            )
        except Exception as error:  # noqa: BLE001 - surface worker failures in the GUI
            emit({"event": "error", "reason": str(error)})
        finally:
            self.messages.put({"event": "worker_done"})

    def run_cozy_worker(self) -> None:
        output = data_root() / "cozy_farm/output"

        def emit(event: dict[str, Any]) -> None:
            self._emit_worker_event(output, event)

        try:
            adb_path, serial, title = discover_ldplayer()
            emit({"event": "device", "title": title, "serial": serial})
            adb = AdbClient(str(adb_path), serial)
            density = adb.display_density()
            source = AdbFrameSource(adb)
            base = resource_root()
            windows = find_ldplayer_windows()
            if len(windows) != 1:
                raise ValueError("Expected one LDPlayer window for zoom")
            zoom = LdPlayerZoom(windows[0].hwnd)
            run_session(
                source,
                lambda: self._compile_runner(
                    base / "config/cozy_farm.yaml",
                    base / "assets",
                    adb,
                    source,
                    self.cozy_control,
                    self.cozy_uids[0],
                    zoom.zoom_out,
                    self.cozy_min_growth_percent,
                    self.cozy_uids,
                ),
                self.cozy_control,
                emit,
                output,
                density,
            )
        except Exception as error:  # noqa: BLE001 - surface worker failures in the GUI
            emit({"event": "error", "reason": str(error)})
        finally:
            self.messages.put({"event": "worker_done"})

    def run_fishing_worker(self) -> None:
        output = data_root() / "fishing/output"

        def emit(event: dict[str, Any]) -> None:
            self._emit_worker_event(output, event)

        try:
            adb_path, serial, title = discover_ldplayer()
            emit({"event": "device", "title": title, "serial": serial})
            adb = AdbClient(str(adb_path), serial)
            density = adb.display_density()
            fast_capture = sys.platform == "win32"
            source: AdbFrameSource | WgcSource
            controller: InputController
            if fast_capture:
                viewport = locate_viewport()
                fallback = AdbFrameSource(adb)
                source = WgcSource(viewport, locator=locate_viewport, fallback=fallback)
                controller = WindowOrAdbInput(
                    source, PostMessageInput(viewport, delay_s=0.01), AdbInput(adb, fallback)
                )
            else:
                source = AdbFrameSource(adb)
                controller = AdbInput(adb, source)
            base = resource_root()

            def make_runner() -> Runner:
                return self._compile_runner(
                    base / "config/fishing.yaml",
                    base / "assets",
                    adb,
                    source,
                    self.fishing_control,
                    controller=controller,
                )

            run_repeated_sessions(
                lambda: run_session(
                    source,
                    make_runner,
                    self.fishing_control,
                    emit,
                    output,
                    density,
                    verify_resolution=not fast_capture,
                ),
                lambda: wait_for_start(
                    source,
                    make_runner,
                    self.fishing_control,
                    verify_resolution=not fast_capture,
                    output=output,
                    emit=emit,
                ),
                self.fishing_control,
                emit,
            )
        except Exception as error:  # noqa: BLE001 - surface worker failures in the GUI
            emit({"event": "error", "reason": str(error)})
        finally:
            self.messages.put({"event": "worker_done"})

    def run_campaign_worker(self) -> None:
        output = data_root() / "campaign/output"
        runtime = None
        last_frame = None

        def emit(event: dict[str, Any]) -> None:
            if event["event"].startswith("campaign_"):
                write_log_event(output, event)
            self._emit_worker_event(output, event)

        try:
            adb_path, serial, title = discover_ldplayer()
            emit({"event": "device", "title": title, "serial": serial})
            adb = AdbClient(str(adb_path), serial)
            density = adb.display_density()
            fast_capture = sys.platform == "win32"
            source: AdbFrameSource | WgcSource
            controller: InputController
            fallback_source: AdbFrameSource | None = None
            fallback_input: AdbInput | None = None
            if fast_capture:
                viewport = locate_viewport()
                fallback_source = AdbFrameSource(adb)
                fallback_input = AdbInput(adb, fallback_source)
                source = WgcSource(viewport, locator=locate_viewport, fallback=fallback_source)
                controller = WindowOrAdbInput(
                    source, PostMessageInput(viewport, delay_s=0.01), fallback_input
                )
            else:
                source = AdbFrameSource(adb)
                controller = AdbInput(adb, source)
            cache = getattr(self, "campaign_runtime_cache", None)
            if cache is None:
                cache = CampaignRuntimeCache(resource_root() / "assets")
                self.campaign_runtime_cache = cache
            runtime = cache.get()
            detector = runtime.home
            stage_reader = runtime.stage
            loss_tracker = CampaignLossTracker(output / "losses.json", serial)
            source.start()
            try:
                capture_deadline = time.monotonic() + 10
                transition_deadline: float | None = None
                next_wait_notice = 0.0
                boss_clicked = False
                game_home_clicked = False
                continue_clicked = False
                battle_stage: str | None = None
                while not self.campaign_control.stop_event.is_set():
                    frame = source.latest()
                    if frame is None:
                        if time.monotonic() >= capture_deadline:
                            break
                        self.campaign_control.stop_event.wait(0.05)
                        continue
                    capture_deadline = time.monotonic() + 10
                    last_frame = frame
                    if not fast_capture:
                        check_resolution(source.raw_width, source.raw_height)
                    check_density(density)
                    if not detector.deployment_bar_visible(frame.image):
                        game_home_battle = getattr(runtime, "game_home_battle", None)
                        home_point = (
                            game_home_battle.detect(frame.image)
                            if game_home_battle is not None else None
                        )
                        if home_point is None:
                            game_home_clicked = False
                        elif not game_home_clicked:
                            controller.tap(home_point)
                            emit({"event": "campaign_game_home_entry"})
                            game_home_clicked = True
                            transition_deadline = time.monotonic() + 60
                            self.campaign_control.stop_event.wait(0.5)
                            continue
                        auto_battle = getattr(runtime, "auto_battle", None)
                        now = time.monotonic()
                        if auto_battle is not None and auto_battle.detect(frame.image):
                            transition_deadline = now + 60
                        observed_stage = stage_reader.read(frame.image)
                        if observed_stage is not None:
                            observed = f"{observed_stage[0]}-{observed_stage[1]}"
                            if battle_stage is not None and observed != battle_stage:
                                loss_tracker.clear(battle_stage)
                            battle_stage = observed
                        retry = retry_if_defeated(
                            frame,
                            source,
                            controller,
                            runtime.retry_button.detect,
                            detector.deployment_bar_visible,
                            stage_reader.read,
                            loss_tracker,
                            stage_hint=battle_stage,
                        )
                        if retry is not None:
                            emit(
                                {
                                    "event": "campaign_retry",
                                    "stage": retry.stage,
                                    "losses": retry.losses,
                                    "reason": retry.reason,
                                }
                            )
                            if retry.reason != "retry":
                                return
                            battle_stage = retry.stage
                            transition_deadline = time.monotonic() + 60
                            continue
                        continue_point = runtime.continue_button.detect(frame.image)
                        if continue_point is not None and not continue_clicked:
                            if battle_stage is not None:
                                loss_tracker.clear(battle_stage)
                                battle_stage = None
                            controller.tap(continue_point)
                            emit({"event": "campaign_continue"})
                            continue_clicked = True
                            transition_deadline = time.monotonic() + 60
                        elif continue_point is None:
                            continue_clicked = False
                        boss_point = runtime.boss.detect(frame.image)
                        if continue_point is None and boss_point is not None and not boss_clicked:
                            controller.tap(boss_point)
                            emit({"event": "campaign_boss_entry"})
                            boss_clicked = True
                            transition_deadline = time.monotonic() + 60
                        elif boss_point is None:
                            boss_clicked = False
                        now = time.monotonic()
                        if transition_deadline is not None and now >= transition_deadline:
                            screenshot = output / "deployment_timeout.png"
                            output.mkdir(parents=True, exist_ok=True)
                            if not cv2.imwrite(str(screenshot), frame.image):
                                raise OSError(f"Could not save screenshot: {screenshot}")
                            diagnosis = runtime.save_diagnosis(
                                output, frame.image, "deployment_timeout"
                            )
                            emit({
                                "event": "campaign_deployment_timeout",
                                "frame": str(screenshot),
                                "diagnosis": str(diagnosis),
                            })
                            return
                        if now >= next_wait_notice:
                            emit({"event": "campaign_waiting_for_bar"})
                            next_wait_notice = now + 10
                        self.campaign_control.stop_event.wait(0.5)
                        continue
                    transition_deadline = None
                    score = detector.detect(frame.image)
                    if score is not None:
                        emit({"event": "campaign_home", "score": score})
                        stage_code = stage_reader.read(frame.image)
                        if stage_code is None:
                            screenshot = output / "unknown_stage.png"
                            output.mkdir(parents=True, exist_ok=True)
                            if not cv2.imwrite(str(screenshot), frame.image):
                                raise OSError(f"Could not save screenshot: {screenshot}")
                            diagnosis = runtime.save_diagnosis(output, frame.image, "stage_unknown")
                            emit(
                                {
                                    "event": "campaign_stage_unknown",
                                    "frame": str(screenshot),
                                    "diagnosis": str(diagnosis),
                                }
                            )
                            return
                        chapter, stage = stage_code
                        lookup = runtime.formation(f"{chapter}-{stage}")
                        formation = lookup.formation
                        editor = getattr(self, "_campaign_editor", None)
                        if editor is None:
                            editor = CampaignFormationSelection()
                            self._campaign_editor = editor
                        editor.load(f"{chapter}-{stage}", lookup)
                        if formation is None:
                            diagnosis = runtime.save_diagnosis(
                                output, frame.image, "formation_missing"
                            )
                            emit(
                                {
                                    "event": "campaign_formation_missing",
                                    "chapter": chapter,
                                    "stage": stage,
                                    "errors": lookup.errors,
                                    "diagnosis": str(diagnosis),
                                }
                            )
                            return
                        emit(
                            {
                                "event": "campaign_formation",
                                "chapter": chapter,
                                "stage": stage,
                                "level": formation.level,
                                "source_url": formation.source_url,
                                "provider": lookup.provider,
                                "errors": lookup.errors,
                                "board": [
                                    [f"{unit.name} T{unit.tier}" if unit else "" for unit in row]
                                    for row in formation.board
                                ],
                            }
                        )
                        if editor.manual_enabled:
                            emit({"event": "campaign_manual_ready", "stage": f"{chapter}-{stage}"})
                            resume = getattr(self, "_campaign_resume", None)
                            if resume is None:
                                resume = threading.Event()
                                self._campaign_resume = resume
                            while not self.campaign_control.stop_event.is_set():
                                if resume.wait(0.1):
                                    break
                            if self.campaign_control.stop_event.is_set():
                                emit({"event": "stopped"})
                                return
                        lookup = editor.active_lookup()
                        recommended = {
                            placement.tatari.family.casefold() for placement in lookup.positions
                        }
                        target_count = len(lookup.positions)
                        scan_started = time.perf_counter()
                        scan_backend = getattr(source, "last_backend", "adb")
                        count_before = runtime.count.read(frame.image)
                        verified_board = verified_campaign_inventory(
                            frame.image,
                            runtime.board,
                            recommended,
                            {placement.tatari.name.casefold() for placement in lookup.positions},
                            count_before,
                        )
                        memory = (
                            CampaignBoardMemory(f"{chapter}-{stage}", verified_board, frame.image)
                            if verified_board is not None
                            else load_board_memory(output, serial, runtime)
                        )
                        slots = () if verified_board is not None else rank_from_board_memory(
                            frame.image, count_before, memory, runtime
                        )
                        memory_used = slots is not None and verified_board is None
                        if slots is None:
                            slots = runtime.board.rank_slots(frame.image, recommended)
                        candidates = (
                            () if verified_board is not None
                            else select_recall_candidates(slots, recommended)
                        )
                        if not candidates and not memory_used and verified_board is None:
                            retry_frame = source.latest()
                            if (
                                retry_frame is not None
                                and detector.detect(retry_frame.image) is not None
                            ):
                                slots = runtime.board.rank_slots(
                                    retry_frame.image, recommended, slots
                                )
                                candidates = select_recall_candidates(slots, recommended)
                                frame = retry_frame
                        count_before = runtime.count.read(frame.image)
                        candidates = suppress_recall_for_complete_board(
                            frame.image, runtime.board, recommended, count_before, candidates,
                            from_verified_memory=memory_used,
                        )
                        candidates = candidates[:1]
                        needs_recall_diagnosis = (
                            not candidates and count_before != target_count and verified_board is None
                        )
                        diagnosis_path = None
                        scan_ms = round((time.perf_counter() - scan_started) * 1000, 1)
                        recalled = []
                        if not detector.deployment_bar_visible(frame.image):
                            emit({"event": "campaign_waiting_for_bar"})
                            return
                        for _, item in candidates:
                            if self.campaign_control.stop_event.is_set():
                                emit({"event": "stopped"})
                                return
                            controller.tap(item.point)
                            recalled.append(item.tatari.name)
                            if self.campaign_control.stop_event.wait(0.4):
                                emit({"event": "stopped"})
                                return
                        if recalled:
                            if count_before is None:
                                raise RuntimeError("Chưa đọc được số triển khai trước khi thu hồi")
                            expected = count_before - len(recalled)
                            on_read = lambda value, elapsed, expected=expected: emit(
                                {
                                    "event": "campaign_count_progress",
                                    "count": value,
                                    "expected": expected,
                                    "elapsed_ms": round(elapsed, 1),
                                }
                            )
                            if (
                                fallback_source is not None
                                and fallback_input is not None
                                and getattr(source, "last_input_backend", None) == "window"
                            ):
                                slot = candidates[0][0]
                                confirmation = confirm_recall_with_adb_retry(
                                    source, runtime.count, expected, count_before,
                                    fallback_source, fallback_input,
                                    campaign_board_grid(frame.image).center(slot.row, slot.column),
                                    timeout_s=2, retry_timeout_s=5,
                                    should_stop=self.campaign_control.stop_event.is_set,
                                    on_read=on_read,
                                    on_retry=lambda: emit({
                                        "event": "campaign_recall_retry",
                                        "row": slot.row,  # noqa: B023 - synchronous callback
                                        "column": slot.column,  # noqa: B023 - synchronous callback
                                        "backend": "adb",
                                    }),
                                )
                            else:
                                confirmation = confirm_recall_count(
                                    source, runtime.count, expected, timeout_s=12,
                                    should_stop=self.campaign_control.stop_event.is_set,
                                    on_read=on_read,
                                )
                            if confirmation.stopped:
                                emit({"event": "stopped"})
                                return
                            after = confirmation.frame
                            count_after = confirmation.count
                            verified = confirmation.verified
                            readings = confirmation.readings
                        else:
                            after = source.latest()
                            count_after = (
                                runtime.count.read(after.image) if after is not None else None
                            )
                            verified = count_before is not None and count_after == count_before
                            readings = (count_after,)
                        if after is None or detector.detect(after.image) is None:
                            raise RuntimeError("Không đọc được màn Chiến dịch sau khi thu hồi")
                        if not verified and diagnosis_path is None:
                            diagnosis_path = runtime.save_diagnosis(
                                output, after.image, "count_mismatch", slots, recommended
                            )
                        screenshot = output / "recall_after.png"
                        output.mkdir(parents=True, exist_ok=True)
                        if not cv2.imwrite(str(screenshot), after.image):
                            raise OSError(f"Could not save screenshot: {screenshot}")
                        last_frame = after
                        arrange_ready = verified and count_after == target_count
                        known_inventory = (
                            set(verified_board.values())
                            if verified_board is not None
                            else {
                                slot.candidates[0].tatari.family.casefold()
                                for slot in slots
                                if slot.candidates
                                and (slot.row, slot.column)
                                not in {(selected.row, selected.column) for selected, _ in candidates}
                                and (
                                    memory_used
                                    or recall_slot_reason(slot, recommended) == "recommended"
                                )
                            }
                        )
                        inventory_ready = (
                            count_after is not None
                            and len(known_inventory) == count_after
                            and known_inventory <= recommended
                        )
                        if not inventory_ready:
                            recovered = infer_inventory_from_board_memory(
                                memory, slots, recommended, count_after
                            )
                            if recovered is not None:
                                known_inventory = recovered
                                inventory_ready = True
                        if not inventory_ready and verified:
                            recovered = infer_inventory_from_prior_board(
                                memory,
                                after.image,
                                runtime.board,
                                recommended,
                                {placement.tatari.name.casefold() for placement in lookup.positions},
                                count_after,
                            )
                            if recovered is not None:
                                known_inventory = recovered
                                inventory_ready = True
                        if (
                            not inventory_ready
                            and verified
                            and count_after is not None
                            and count_after < target_count
                        ):
                            partial_board = verified_partial_recommended_inventory(
                                after.image,
                                runtime.board,
                                recommended,
                                {placement.tatari.name.casefold() for placement in lookup.positions},
                                count_after,
                            )
                            if partial_board is not None:
                                known_inventory = set(partial_board.values())
                                inventory_ready = True
                        if needs_recall_diagnosis and not inventory_ready and diagnosis_path is None:
                            diagnosis_path = runtime.save_diagnosis(
                                output, frame.image, "no_confident_candidates", slots, recommended
                            )
                        emit(
                            {
                                "event": "campaign_recall",
                                "recalled": recalled,
                                "deployed_before": count_before,
                                "deployed_after": count_after,
                                "verified": verified,
                                "count_readings": readings,
                                "frame": str(screenshot),
                                "diagnosis": str(diagnosis_path) if diagnosis_path else None,
                                "scan_ms": scan_ms,
                                "capture_backend": scan_backend,
                            }
                        )
                        if (
                            verified
                            and count_after is not None
                            and count_after < target_count
                            and inventory_ready
                            and not self.campaign_control.stop_event.is_set()
                            and detector.deployment_bar_visible(after.image)
                        ):
                            card_cache = CampaignCardCache(output / "card_cache", serial)
                            for scan in range(2):
                                deployment = deploy_missing(
                                    after,
                                    lookup,
                                    slots,
                                    {(slot.row, slot.column) for slot, _ in candidates},
                                    source,
                                    controller,
                                    runtime.board,
                                    runtime.count,
                                    known_families=known_inventory,
                                    can_act=detector.deployment_bar_visible,
                                    should_stop=self.campaign_control.stop_event.is_set,
                                    on_progress=lambda message: emit(
                                        {"event": "campaign_deploy_progress", "message": message}
                                    ),
                                    card_cache=card_cache,
                                )
                                last_frame = deployment.frame
                                still_missing = {
                                    placement.tatari.family.casefold()
                                    for placement in lookup.positions
                                    if placement.tatari.name in deployment.missing
                                }
                                retrying = (
                                    deployment.reason == "not_found"
                                    and bool(still_missing)
                                    and scan == 0
                                    and not self.campaign_control.stop_event.is_set()
                                    and runtime.count.read(deployment.frame.image)
                                    == target_count - len(still_missing)
                                )
                                screenshot = output / (
                                    "deployment_after.png"
                                    if scan == 0 else "deployment_retry_after.png"
                                )
                                if not cv2.imwrite(str(screenshot), deployment.frame.image):
                                    raise OSError(f"Could not save screenshot: {screenshot}")
                                emit(
                                    {
                                        "event": "campaign_deploy",
                                        "deployed": deployment.deployed,
                                        "missing": deployment.missing,
                                        "reason": deployment.reason,
                                        "attempts": deployment.attempts,
                                        "frame": str(screenshot),
                                        "scan": scan + 1,
                                        "retrying": retrying,
                                    }
                                )
                                if not retrying:
                                    break
                                known_inventory = recommended - still_missing
                                after = deployment.frame
                                emit(
                                    {
                                        "event": "campaign_deploy_progress",
                                        "message": "Chưa tìm thấy "
                                        + ", ".join(deployment.missing)
                                        + "; đang quét lại thẻ một lượt",
                                    }
                                )
                            arrange_ready = (
                                deployment.reason in ("complete", "capacity")
                                and runtime.count.read(deployment.frame.image) == target_count
                            )
                        elif verified and count_after is not None and count_after < target_count:
                            if recalled:
                                emit({"event": "campaign_recall_progress", "count": count_after})
                                continue
                            emit({"event": "campaign_inventory_unverified"})
                        if arrange_ready and not self.campaign_control.stop_event.is_set():
                            emit({"event": "campaign_arrange_progress"})
                            arrangement = arrange_formation(
                                last_frame,
                                lookup,
                                source,
                                controller,
                                runtime.board,
                                runtime.count.read,
                                can_act=detector.deployment_bar_visible,
                                prior_board=memory,
                                should_stop=self.campaign_control.stop_event.is_set,
                            )
                            last_frame = arrangement.frame
                            screenshot = output / "arrangement_after.png"
                            if not cv2.imwrite(str(screenshot), arrangement.frame.image):
                                raise OSError(f"Could not save screenshot: {screenshot}")
                            diagnosis = (
                                runtime.save_diagnosis(
                                    output, arrangement.frame.image, arrangement.reason
                                )
                                if not arrangement.verified
                                else None
                            )
                            emit(
                                {
                                    "event": "campaign_arrange",
                                    "reason": arrangement.reason,
                                    "verified": arrangement.verified,
                                    "planned": len(arrangement.planned),
                                    "sent": len(arrangement.sent),
                                    "unresolved": arrangement.unresolved,
                                    "frame": str(screenshot),
                                    "diagnosis": str(diagnosis) if diagnosis else None,
                                }
                            )
                            if (
                                arrangement.verified
                                and not self.campaign_control.stop_event.is_set()
                            ):
                                save_board_memory(
                                    output,
                                    serial,
                                    f"{chapter}-{stage}",
                                    lookup,
                                    arrangement.frame.image,
                                )
                                emit({"event": "campaign_battle_progress"})
                                battle_stage = f"{chapter}-{stage}"
                                battle = start_auto_battle(
                                    source,
                                    controller,
                                    runtime.home.deployment_bar_visible,
                                )
                                battle_frame = output / "battle_after.png"
                                if not cv2.imwrite(str(battle_frame), battle.frame.image):
                                    raise OSError(f"Could not save screenshot: {battle_frame}")
                                emit(
                                    {
                                        "event": "campaign_battle",
                                        "started": battle.started,
                                        "frame": str(battle_frame),
                                    }
                                )
                                if battle.started:
                                    continue
                        return
                if self.campaign_control.stop_event.is_set():
                    emit({"event": "stopped"})
                else:
                    if last_frame is None:
                        raise RuntimeError("LDPlayer did not provide a screenshot")
                    screenshot = output / "unrecognized_home.png"
                    output.mkdir(parents=True, exist_ok=True)
                    if not cv2.imwrite(str(screenshot), last_frame.image):
                        raise OSError(f"Could not save screenshot: {screenshot}")
                    diagnosis = runtime.save_diagnosis(
                        output, last_frame.image, "home_unrecognized"
                    )
                    emit(
                        {
                            "event": "campaign_unrecognized",
                            "frame": str(screenshot),
                            "diagnosis": str(diagnosis),
                        }
                    )
            finally:
                source.stop()
        except Exception as error:  # noqa: BLE001 - surface worker failures in the GUI
            diagnosis = None
            if runtime is not None and last_frame is not None:
                try:
                    diagnosis = runtime.save_diagnosis(output, last_frame.image, str(error))
                except OSError:
                    pass
            emit(
                {
                    "event": "error",
                    "reason": str(error),
                    **({"diagnosis": str(diagnosis)} if diagnosis is not None else {}),
                }
            )
        finally:
            self.messages.put({"event": "worker_done"})

    def poll(self) -> None:
        try:
            while True:
                event = self.messages.get_nowait()
                kind = event["event"]
                match kind:
                    case "device":
                        self._active_status().set(f"{event['title']} · {event['serial']}")
                        self.append_log("LDPlayer", f"{event['title']} · ADB {event['serial']}")
                    case "campaign_runtime_ready":
                        self.append_log(
                            "Chiến dịch", "Đã nạp dữ liệu vào bộ nhớ", module="campaign"
                        )
                    case "campaign_runtime_error":
                        self.append_log("Chiến dịch", event["reason"], module="campaign")
                    case "ready":
                        resolution = event["resolution"].replace("x", " × ")
                        self._active_status().set(f"Đang chạy · {resolution} · 480 DPI")
                        self.append_log(
                            "Đã kết nối",
                            f"{resolution} · 480 DPI · timeout {event['timeout_ms']} ms",
                        )
                    case "capture_diagnostic":
                        detail_kind = event["kind"]
                        if detail_kind == "backend_changed":
                            self.append_log(
                                "Nguồn ảnh",
                                f"{event['previous'] or 'bắt đầu'} → {event['backend']} · "
                                f"{event['reason'] or 'đã chọn nguồn'} · frame {event['frame_index']} · "
                                f"{event['capture_ms']} ms",
                                module="fishing",
                            )
                        elif detail_kind in ("post_click_fresh", "post_click_stale"):
                            self.append_log(
                                "Ảnh sau click" if detail_kind == "post_click_fresh" else "Ảnh cũ",
                                f"{event['backend']} · frame {event['frame_index']} · "
                                f"sau click {event['post_click_ms']} ms · tuổi ảnh {event['age_ms']} ms",
                                module="fishing",
                            )
                        elif detail_kind == "session_error":
                            self.append_log(
                                "Ảnh lỗi", f"{event['reason']} · {event['trace']}", module="fishing"
                            )
                    case "campaign_game_home_entry":
                        self.campaign_status_var.set("Đang mở Chiến dịch")
                        self.append_log("Trang chính", "Đã bấm hai thanh kiếm", module="campaign")
                    case "campaign_home":
                        self.campaign_status_var.set("Đã nhận diện trang chủ Chiến dịch")
                        self.append_log(
                            "Trang chủ",
                            f"Khớp ảnh mẫu · score {event['score']:.3f}",
                            module="campaign",
                        )
                    case "campaign_stage_unknown":
                        self.campaign_status_var.set("Chưa đọc được mã màn Chiến dịch")
                        self.append_log("Mã màn", event["frame"], module="campaign")
                        self.append_log("Chẩn đoán", event["diagnosis"], module="campaign")
                    case "campaign_deployment_timeout":
                        self.campaign_status_var.set("Hết 1 phút chờ màn xếp đội")
                        self.append_log("Chờ đội hình", event["frame"], module="campaign")
                        self.append_log("Chẩn đoán", event["diagnosis"], module="campaign")
                    case "campaign_formation_missing":
                        code = f"{event['chapter']}-{event['stage']}"
                        self.campaign_status_var.set(f"Đã đọc màn {code}; chưa có đội hình đề xuất")
                        self.campaign_stage_var.set(f"Màn {code}: chưa có đội hình lưu sẵn")
                        self.campaign_source_var.set("")
                        self._render_campaign_board()
                        self.append_log(
                            "Đội hình",
                            f"Chưa có dữ liệu cho màn {code}"
                            + (f" · {'; '.join(event['errors'])}" if event["errors"] else ""),
                            module="campaign",
                        )
                        self.append_log("Chẩn đoán", event["diagnosis"], module="campaign")
                    case "campaign_formation":
                        code = f"{event['chapter']}-{event['stage']}"
                        self.campaign_status_var.set(f"Đã nạp đội hình đề xuất cho màn {code}")
                        self.campaign_stage_var.set(f"Màn {code} · {event['level']}")
                        self.campaign_source_var.set(f"Nguồn: {event['source_url']}")
                        self._render_campaign_board()
                        self.append_log(
                            "Đội hình", f"Màn {code} · {event['level']}", module="campaign"
                        )
                        for error in event["errors"]:
                            self.append_log("Nguồn lỗi", error, module="campaign")
                    case "campaign_manual_ready":
                        self._campaign_waiting_for_edit = True
                        self.campaign_start_button.configure(state="normal")
                        self.campaign_customize_button.configure(state="normal")
                        self.campaign_status_var.set(
                            "Chọn Tatari trên bảng rồi bấm Start để tiếp tục."
                        )
                    case "campaign_recall":
                        before = event["deployed_before"]
                        after = event["deployed_after"]
                        self.campaign_status_var.set(
                            f"Đã thu hồi {len(event['recalled'])} Tatari · {before} → {after}"
                            if event["verified"]
                            else "Đã click thu hồi; cần kiểm tra lại số lượng triển khai"
                        )
                        self.append_log(
                            "Thu hồi",
                            f"{', '.join(event['recalled']) or 'Không cần thu hồi'} · "
                            f"{before} → {after} · {'đã xác nhận' if event['verified'] else 'chưa xác nhận'}",
                            module="campaign",
                        )
                        if event.get("diagnosis"):
                            self.append_log("Chẩn đoán", event["diagnosis"], module="campaign")
                    case "campaign_count_progress":
                        self.append_log(
                            "Đếm lại",
                            f"{event['count']}/15 · cần {event['expected']}/15 · "
                            f"{event['elapsed_ms']} ms",
                            module="campaign",
                        )
                    case "campaign_deploy_progress":
                        self.campaign_status_var.set(event["message"])
                        self.append_log("Triển khai", event["message"], module="campaign")
                    case "campaign_deploy":
                        self.campaign_status_var.set(
                            f"Chưa tìm thấy {', '.join(event['missing'])}; đang quét lại thẻ"
                            if event.get("retrying")
                            else f"Dừng: chưa tìm thấy {', '.join(event['missing'])} "
                            f"sau {event.get('scan', 1)} lượt quét thẻ"
                            if event["reason"] == "not_found"
                            else f"Đã thêm {len(event['deployed'])} Tatari · "
                            f"còn thiếu {len(event['missing'])} · {event['reason']}"
                        )
                        self.append_log(
                            "Triển khai",
                            f"Đã thêm: {', '.join(event['deployed']) or 'không có'}; "
                            f"còn thiếu: {', '.join(event['missing']) or 'không có'} · "
                            f"{event['reason']} · lượt {event.get('scan', 1)}",
                            module="campaign",
                        )
                    case "campaign_arrange_progress":
                        self.campaign_status_var.set("Đang xếp đội hình bằng kéo thả...")
                    case "campaign_waiting_for_bar":
                        self.campaign_status_var.set(
                            "Chưa nhận diện được thanh số lượng Tatari trên màn game."
                        )
                        if not getattr(self, "_campaign_wait_notice_logged", False):
                            self.append_log(
                                "Chờ đội hình",
                                "Tool đang chờ nhận diện thanh số lượng Tatari trên LDPlayer",
                                module="campaign",
                            )
                            self._campaign_wait_notice_logged = True
                    case "campaign_boss_entry":
                        self.campaign_status_var.set("Đã mở Trùm; đang chờ thanh đội hình")
                    case "campaign_continue":
                        self.campaign_status_var.set("Đã bấm Tiếp Tục; đang chờ màn kế tiếp")
                    case "campaign_retry":
                        if event["reason"] == "retry":
                            self.campaign_status_var.set(
                                f"Ải {event['stage']} thua {event['losses']}/3 · đang thử lại"
                            )
                        else:
                            self.campaign_status_var.set(
                                f"Dừng ải {event['stage']} · {event['reason']}"
                            )
                        self.append_log(
                            "Thử lại",
                            f"Ải {event['stage']} · thua {event['losses']}/3 · {event['reason']}",
                            module="campaign",
                        )
                    case "campaign_arrange":
                        self.campaign_status_var.set(
                            f"Đã xếp đội hình: {event['sent']}/{event['planned']} lần kéo"
                            if event["verified"]
                            else f"Dừng xếp đội hình: {event['reason']}"
                        )
                        self.append_log(
                            "Xếp đội hình",
                            f"{event['sent']}/{event['planned']} lần kéo · {event['reason']}"
                            + (
                                f" · chưa xác nhận: {', '.join(event['unresolved'])}"
                                if event["unresolved"]
                                else ""
                            ),
                            module="campaign",
                        )
                        if event["diagnosis"]:
                            self.append_log("Chẩn đoán", event["diagnosis"], module="campaign")
                    case "campaign_battle_progress":
                        self.campaign_status_var.set("Đang mở Tự động chiến đấu để lưu đội hình...")
                    case "campaign_battle":
                        self.campaign_status_var.set(
                            "Đã mở Tự động chiến đấu và lưu đội hình"
                            if event["started"]
                            else "Chưa xác minh được Tự động chiến đấu"
                        )
                        self.append_log(
                            "Tự động chiến đấu",
                            f"{'Đã mở' if event['started'] else 'Chưa xác minh'} · {event['frame']}",
                            module="campaign",
                        )
                    case "campaign_inventory_unverified":
                        self.campaign_status_var.set(
                            "Chưa xác minh hết quân trên bàn; dừng trước khi thêm thẻ"
                        )
                    case "campaign_unrecognized":
                        self.campaign_status_var.set("Chưa nhận diện được trang chủ Chiến dịch")
                        self.append_log("Chưa khớp", event["frame"], module="campaign")
                        self.append_log("Chẩn đoán", event["diagnosis"], module="campaign")
                    case "click":
                        self.append_log("Click", f"{event['screen']} · score {event['score']:.3f}")
                        if getattr(self, "active_module", "artifact_adventure") == "fishing":
                            if event["screen"] == "init":
                                self.fishing_caught_this_round = False
                                self.fishing_round_completed = False
                                self.fishing_status_var.set("Đã thả câu · đang chờ kéo cần")
                            elif event["screen"] == "bite":
                                self.fishing_status_var.set("Đã kéo cần · đang căn mốc vàng")
                            elif event["screen"] == "timing":
                                self.fishing_timing_clicks += 1
                                self.fishing_status_var.set(
                                    f"Đã căn mốc vàng {self.fishing_timing_clicks} lần · đang chờ lượt tiếp"
                                )
                                self.append_log(
                                    "Căn mốc vàng",
                                    f"Mốc {event['marker']} · vàng {event['yellow']}",
                                    module="fishing",
                                )
                            elif event["screen"] == "result":
                                if not self.fishing_caught_this_round:
                                    self.fishing_success_count += 1
                                    self.fishing_caught_this_round = True
                                    self._update_fishing_counts()
                                self.fishing_status_var.set("Đã đóng kết quả · đang chờ trang chủ")
                            elif event["screen"] == "reward":
                                if not self.fishing_caught_this_round:
                                    self.fishing_success_count += 1
                                    self.fishing_caught_this_round = True
                                    self._update_fishing_counts()
                                self.fishing_status_var.set("Đã nhận thưởng · đang chờ trang chủ")
                    case "house_arrived":
                        self.cozy_status_var.set("Đã vào nhà · đang thu nhỏ")
                        self.append_log("Vào nhà", "Đã nhận diện nút Thích", module="cozy_farm")
                    case "zoom":
                        self.cozy_status_var.set(f"Đang thu nhỏ · lần {event['attempt']}")
                    case "pan":
                        self.cozy_status_var.set(f"Đang quét nhà · {event['direction']}")
                    case "growth_read":
                        value, threshold = event["percentage"], event["threshold"]
                        self.cozy_status_var.set(f"Tăng trưởng {value}% · ngưỡng {threshold}%")
                        self.append_log(
                            "Tăng trưởng", f"{value}% · ngưỡng {threshold}%", module="cozy_farm"
                        )
                    case "growth_rejected":
                        self.cozy_status_var.set("Dưới ngưỡng · đang tìm Tatari khác")
                    case "growth_duplicate":
                        self.cozy_status_var.set("Tatari đã xem · đang tìm con khác")
                    case "growth_panel_closed":
                        self.append_log("Tìm tiếp", "Đã đóng bảng Tatari", module="cozy_farm")
                    case "growth_support_clicked":
                        self.cozy_status_var.set("Đang xác nhận Hỗ Trợ")
                    case "growth_support_confirmed":
                        self.append_log("Hỗ Trợ", "Đã được hỗ trợ", module="cozy_farm")
                    case "house_scan_complete":
                        self.cozy_status_var.set("Đã quét nhà · đang rời nhà")
                    case "house_closed":
                        self.cozy_status_var.set("Đang quay lại danh sách hỗ trợ")
                    case "uid_advanced":
                        self.cozy_status_var.set(
                            f"Đang xử lý UID {event['index']}/{event['total']}: {event['uid']}"
                        )
                        self.append_log(
                            "UID tiếp theo",
                            f"{event['uid']} ({event['index']}/{event['total']})",
                            module="cozy_farm",
                        )
                    case "uid_list_complete":
                        self.cozy_status_var.set("Đã quét hết danh sách UID")
                    case "interrupt":
                        self.append_log("Ngoại lệ", event["name"])
                    case "pause":
                        self._active_status().set("Tạm dừng: " + event["reason"])
                        self.append_log(
                            "Tạm dừng",
                            f"{event['reason']} · {event['frame']}"
                            + (f" · trace {event['trace']}" if event.get("trace") else ""),
                        )
                    case "session_end":
                        if getattr(self, "active_module", "artifact_adventure") == "fishing":
                            if not self.fishing_round_completed:
                                if not self.fishing_caught_this_round:
                                    self.fishing_failed_count += 1
                                    self._update_fishing_counts()
                                self.fishing_round_completed = True
                            self.fishing_status_var.set("Đã hoàn tất lượt câu")
                            self.append_log(
                                "Hoàn tất", f"Lý do: {event.get('reason')}", module="fishing"
                            )
                            continue
                        if getattr(self, "active_module", "artifact_adventure") == "cozy_farm":
                            if event.get("reason") == "all_uids_processed":
                                self.cozy_status_var.set("Hoàn tất: đã xử lý hết UID")
                                self.append_log(
                                    "Hoàn tất", "Đã quay về danh sách Hỗ Trợ", module="cozy_farm"
                                )
                            elif event.get("reason") == "returned_to_start":
                                self.cozy_status_var.set("Chưa bấm Tìm kiếm: đã quay về trang chủ")
                                self.append_log("Dừng", "Màn hỗ trợ đóng trước khi bấm Tìm kiếm")
                            else:
                                self.cozy_status_var.set(f"CozyFarm dừng: {event.get('reason')}")
                                self.append_log("Dừng", f"Lý do: {event.get('reason')}")
                            continue
                        self.status_var.set("Hoàn tất session")
                        if getattr(self, "_pending_update", None) is not None:
                            self._active_control().stop_event.set()
                        detail = (
                            "Game đã quay về Bắt Đầu Phiêu Lưu"
                            if event.get("reason") == "returned_to_start"
                            else "Đã bấm Chấp Nhận và kết thúc session"
                        )
                        self.append_log("Hoàn tất", detail)
                    case "run_progress":
                        total = "∞" if event["total"] is None else str(event["total"])
                        self._active_status().set(f"Đã hoàn tất {event['completed']}/{total} lượt")
                        self.append_log("Tiến độ", f"{event['completed']}/{total} lượt")
                    case "interval":
                        self._active_status().set(
                            f"Nghỉ {event['interval_ms']} ms trước lượt tiếp theo"
                        )
                        self.append_log("Nghỉ", f"{event['interval_ms']} ms")
                    case "retry":
                        detail = (
                            f"Thử lại {event['attempt']}/{event['max']} sau {event['delay_ms']} ms"
                        )
                        self._active_status().set(detail)
                        self.append_log("Thử lại", f"{detail} · {event['reason']}")
                    case "retry_exhausted":
                        detail = f"Đã thử lại {event['attempts']} lần; dừng"
                        self._active_status().set(detail)
                        self.append_log("Hết lượt thử", f"{detail} · {event['reason']}")
                    case "stopped":
                        self._active_status().set("Đã dừng")
                        self.append_log("Đã dừng", "Không gửi thêm click")
                    case "error":
                        self._active_status().set("Lỗi: " + event["reason"])
                        self.append_log("Lỗi", event["reason"])
                        if event.get("diagnosis"):
                            self.append_log("Chẩn đoán", event["diagnosis"], module="campaign")
                    case "worker_done":
                        self._set_start_buttons(
                            "disabled" if getattr(self, "_update_blocked", False) else "normal"
                        )
                        self.stop_button.configure(state="disabled")
                        if hasattr(self, "cozy_stop_button"):
                            self.cozy_stop_button.configure(state="disabled")
                        if hasattr(self, "fishing_stop_button"):
                            self.fishing_stop_button.configure(state="disabled")
                        if hasattr(self, "campaign_stop_button"):
                            self.campaign_stop_button.configure(state="disabled")
                        if hasattr(self, "campaign_customize_button"):
                            self.campaign_customize_button.configure(state="normal")
                        self._campaign_waiting_for_edit = False
                        if self._clear_after_stop:
                            self._clear_after_stop = False
                            self._clear_logs_now()
                        self._apply_update()
                    case "update_checking":
                        self.update_button.configure(state="disabled", text="Đang kiểm tra...")
                    case "update_check_done":
                        if self.update_button.cget("text") == "Đang kiểm tra...":
                            self.update_button.configure(state="normal", text="Kiểm tra cập nhật")
                    case "update_available" | "update_mandatory":
                        self.update_button.configure(state="normal", text="Kiểm tra cập nhật")
                        manifest = event["manifest"]
                        notes = "\n".join(manifest.app.notes)
                        mandatory = kind == "update_mandatory"
                        if mandatory:
                            self._update_blocked = True
                            self._set_start_buttons("disabled")
                        else:
                            self._update_blocked = False
                            if self.worker is None or not self.worker.is_alive():
                                self._set_start_buttons("normal")
                        prompt = f"GameTool v{manifest.app.latest_version} đã có.\n{notes}\n\nCập nhật ngay?"
                        accepted = mandatory or messagebox.askyesno(
                            "Cập nhật GameTool", prompt, parent=self.root
                        )
                        if accepted:
                            if mandatory and self.worker is not None and self.worker.is_alive():
                                self.stop()
                            self._download_update("app")
                        else:
                            self.updates.dismissed.add(manifest.app.latest_version)
                    case "assets_available":
                        self.update_button.configure(state="normal", text="Kiểm tra cập nhật")
                        self._download_update("assets")
                    case "update_downloading":
                        self.update_button.configure(state="disabled")
                        self.cancel_update_button.configure(state="normal")
                        self.append_log("Cập nhật", f"Đang tải {event['kind']}")
                    case "update_progress":
                        self.update_progress.configure(value=100 * event["done"] / event["total"])
                    case "update_ready":
                        self.update_button.configure(state="normal")
                        self.cancel_update_button.configure(state="disabled")
                        self._pending_update = (event["kind"], event["path"])
                        self._apply_update()
                    case "update_current":
                        self.update_button.configure(state="normal", text="Kiểm tra cập nhật")
                        self._update_blocked = False
                        if self.worker is None or not self.worker.is_alive():
                            self._set_start_buttons("normal")
                        messagebox.showinfo(
                            "Cập nhật",
                            f"Bạn đang dùng bản mới nhất (v{event['version']})",
                            parent=self.root,
                        )
                    case "update_blocked":
                        self.update_button.configure(state="normal", text="Kiểm tra cập nhật")
                        self._update_blocked = True
                        self._active_control().stop_event.set()
                        self._set_start_buttons("disabled")
                        messagebox.showerror(
                            "GameTool tạm dừng", event["message"], parent=self.root
                        )
                    case "update_error":
                        self.update_button.configure(state="normal", text="Thử lại")
                        self.cancel_update_button.configure(state="disabled")
                        self.append_log("Cập nhật lỗi", event["message"])
                        messagebox.showerror("Cập nhật lỗi", event["message"], parent=self.root)
                    case "assets_applied":
                        self.append_log("Dữ liệu", f"Đã cập nhật v{event['version']}")
                    case "assets_rollback":
                        self.version_var.set(
                            f"GameTool v{__version__} · Dữ liệu v{event['version']}"
                        )
                        self.append_log(
                            "Dữ liệu lỗi", f"Đã quay về v{event['version']}: {event['message']}"
                        )
        except queue.Empty:
            pass
        self._apply_update()
        if not getattr(self, "_restarting", False):
            self._tick_cozy_schedule()
            self.root.after(100, self.poll)

    def close(self) -> None:
        self.control.stop_event.set()
        self.cozy_control.stop_event.set()
        self.fishing_control.stop_event.set()
        self.campaign_control.stop_event.set()
        self.root.destroy()


def main() -> None:
    (data_root() / "logs").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=data_root() / "logs" / "update.log", level=logging.INFO)
    state = JsonStateStore(data_root() / "state.json")
    if getattr(sys, "frozen", False):
        post_update_guard(state)
    root = tk.Tk()
    if sys.platform == "win32":
        cast(Any, root).iconbitmap(default=str(resource_root() / "assets" / "logo.ico"))
    style = ttk.Style(root)
    if root.tk.call("tk", "windowingsystem") == "win32" and "vista" in style.theme_names():
        style.theme_use("vista")
    GameToolWindow(root)
    root.after(500, lambda: confirm_update(state) if root.winfo_exists() else None)
    root.mainloop()


if __name__ == "__main__":
    main()
