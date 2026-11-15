from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk
from typing import Any, cast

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
                flow = load_flow(base / "config/artifact_adventure.yaml", base / "assets")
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
                    base / "assets",
                    GatedInput(
                        StopAwareInput(AdbInput(adb, source), self.control.stop_event), gate
                    ),
                    clock,
                )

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
                    self.start_button.configure(state="normal")
                    self.stop_button.configure(state="disabled")
                    if self._clear_after_stop:
                        self._clear_after_stop = False
                        self._clear_logs_now()
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def close(self) -> None:
        self.control.stop_event.set()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    if sys.platform == "win32":
        cast(Any, root).iconbitmap(default=str(resource_root() / "assets" / "logo.ico"))
    style = ttk.Style(root)
    if root.tk.call("tk", "windowingsystem") == "win32" and "vista" in style.theme_names():
        style.theme_use("vista")
    GameToolWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
