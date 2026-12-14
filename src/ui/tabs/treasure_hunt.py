from __future__ import annotations

import sys
import tkinter as tk
from concurrent.futures import Future, ThreadPoolExecutor
from queue import Empty, SimpleQueue
from threading import Event, Thread
from tkinter import ttk

from gametool.features.treasure_hunt.session import open_source, track
from gametool.features.treasure_hunt.solver import Result, solve
from gametool.features.treasure_hunt.stages import STAGES


def build(tab: ttk.Frame) -> None:
    controls = ttk.Frame(tab)
    controls.pack(fill="x")
    ttk.Label(controls, text="Màn (thủ công)").pack(side="left")
    stage_picker = ttk.Combobox(
        controls,
        values=[str(i) for i in range(1, len(STAGES) + 1)],
        state="readonly",
        width=4,
    )
    stage_picker.pack(side="left", padx=(4, 12))
    stage_picker.current(0)
    ttk.Label(controls, text="Bộ vật phẩm").pack(side="left")
    set_picker = ttk.Combobox(controls, state="readonly", width=4)
    set_picker.pack(side="left", padx=4)
    summary = ttk.Label(tab)
    summary.pack(anchor="w", pady=(8, 4))
    items = ttk.Frame(tab)
    items.pack(anchor="w")
    board = tk.Canvas(tab, background="#143835", highlightthickness=0)
    board.pack(anchor="w", pady=8)
    status = ttk.Label(tab, text="Mở bảng đào trên LDPlayer rồi bấm Bắt đầu.")
    status.pack(anchor="w")
    ttk.Label(tab, text="★ Nên đào    ◆ Có vật phẩm    × Đã mở, trống").pack(anchor="w", pady=4)

    events: SimpleQueue[tuple[str, ...] | str | None] = SimpleQueue()
    stop = Event()
    cancel = Event()
    capture: Thread | None = None
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="treasure-solver")
    job: Future[Result] | None = None
    cells: tuple[str, ...] | None = None
    poll_id: str | None = None
    active = False

    def draw(result: Result | None = None) -> None:
        size = STAGES[stage_picker.current()].size
        tile = 43
        inset = 14
        extent = size * tile + 2 * inset
        board.configure(width=extent, height=extent)
        board.delete("all")
        board.create_rectangle(4, 4, extent - 5, extent - 5, outline="#669187", width=1)
        board.create_rectangle(8, 8, extent - 9, extent - 9, outline="#28514b", width=1)
        probabilities = result.probabilities if result is not None and result.total else ()
        best = max(
            (
                p
                for i, p in enumerate(probabilities)
                if cells is not None and cells[i] == "unknown" and 0 < p < 1
            ),
            default=0,
        )
        for index in range(size**2):
            row, col = divmod(index, size)
            x, y = inset + col * tile, inset + row * tile
            state = cells[index] if cells is not None else "unknown"
            probability = probabilities[index] if probabilities else None
            fill, edge, ink, label = "#24534e", "#44726a", "#ddf2d9", ""
            if state == "empty":
                fill, edge, ink, label = "#1b302d", "#2c4843", "#9db5aa", "×"
            elif state == "hit":
                fill, edge, ink, label = "#855f2c", "#c09754", "#fff1cb", "◆"
            elif probability is not None:
                palette = ("#295754", "#32675b", "#397762", "#448972", "#539a7c")
                fill = palette[min(4, int(probability / (best or 1) * 4))]
                label = "99%+" if 0.995 <= probability < 1 else f"{probability:.0%}"
                if probability == 1:
                    fill, edge, ink = "#a47538", "#e8bb69", "#fff4d5"
                elif probability == best and best > 0:
                    fill, edge, ink, label = "#c8ed9d", "#efffd6", "#1d4029", f"★ {label}"
            board.create_rectangle(
                x + 3,
                y + 4,
                x + tile - 1,
                y + tile,
                fill="#0c2926",
                outline="",
            )
            board.create_rectangle(
                x + 2,
                y + 1,
                x + tile - 2,
                y + tile - 3,
                fill=fill,
                outline=edge,
            )
            board.create_line(x + 6, y + 5, x + tile - 6, y + 5, fill=edge)
            board.create_text(
                x + tile / 2,
                y + tile / 2,
                text=label,
                fill=ink,
                font=("TkDefaultFont", 10, "bold"),
            )

    def show_set(_event: tk.Event[ttk.Combobox] | None = None) -> None:
        stage = STAGES[stage_picker.current()]
        summary.configure(text=f"Bảng {stage.size} × {stage.size} · {stage.cost} cuốc mỗi ô")
        for widget in items.winfo_children():
            widget.destroy()
        for width, height, count in stage.sets[set_picker.current()]:
            icon = tk.Canvas(
                items,
                width=12 * height + 2,
                height=12 * width + 2,
                background="#143835",
                highlightthickness=0,
            )
            icon.create_rectangle(
                2,
                2,
                12 * height - 1,
                12 * width - 1,
                fill="#c9a26a",
                outline="#f0d39c",
            )
            for y in range(width):
                for x in range(height):
                    icon.create_oval(
                        x * 12 + 5, y * 12 + 5, x * 12 + 8, y * 12 + 8, fill="#785839", outline=""
                    )
            icon.pack(side="left")
            ttk.Label(items, text=f"{width}×{height} · {count} món").pack(
                side="left",
                padx=(4, 12),
            )
        draw()

    def show_stage(_event: tk.Event[ttk.Combobox] | None = None) -> None:
        stage = STAGES[stage_picker.current()]
        set_picker.configure(values=[str(i) for i in range(1, len(stage.sets) + 1)])
        set_picker.current(0)
        show_set()

    def finish(message: str) -> None:
        nonlocal active, cells, job
        active = False
        stop.set()
        cancel.set()
        cells = None
        job = None
        toggle.configure(text="Bắt đầu")
        stage_picker.configure(state="readonly")
        set_picker.configure(state="readonly")
        status.configure(text=message)
        draw()

    def poll() -> None:
        nonlocal cells, job, cancel, poll_id
        poll_id = None
        if not active:
            return
        latest = cells
        try:
            while True:
                event = events.get_nowait()
                if isinstance(event, str):
                    finish(event)
                    return
                latest = event
        except Empty:
            pass
        if latest != cells:
            cancel.set()
            cancel = Event()
            cells = latest
            draw()
            if cells is None:
                job = None
                status.configure(text="Đang tìm lại bảng đào…")
            else:
                stage = STAGES[stage_picker.current()]
                job = executor.submit(
                    solve,
                    stage.size,
                    stage.sets[set_picker.current()],
                    cells,
                    cancel=cancel,
                )
                status.configure(text="Đang tính tỷ lệ…")
        if job is not None and job.done():
            try:
                result = job.result()
            except Exception as error:  # noqa: BLE001 - report background solver failures in the tab
                finish(f"Lỗi tính tỷ lệ: {error}")
                return
            job = None
            draw(result)
            status.configure(
                text=(
                    f"Đang theo dõi · {cells.count('empty') + cells.count('hit')} ô đã mở"
                    if result.total and cells is not None
                    else "Bảng chưa khớp bộ vật phẩm đã chọn."
                )
            )
        poll_id = tab.after(40, poll)

    def toggle_tracking() -> None:
        nonlocal capture, stop, events, active, poll_id
        if active:
            if poll_id is not None:
                tab.after_cancel(poll_id)
                poll_id = None
            finish("Đã dừng theo dõi.")
            return
        if sys.platform != "win32":
            status.configure(text="Theo dõi WGC cần Windows và LDPlayer.")
            return
        if capture is not None and capture.is_alive():
            status.configure(text="Đang đóng phiên ghi hình trước…")
            return
        stage = STAGES[stage_picker.current()]
        events = SimpleQueue()
        stop = Event()
        active = True
        stage_picker.configure(state="disabled")
        set_picker.configure(state="disabled")
        toggle.configure(text="Dừng")
        status.configure(text="Đang tìm bảng đào trên LDPlayer…")

        def capture_board() -> None:
            try:
                track(open_source(), stage.size, stop, events.put)
            except Exception as error:  # noqa: BLE001 - report capture failures in the tab
                events.put(f"Lỗi theo dõi: {error}")

        capture = Thread(target=capture_board, name="treasure-capture", daemon=True)
        capture.start()
        poll_id = tab.after(40, poll)

    def destroy(event: tk.Event[ttk.Frame]) -> None:
        if event.widget is tab:
            stop.set()
            cancel.set()
            if poll_id is not None:
                tab.after_cancel(poll_id)
            executor.shutdown(wait=False, cancel_futures=True)

    toggle = ttk.Button(controls, text="Bắt đầu", command=toggle_tracking)
    toggle.pack(side="left", padx=(8, 0))
    stage_picker.bind("<<ComboboxSelected>>", show_stage)
    set_picker.bind("<<ComboboxSelected>>", show_set)
    tab.bind("<Destroy>", destroy, add="+")
    show_stage()
