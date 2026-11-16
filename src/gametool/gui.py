from __future__ import annotations

import logging
import queue
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any, cast

from gametool import __version__
from gametool.adapters import AdbClient, AdbFrameSource, AdbInput
from gametool.config import compile_flow, load_flow
from gametool.desktop import (
    DesktopControl,
    StopAwareInput,
    clear_output,
    data_root,
    discover_ldplayer,
    load_settings,
    resource_root,
    run_repeated_sessions,
    run_session,
    save_settings,
    wait_for_start,
)
from gametool.engine import ClickGate, GatedInput, RealClock, Runner
from gametool.updater import AssetsInstaller, JsonStateStore
from gametool.updater.http import fetch_manifest
from gametool.updater.service import UpdateService
from gametool.updater.trusted_keys import PUBLIC_KEYS
from gametool.updater.windows_exe import WindowsExeInstaller, confirm_update, post_update_guard


class GameToolWindow:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("GameTool - Phiêu Lưu Cổ Vật")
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
        ttk.Label(
            content, text="Tự động Phiêu Lưu Cổ Vật trên LDPlayer · yêu cầu 1080 × 1920 · 480 DPI"
        ).pack(anchor="w", pady=(2, 14))

        options = ttk.LabelFrame(content, text="Điều khiển", padding=10)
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
        ttk.Label(content, textvariable=self.status_var).pack(anchor="w", pady=(12, 8))
        update_row = ttk.Frame(content)
        update_row.pack(fill="x", pady=(0, 8))
        self.version_var = tk.StringVar(
            value=f"GameTool v{__version__} · Dữ liệu v{self.assets_installer.current_version()}"
        )
        ttk.Label(update_row, textvariable=self.version_var).pack(side="left")
        self.update_button = ttk.Button(
            update_row, text="Kiểm tra cập nhật", command=self.check_updates
        )
        self.update_button.pack(side="right")
        self.cancel_update_button = ttk.Button(
            update_row, text="Hủy tải", command=self.updates.cancel.set, state="disabled"
        )
        self.cancel_update_button.pack(side="right", padx=(0, 8))
        self.update_progress = ttk.Progressbar(content, mode="determinate", maximum=100)
        self.update_progress.pack(fill="x")

        log_frame = ttk.LabelFrame(content, text="Log", padding=8)
        log_frame.pack(fill="both", expand=True)
        self.log = ttk.Treeview(
            log_frame, columns=("time", "event", "details"), show="headings", height=14
        )
        for key, title, width in (
            ("time", "Thời gian", 90),
            ("event", "Sự kiện", 145),
            ("details", "Chi tiết", 510),
        ):
            self.log.heading(key, text=title)
            self.log.column(key, width=width, anchor="w", stretch=key == "details")
        scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll)
        if PUBLIC_KEYS:
            self.root.after(0, lambda: self.check_updates(manual=False))

    def append_log(self, event: str, details: str) -> None:
        now = datetime.now().strftime("%H:%M:%S")
        item = self.log.insert("", "end", values=(now, event, details))
        self.log.see(item)

    def _toggle_run_count(self) -> None:
        self.run_count_entry.configure(state="disabled" if self.forever_var.get() else "normal")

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
        )
        return True

    def start(self) -> None:
        if getattr(self, "_update_blocked", False):
            return
        if self.worker is not None and self.worker.is_alive():
            return
        if not self.apply():
            return
        self.control.stop_event.clear()
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status_var.set("Đang tìm LDPlayer...")
        self.append_log("Start", "Đang tìm LDPlayer và kiểm tra độ phân giải, DPI")
        self.worker = threading.Thread(target=self.run_worker, name="GameToolWorker", daemon=True)
        self.worker.start()

    def stop(self) -> None:
        self.control.stop_event.set()
        self.stop_button.configure(state="disabled")
        self.status_var.set("Đang dừng...")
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
        if self.worker is not None and self.worker.is_alive():
            self._clear_after_stop = True
            if not self.control.stop_event.is_set():
                self.stop()
            self.status_var.set("Đang dừng để xóa log và ảnh chụp...")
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

    def run_worker(self) -> None:
        try:
            adb_path, serial, title = discover_ldplayer()
            self.messages.put({"event": "device", "title": title, "serial": serial})
            adb = AdbClient(str(adb_path), serial)
            density = adb.display_density()
            source = AdbFrameSource(adb)

            def make_runner() -> Runner:
                base = resource_root()
                current = self.assets_installer.current_paths()

                def build(flow_path: Path, template_root: Path) -> Runner:
                    flow = load_flow(flow_path, template_root)
                    clock = RealClock()
                    gate = ClickGate(
                        clock,
                        flow.safety.min_click_interval_ms / 1000,
                        (
                            flow.safety.click_jitter_ms[0] / 1000,
                            flow.safety.click_jitter_ms[1] / 1000,
                        ),
                    )
                    return compile_flow(
                        flow,
                        template_root,
                        GatedInput(
                            StopAwareInput(AdbInput(adb, source), self.control.stop_event), gate
                        ),
                        clock,
                    )

                flow_path, template_root = current or (
                    base / "config/artifact_adventure.yaml",
                    base / "assets",
                )
                try:
                    return build(flow_path, template_root)
                except Exception as error:
                    if current is None:
                        raise
                    previous = self.assets_installer.rollback_previous()
                    self.update_state.update(assets_version=previous)
                    self.messages.put(
                        {"event": "assets_rollback", "message": str(error), "version": previous}
                    )
                    flow_path, template_root = self.assets_installer.current_paths() or (
                        base / "config/artifact_adventure.yaml",
                        base / "assets",
                    )
                    return build(flow_path, template_root)

            run_repeated_sessions(
                lambda: run_session(
                    source,
                    make_runner,
                    self.control,
                    self.messages.put,
                    data_root() / "output",
                    density,
                ),
                lambda: wait_for_start(source, make_runner, self.control),
                self.control,
                self.messages.put,
            )
        except Exception as error:  # noqa: BLE001 - surface worker failures in the GUI
            self.messages.put({"event": "error", "reason": str(error)})
        finally:
            self.messages.put({"event": "worker_done"})

    def poll(self) -> None:
        try:
            while True:
                event = self.messages.get_nowait()
                kind = event["event"]
                if kind == "device":
                    self.status_var.set(f"{event['title']} · {event['serial']}")
                    self.append_log("LDPlayer", f"{event['title']} · ADB {event['serial']}")
                elif kind == "ready":
                    self.status_var.set("Đang chạy · 1080 × 1920 · 480 DPI")
                    self.append_log(
                        "Đã kết nối", f"1080 × 1920 · 480 DPI · timeout {event['timeout_ms']} ms"
                    )
                elif kind == "click":
                    self.append_log("Click", f"{event['screen']} · score {event['score']:.3f}")
                elif kind == "interrupt":
                    self.append_log("Ngoại lệ", event["name"])
                elif kind == "pause":
                    self.status_var.set("Tạm dừng: " + event["reason"])
                    self.append_log("Tạm dừng", f"{event['reason']} · {event['frame']}")
                elif kind == "session_end":
                    self.status_var.set("Hoàn tất session")
                    if getattr(self, "_pending_update", None) is not None:
                        self.control.stop_event.set()
                    detail = (
                        "Game đã quay về Bắt Đầu Phiêu Lưu"
                        if event.get("reason") == "returned_to_start"
                        else "Đã bấm Chấp Nhận và kết thúc session"
                    )
                    self.append_log("Hoàn tất", detail)
                elif kind == "run_progress":
                    total = "∞" if event["total"] is None else str(event["total"])
                    self.status_var.set(f"Đã hoàn tất {event['completed']}/{total} lượt")
                    self.append_log("Tiến độ", f"{event['completed']}/{total} lượt")
                elif kind == "interval":
                    self.status_var.set(f"Nghỉ {event['interval_ms']} ms trước lượt tiếp theo")
                    self.append_log("Nghỉ", f"{event['interval_ms']} ms")
                elif kind == "retry":
                    detail = f"Thử lại {event['attempt']}/{event['max']} sau {event['delay_ms']} ms"
                    self.status_var.set(detail)
                    self.append_log("Thử lại", f"{detail} · {event['reason']}")
                elif kind == "retry_exhausted":
                    detail = f"Đã thử lại {event['attempts']} lần; dừng"
                    self.status_var.set(detail)
                    self.append_log("Hết lượt thử", f"{detail} · {event['reason']}")
                elif kind == "stopped":
                    self.status_var.set("Đã dừng")
                    self.append_log("Đã dừng", "Không gửi thêm click")
                elif kind == "error":
                    self.status_var.set("Lỗi: " + event["reason"])
                    self.append_log("Lỗi", event["reason"])
                elif kind == "worker_done":
                    self.start_button.configure(
                        state="disabled" if getattr(self, "_update_blocked", False) else "normal"
                    )
                    self.stop_button.configure(state="disabled")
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
                        self.start_button.configure(state="disabled")
                    else:
                        self._update_blocked = False
                        if self.worker is None or not self.worker.is_alive():
                            self.start_button.configure(state="normal")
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
                        self.start_button.configure(state="normal")
                    messagebox.showinfo(
                        "Cập nhật",
                        f"Bạn đang dùng bản mới nhất (v{event['version']})",
                        parent=self.root,
                    )
                elif kind == "update_blocked":
                    self.update_button.configure(state="normal", text="Kiểm tra cập nhật")
                    self._update_blocked = True
                    self.control.stop_event.set()
                    self.start_button.configure(state="disabled")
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
            self.root.after(100, self.poll)

    def close(self) -> None:
        self.control.stop_event.set()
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
