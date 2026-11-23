from __future__ import annotations

import logging
import queue
import subprocess
import sys
import threading
import tkinter as tk
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any, Literal, cast

from gametool import __version__
from gametool.adapters import AdbClient, AdbFrameSource, AdbInput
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


class GameToolWindow:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("GameTool")
        self.root.geometry("800x580")
        self.root.minsize(800, 580)
        self.root.resizable(False, False)
        settings = load_settings(data_root() / "settings.json")
        self.control = DesktopControl(
            settings.click_timeout_ms,
            session_interval_ms=settings.session_interval_ms,
            run_count=settings.run_count,
            run_forever=settings.run_forever,
            retreat_at=settings.retreat_at,
        )
        self.cozy_control = DesktopControl()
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
        self.active_module: Literal["artifact_adventure", "cozy_farm", "fishing"] = (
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

        content = ttk.Frame(root, padding=16)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="GameTool", font=("Segoe UI", 16, "bold")).pack(anchor="w")
        self.standard_label = ttk.Label(content, text="LDPlayer · 1080 × 1920 · 480 DPI")
        self.standard_label.pack(anchor="w", pady=(0, 8))
        self.notebook = ttk.Notebook(content)
        adventure_tab = ttk.Frame(self.notebook, padding=8)
        cozy_tab = ttk.Frame(self.notebook, padding=8)
        fishing_tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(adventure_tab, text="Phiêu Lưu Cổ Vật")
        self.notebook.add(cozy_tab, text="CozyFarm")
        self.notebook.add(fishing_tab, text="Câu Cá")
        ttk.Label(adventure_tab, text="Tự động Phiêu Lưu Cổ Vật").pack(anchor="w", pady=(0, 10))

        options = ttk.LabelFrame(adventure_tab, text="Điều khiển", padding=10)
        options.pack(fill="x")
        self.start_button = ttk.Button(options, text="Start", command=self.start)
        self.start_button.grid(row=0, column=0, padx=(0, 8))
        self.stop_button = ttk.Button(options, text="Stop", command=self.stop, state="disabled")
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
        ttk.Label(adventure_tab, textvariable=self.status_var).pack(anchor="w", pady=(12, 8))

        log_frame = ttk.LabelFrame(adventure_tab, text="Log", padding=8)
        log_frame.pack(fill="both", expand=True)
        self.log = self._make_log(log_frame)

        ttk.Label(cozy_tab, text="Tìm UID → vào nhà → chọn Tatari đạt ngưỡng").pack(
            anchor="w", pady=(0, 10)
        )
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
        self.cozy_start_button = ttk.Button(cozy_options, text="Start", command=self.start_cozy)
        self.cozy_start_button.pack(side="left", padx=(0, 8))
        self.cozy_stop_button = ttk.Button(
            cozy_options, text="Stop", command=self.stop, state="disabled"
        )
        self.cozy_stop_button.pack(side="left")
        self.cozy_status_var = tk.StringVar(value="Sẵn sàng. Mở trang sự kiện CozyFarm.")
        ttk.Label(cozy_tab, textvariable=self.cozy_status_var).pack(anchor="w", pady=(12, 8))
        cozy_log_frame = ttk.LabelFrame(cozy_tab, text="Log", padding=8)
        cozy_log_frame.pack(fill="both", expand=True)
        self.cozy_log = self._make_log(cozy_log_frame)

        ttk.Label(fishing_tab, text="Mở trang chủ Cuộc Thi Câu Cá rồi bấm Start.").pack(
            anchor="w", pady=(0, 10)
        )
        fishing_options = ttk.LabelFrame(fishing_tab, text="Điều khiển", padding=10)
        fishing_options.pack(fill="x")
        self.fishing_start_button = ttk.Button(
            fishing_options, text="Start", command=self.start_fishing
        )
        self.fishing_start_button.pack(side="left", padx=(0, 8))
        self.fishing_stop_button = ttk.Button(
            fishing_options, text="Stop", command=self.stop, state="disabled"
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
        ttk.Label(fishing_tab, textvariable=self.fishing_status_var).pack(anchor="w", pady=(12, 8))
        fishing_log_frame = ttk.LabelFrame(fishing_tab, text="Log", padding=8)
        fishing_log_frame.pack(fill="both", expand=True)
        self.fishing_log = self._make_log(fishing_log_frame)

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

    @staticmethod
    def _make_log(parent: ttk.LabelFrame) -> ttk.Treeview:
        log = ttk.Treeview(parent, columns=("time", "event", "details"), show="headings", height=14)
        for key, title, width in (
            ("time", "Thời gian", 90),
            ("event", "Sự kiện", 145),
            ("details", "Chi tiết", 510),
        ):
            log.heading(key, text=title)
            log.column(key, width=width, anchor="w", stretch=key == "details")
        scroll = ttk.Scrollbar(parent, orient="vertical", command=log.yview)
        log.configure(yscrollcommand=scroll.set)
        log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        return log

    def append_log(
        self,
        event: str,
        details: str,
        module: Literal["artifact_adventure", "cozy_farm", "fishing"] | None = None,
    ) -> None:
        now = datetime.now().strftime("%H:%M:%S")
        selected = module or getattr(self, "active_module", "artifact_adventure")
        if selected == "cozy_farm":
            log = self.cozy_log
        elif selected == "fishing":
            log = self.fishing_log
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
        return self.control

    def _active_status(self) -> tk.StringVar:
        module = getattr(self, "active_module", "artifact_adventure")
        if module == "cozy_farm":
            return self.cozy_status_var
        if module == "fishing":
            return self.fishing_status_var
        return self.status_var

    def _update_fishing_counts(self) -> None:
        self.fishing_counts_var.set(
            f"Thành công: {self.fishing_success_count} · Thất bại: {self.fishing_failed_count}"
        )

    def open_log_directory(self) -> None:
        try:
            selected = self.notebook.index(self.notebook.select())  # type: ignore[no-untyped-call]
            output = data_root() / ("output", "cozy_farm/output", "fishing/output")[selected]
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

    def poll(self) -> None:
        try:
            while True:
                event = self.messages.get_nowait()
                kind = event["event"]
                if kind == "device":
                    self._active_status().set(f"{event['title']} · {event['serial']}")
                    self.append_log("LDPlayer", f"{event['title']} · ADB {event['serial']}")
                elif kind == "ready":
                    resolution = event["resolution"].replace("x", " × ")
                    self._active_status().set(f"Đang chạy · {resolution} · 480 DPI")
                    self.append_log(
                        "Đã kết nối", f"{resolution} · 480 DPI · timeout {event['timeout_ms']} ms"
                    )
                elif kind == "click":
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
                elif kind == "house_arrived":
                    self.cozy_status_var.set("Đã vào nhà · đang thu nhỏ")
                    self.append_log("Vào nhà", "Đã nhận diện nút Thích", module="cozy_farm")
                elif kind == "zoom":
                    self.cozy_status_var.set(f"Đang thu nhỏ · lần {event['attempt']}")
                elif kind == "pan":
                    self.cozy_status_var.set(f"Đang quét nhà · {event['direction']}")
                elif kind == "growth_read":
                    value, threshold = event["percentage"], event["threshold"]
                    self.cozy_status_var.set(f"Tăng trưởng {value}% · ngưỡng {threshold}%")
                    self.append_log(
                        "Tăng trưởng", f"{value}% · ngưỡng {threshold}%", module="cozy_farm"
                    )
                elif kind == "growth_rejected":
                    self.cozy_status_var.set("Dưới ngưỡng · đang tìm Tatari khác")
                elif kind == "growth_duplicate":
                    self.cozy_status_var.set("Tatari đã xem · đang tìm con khác")
                elif kind == "growth_panel_closed":
                    self.append_log("Tìm tiếp", "Đã đóng bảng Tatari", module="cozy_farm")
                elif kind == "growth_support_clicked":
                    self.cozy_status_var.set("Đang xác nhận Hỗ Trợ")
                elif kind == "growth_support_confirmed":
                    self.append_log("Hỗ Trợ", "Đã được hỗ trợ", module="cozy_farm")
                elif kind == "house_scan_complete":
                    self.cozy_status_var.set("Đã quét nhà · đang rời nhà")
                elif kind == "house_closed":
                    self.cozy_status_var.set("Đang quay lại danh sách hỗ trợ")
                elif kind == "uid_advanced":
                    self.cozy_status_var.set(
                        f"Đang xử lý UID {event['index']}/{event['total']}: {event['uid']}"
                    )
                    self.append_log(
                        "UID tiếp theo",
                        f"{event['uid']} ({event['index']}/{event['total']})",
                        module="cozy_farm",
                    )
                elif kind == "uid_list_complete":
                    self.cozy_status_var.set("Đã quét hết danh sách UID")
                elif kind == "interrupt":
                    self.append_log("Ngoại lệ", event["name"])
                elif kind == "pause":
                    self._active_status().set("Tạm dừng: " + event["reason"])
                    self.append_log("Tạm dừng", f"{event['reason']} · {event['frame']}")
                elif kind == "session_end":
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
                elif kind == "run_progress":
                    total = "∞" if event["total"] is None else str(event["total"])
                    self._active_status().set(f"Đã hoàn tất {event['completed']}/{total} lượt")
                    self.append_log("Tiến độ", f"{event['completed']}/{total} lượt")
                elif kind == "interval":
                    self._active_status().set(
                        f"Nghỉ {event['interval_ms']} ms trước lượt tiếp theo"
                    )
                    self.append_log("Nghỉ", f"{event['interval_ms']} ms")
                elif kind == "retry":
                    detail = f"Thử lại {event['attempt']}/{event['max']} sau {event['delay_ms']} ms"
                    self._active_status().set(detail)
                    self.append_log("Thử lại", f"{detail} · {event['reason']}")
                elif kind == "retry_exhausted":
                    detail = f"Đã thử lại {event['attempts']} lần; dừng"
                    self._active_status().set(detail)
                    self.append_log("Hết lượt thử", f"{detail} · {event['reason']}")
                elif kind == "stopped":
                    self._active_status().set("Đã dừng")
                    self.append_log("Đã dừng", "Không gửi thêm click")
                elif kind == "error":
                    self._active_status().set("Lỗi: " + event["reason"])
                    self.append_log("Lỗi", event["reason"])
                elif kind == "worker_done":
                    self._set_start_buttons(
                        "disabled" if getattr(self, "_update_blocked", False) else "normal"
                    )
                    self.stop_button.configure(state="disabled")
                    if hasattr(self, "cozy_stop_button"):
                        self.cozy_stop_button.configure(state="disabled")
                    if hasattr(self, "fishing_stop_button"):
                        self.fishing_stop_button.configure(state="disabled")
                    if self._clear_after_stop:
                        self._clear_after_stop = False
                        self._clear_logs_now()
                    self._apply_update()
                elif kind == "update_checking":
                    self.update_button.configure(state="disabled", text="Đang kiểm tra...")
                elif kind == "update_check_done":
                    if self.update_button.cget("text") == "Đang kiểm tra...":
                        self.update_button.configure(state="normal", text="Kiểm tra cập nhật")
                elif kind in ("update_available", "update_mandatory"):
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
                    prompt = (
                        f"GameTool v{manifest.app.latest_version} đã có.\n{notes}\n\nCập nhật ngay?"
                    )
                    accepted = mandatory or messagebox.askyesno(
                        "Cập nhật GameTool", prompt, parent=self.root
                    )
                    if accepted:
                        if mandatory and self.worker is not None and self.worker.is_alive():
                            self.stop()
                        self._download_update("app")
                    else:
                        self.updates.dismissed.add(manifest.app.latest_version)
                elif kind == "assets_available":
                    self.update_button.configure(state="normal", text="Kiểm tra cập nhật")
                    self._download_update("assets")
                elif kind == "update_downloading":
                    self.update_button.configure(state="disabled")
                    self.cancel_update_button.configure(state="normal")
                    self.append_log("Cập nhật", f"Đang tải {event['kind']}")
                elif kind == "update_progress":
                    self.update_progress.configure(value=100 * event["done"] / event["total"])
                elif kind == "update_ready":
                    self.update_button.configure(state="normal")
                    self.cancel_update_button.configure(state="disabled")
                    self._pending_update = (event["kind"], event["path"])
                    self._apply_update()
                elif kind == "update_current":
                    self.update_button.configure(state="normal", text="Kiểm tra cập nhật")
                    self._update_blocked = False
                    if self.worker is None or not self.worker.is_alive():
                        self._set_start_buttons("normal")
                    messagebox.showinfo(
                        "Cập nhật",
                        f"Bạn đang dùng bản mới nhất (v{event['version']})",
                        parent=self.root,
                    )
                elif kind == "update_blocked":
                    self.update_button.configure(state="normal", text="Kiểm tra cập nhật")
                    self._update_blocked = True
                    self._active_control().stop_event.set()
                    self._set_start_buttons("disabled")
                    messagebox.showerror("GameTool tạm dừng", event["message"], parent=self.root)
                elif kind == "update_error":
                    self.update_button.configure(state="normal", text="Thử lại")
                    self.cancel_update_button.configure(state="disabled")
                    self.append_log("Cập nhật lỗi", event["message"])
                    messagebox.showerror("Cập nhật lỗi", event["message"], parent=self.root)
                elif kind == "assets_applied":
                    self.append_log("Dữ liệu", f"Đã cập nhật v{event['version']}")
                elif kind == "assets_rollback":
                    self.version_var.set(f"GameTool v{__version__} · Dữ liệu v{event['version']}")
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
