# -*- coding: utf-8 -*-
"""期末周打卡 —— a small local study log window.

Launch with pythonw.exe for a window with no console. All data stays local.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import ctypes
import re
import tkinter as tk
import traceback
from ctypes import wintypes
from datetime import date, datetime, timedelta
from tkinter import font as tkfont
from tkinter import messagebox, ttk
from typing import Any

from render import write_period_html
from storage import (
    COLORS,
    DEFAULT_COLOR,
    MAX_DESCRIPTION_LENGTH,
    MAX_NAME_LENGTH,
    MAX_PERIOD_DAYS,
    PROGRAM_DIR,
    DataError,
    create_period,
    find_period,
    format_hours,
    load_data,
    next_period_name,
    parse_iso_date,
    parse_marker_text,
    save_data,
    upsert_record,
    validate_period_fields,
    validate_record_date,
)

APP_TITLE = "期末周打卡"
APP_ID = "FinalWeekCheckin.Local.2026"
MUTEX_NAME = "Local\\FinalWeekCheckin_7f3c1a2b9d"
ICON_PATH = PROGRAM_DIR / "assets" / "app.ico"
ERROR_LOG = PROGRAM_DIR / "data" / "error.log"

BG = "#f4f1ea"
CARD = "#fffdf9"
INK = "#26302b"
MUTED = "#7c827c"
FAINT = "#a4a8a1"
BORDER = "#ded9ce"
ACCENT = "#2f5d46"
ACCENT_ACTIVE = "#254b39"
OK = "#3e7a58"
PENDING = "#b48232"
ERROR = "#b94a3e"
NEUTRAL = "#858b84"

_TIME_TYPING_RE = re.compile(r"^(?:\d{0,2}(?:\.\d?)?|\.\d?)$")

_MUTEX_HANDLE: Any = None


def _enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


def _acquire_single_instance() -> bool:
    """Prevent two windows from overwriting each other's JSON data."""
    global _MUTEX_HANDLE
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [
            ctypes.c_void_p,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        ]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        if not handle:
            return True
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return False
        _MUTEX_HANDLE = handle
        return True
    except Exception:
        return True


def _native_message(title: str, message: str, style: int = 0x40) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, message, title, style)
    except Exception:
        pass


def _pick_font(root: tk.Misc) -> str:
    try:
        available = set(tkfont.families(root))
    except tk.TclError:
        available = set()
    for family in (
        "Microsoft YaHei UI",
        "Microsoft YaHei",
        "PingFang SC",
        "Noto Sans CJK SC",
        "Microsoft JhengHei UI",
    ):
        if family in available:
            return family
    return "TkDefaultFont"


def _validate_time_typing(proposed: str) -> bool:
    if proposed == "":
        return True
    if not _TIME_TYPING_RE.fullmatch(proposed):
        return False
    try:
        return 0 <= float(proposed) <= 10
    except ValueError:
        return proposed in (".",)


class NewPeriodDialog(tk.Toplevel):
    def __init__(
        self,
        parent: tk.Tk,
        default_name: str,
        existing_names: set[str],
        font_family: str,
        scale: float,
    ) -> None:
        super().__init__(parent)
        self.parent = parent
        self.result: tuple[str, str, str, str, str] | None = None
        self._existing_names = existing_names
        self._u = lambda value: max(1, int(round(value * scale)))

        self.title("新建记录周期")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self._cancel)

        try:
            if ICON_PATH.exists():
                self.iconbitmap(default=str(ICON_PATH))
        except tk.TclError:
            pass

        today = date.today()
        default_end = today + timedelta(days=29)

        self.name_var = tk.StringVar(value=default_name)
        self.start_var = tk.StringVar(value=today.isoformat())
        self.end_var = tk.StringVar(value=default_end.isoformat())
        self.exam_var = tk.StringVar(value=default_end.isoformat())

        outer = tk.Frame(self, bg=BG, padx=self._u(18), pady=self._u(16))
        outer.pack(fill="both", expand=True)

        heading = tk.Label(
            outer,
            text="新建记录周期",
            bg=BG,
            fg=INK,
            font=(font_family, 14, "bold"),
            anchor="w",
        )
        heading.pack(fill="x")

        sub = tk.Label(
            outer,
            text="每个周期会生成一个可独立分享的 HTML 月历。",
            bg=BG,
            fg=MUTED,
            font=(font_family, 9),
            anchor="w",
        )
        sub.pack(fill="x", pady=(self._u(3), self._u(12)))

        card = tk.Frame(
            outer,
            bg=CARD,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        card.pack(fill="both", expand=True)
        form = tk.Frame(card, bg=CARD, padx=self._u(16), pady=self._u(14))
        form.pack(fill="both", expand=True)
        form.columnconfigure(1, weight=1)

        self._entries: list[ttk.Entry] = []
        rows = (
            ("周期名称", self.name_var, "例如：期末记录1"),
            ("起始日期", self.start_var, "YYYY-MM-DD"),
            ("结束日期", self.end_var, "YYYY-MM-DD"),
            ("考试日期", self.exam_var, "YYYY-MM-DD"),
        )
        for row, (label, variable, hint) in enumerate(rows):
            tk.Label(
                form,
                text=label,
                bg=CARD,
                fg=INK,
                font=(font_family, 10),
                anchor="w",
                width=9,
            ).grid(row=row, column=0, sticky="w", pady=(0, self._u(9)))
            entry = ttk.Entry(
                form,
                textvariable=variable,
                width=20,
                style="Field.TEntry",
                font=(font_family, 10),
            )
            entry.grid(
                row=row,
                column=1,
                sticky="ew",
                pady=(0, self._u(9)),
            )
            self._entries.append(entry)
            tk.Label(
                form,
                text=hint,
                bg=CARD,
                fg=FAINT,
                font=(font_family, 8),
                anchor="w",
            ).grid(
                row=row,
                column=2,
                sticky="w",
                padx=(self._u(8), 0),
                pady=(0, self._u(9)),
            )

        if self._entries:
            self._entries[0].configure(validate="key", validatecommand=(
                self.register(self._validate_name_length), "%P"
            ))
            for entry in self._entries[1:]:
                entry.configure(validate="key", validatecommand=(
                    self.register(self._validate_date_typing), "%P"
                ))

        marker_row = len(rows)
        tk.Label(
            form,
            text="日期标记",
            bg=CARD,
            fg=INK,
            font=(font_family, 10),
            anchor="nw",
            width=9,
        ).grid(
            row=marker_row,
            column=0,
            sticky="nw",
            pady=(self._u(7), self._u(4)),
        )

        marker_box_frame = tk.Frame(form, bg=CARD)
        marker_box_frame.grid(
            row=marker_row,
            column=1,
            columnspan=2,
            sticky="ew",
            pady=(0, self._u(4)),
        )
        marker_box_frame.columnconfigure(0, weight=1)

        self.marker_box = tk.Text(
            marker_box_frame,
            height=8,
            width=36,
            wrap="none",
            bg="white",
            fg=INK,
            insertbackground=INK,
            selectbackground="#cfe3d6",
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
            padx=self._u(6),
            pady=self._u(4),
            font=(font_family, 9),
        )
        self.marker_box.grid(row=0, column=0, sticky="ew")
        marker_scroll = ttk.Scrollbar(
            marker_box_frame,
            orient="vertical",
            command=self.marker_box.yview,
        )
        marker_scroll.grid(row=0, column=1, sticky="ns")
        self.marker_box.configure(yscrollcommand=marker_scroll.set)

        tk.Label(
            form,
            text="可选。每行：YYYY-MM-DD 文字；标记日期会以橘黄色显示。\n"
            "例如：2027-01-03 星图基础",
            bg=CARD,
            fg=MUTED,
            font=(font_family, 8),
            anchor="w",
            justify="left",
            wraplength=self._u(360),
        ).grid(
            row=marker_row + 1,
            column=0,
            columnspan=3,
            sticky="w",
            pady=(0, self._u(8)),
        )

        note = tk.Label(
            form,
            text=f"日期范围最长 {MAX_PERIOD_DAYS} 天；考试日期需在周期内。",
            bg=CARD,
            fg=MUTED,
            font=(font_family, 8),
            anchor="w",
        )
        note.grid(
            row=marker_row + 2,
            column=0,
            columnspan=3,
            sticky="w",
            pady=(0, 0),
        )

        buttons = tk.Frame(outer, bg=BG)
        buttons.pack(fill="x", pady=(self._u(12), 0))

        cancel = ttk.Button(
            buttons,
            text="取消",
            command=self._cancel,
            style="Quiet.TButton",
        )
        cancel.pack(side="right")
        create = tk.Button(
            buttons,
            text="创建",
            command=self._create,
            bg=ACCENT,
            fg="white",
            activebackground=ACCENT_ACTIVE,
            activeforeground="white",
            relief="flat",
            bd=0,
            padx=self._u(18),
            pady=self._u(5),
            cursor="hand2",
            font=(font_family, 10, "bold"),
        )
        create.pack(side="right", padx=(0, self._u(8)))

        self.bind("<Escape>", lambda _event: self._cancel())
        self.bind("<Return>", self._on_return)

        self.update_idletasks()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        parent.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

        self.grab_set()
        self.after(30, self._initial_focus)

    @staticmethod
    def _validate_name_length(proposed: str) -> bool:
        return len(proposed) <= MAX_NAME_LENGTH

    @staticmethod
    def _validate_date_typing(proposed: str) -> bool:
        return len(proposed) <= 10 and re.fullmatch(r"[0-9-]*", proposed) is not None

    def _initial_focus(self) -> None:
        entry = self._entries[0] if self._entries else None
        if entry:
            entry.focus_set()
            entry.selection_range(0, "end")

    def _cancel(self) -> None:
        self.result = None
        self.destroy()

    def _on_return(self, event: tk.Event) -> str | None:
        if isinstance(event.widget, tk.Text):
            # Let Enter insert a new marker line in the multi-line box.
            return None
        self._create()
        return "break"

    def _create(self) -> None:
        try:
            name, start, end, exam = validate_period_fields(
                self.name_var.get(),
                self.start_var.get(),
                self.end_var.get(),
                self.exam_var.get(),
            )
            if name.casefold() in self._existing_names:
                raise ValueError("已存在同名记录周期，请换一个名称")
            marker_text = self.marker_box.get("1.0", "end-1c")
            parse_marker_text(marker_text, start.isoformat(), end.isoformat())
        except ValueError as exc:
            messagebox.showerror("无法创建周期", str(exc), parent=self)
            return

        self.result = (
            name,
            start.isoformat(),
            end.isoformat(),
            exam.isoformat(),
            marker_text,
        )
        self.destroy()


class StudyLogApp:
    AUTOSAVE_MS = 650

    def __init__(self, root: tk.Tk, data: dict[str, Any], warning: str | None):
        self.root = root
        self.data = data
        self.warning = warning
        self.font_family = _pick_font(root)
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self.u = lambda value: max(1, int(round(value * self.scale)))

        self.current_period_id: str | None = None
        self._loaded_date: str | None = None
        self._date_valid = True
        self._dirty = False
        self._html_stale = False
        self._after_id: str | None = None
        self._loading = False
        self._saving = False
        self._save_error_shown = False
        self._period_by_name: dict[str, str] = {}
        self._emotion_to_id: dict[str, str] = {}
        self._id_to_emotion: dict[str, str] = {}

        self._configure_root()
        self._build_ui()
        self._bind_events()
        self._refresh_periods(initial=True)

        self.root.report_callback_exception = self._report_callback_exception
        self.root.after(120, self._after_startup)
        if self.warning:
            self.root.after(180, self._show_recovery_warning)

    # ------------------------------------------------------------------ UI

    def _configure_root(self) -> None:
        self.root.title(APP_TITLE)
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        try:
            if ICON_PATH.exists():
                self.root.iconbitmap(default=str(ICON_PATH))
        except tk.TclError:
            pass

        style = ttk.Style(self.root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure(
            "Field.TEntry",
            fieldbackground="white",
            padding=(self.u(6), self.u(4)),
            font=(self.font_family, 10),
        )
        style.configure(
            "Field.TSpinbox",
            fieldbackground="white",
            padding=(self.u(6), self.u(4)),
            font=(self.font_family, 10),
        )
        style.configure(
            "Emotion.TCombobox",
            fieldbackground="white",
            padding=(self.u(6), self.u(4)),
            font=(self.font_family, 10),
        )
        style.configure("Quiet.TButton", font=(self.font_family, 9))
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", "white"), ("disabled", "#f0eee8")],
            foreground=[("disabled", "#a3a7a1")],
        )
        self.root.option_add("*TCombobox*Listbox.font", (self.font_family, 10))

    def _build_ui(self) -> None:
        outer = tk.Frame(self.root, bg=BG, padx=self.u(18), pady=self.u(16))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(1, weight=1)

        period_label = tk.Label(
            outer,
            text="记录周期",
            bg=BG,
            fg=MUTED,
            font=(self.font_family, 9),
            anchor="w",
        )
        period_label.grid(row=0, column=0, sticky="w", padx=(0, self.u(9)))

        self.period_combo = ttk.Combobox(
            outer,
            state="readonly",
            width=24,
            font=(self.font_family, 10),
            style="Emotion.TCombobox",
        )
        self.period_combo.grid(row=0, column=1, sticky="ew")

        self.new_button = tk.Button(
            outer,
            text="＋ 新建",
            command=self._new_period,
            bg=ACCENT,
            fg="white",
            activebackground=ACCENT_ACTIVE,
            activeforeground="white",
            relief="flat",
            bd=0,
            padx=self.u(12),
            pady=self.u(4),
            cursor="hand2",
            font=(self.font_family, 9, "bold"),
        )
        self.new_button.grid(row=0, column=2, sticky="e", padx=(self.u(9), 0))

        card = tk.Frame(
            outer,
            bg=CARD,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        card.grid(
            row=1,
            column=0,
            columnspan=3,
            sticky="ew",
            pady=(self.u(12), 0),
        )
        form = tk.Frame(card, bg=CARD, padx=self.u(16), pady=self.u(14))
        form.pack(fill="both", expand=True)
        form.columnconfigure(1, weight=1)

        self.date_var = tk.StringVar()
        self.time_var = tk.StringVar()
        self.emotion_var = tk.StringVar()
        self.desc_var = tk.StringVar()

        self._form_label(form, 0, "日期")
        self.date_entry = ttk.Entry(
            form,
            textvariable=self.date_var,
            width=14,
            style="Field.TEntry",
            font=(self.font_family, 10),
        )
        self.date_entry.grid(row=0, column=1, sticky="w", pady=(0, self.u(10)))
        self._form_hint(form, 0, "YYYY-MM-DD")

        self._form_label(form, 1, "学习时长")
        time_box = tk.Frame(form, bg=CARD)
        time_box.grid(row=1, column=1, sticky="w", pady=(0, self.u(10)))
        self.time_spin = ttk.Spinbox(
            time_box,
            from_=0,
            to=10,
            increment=0.5,
            textvariable=self.time_var,
            width=7,
            style="Field.TSpinbox",
            font=(self.font_family, 10),
            validate="key",
            validatecommand=(self.root.register(_validate_time_typing), "%P"),
        )
        self.time_spin.pack(side="left")
        tk.Label(
            time_box,
            text="小时",
            bg=CARD,
            fg=MUTED,
            font=(self.font_family, 9),
        ).pack(side="left", padx=(self.u(7), 0))
        tk.Label(
            time_box,
            text="0–10",
            bg=CARD,
            fg=FAINT,
            font=(self.font_family, 8),
        ).pack(side="left", padx=(self.u(8), 0))

        self._form_label(form, 2, "情绪")
        emotion_box = tk.Frame(form, bg=CARD)
        emotion_box.grid(row=2, column=1, sticky="w", pady=(0, self.u(10)))
        self.swatch = tk.Frame(
            emotion_box,
            width=self.u(17),
            height=self.u(17),
            bg=COLORS[DEFAULT_COLOR]["bg"],
            highlightbackground="#d3cec3",
            highlightthickness=1,
        )
        self.swatch.pack(side="left", padx=(0, self.u(8)))
        self.swatch.pack_propagate(False)
        self.emotion_combo = ttk.Combobox(
            emotion_box,
            textvariable=self.emotion_var,
            state="readonly",
            width=24,
            style="Emotion.TCombobox",
            font=(self.font_family, 10),
        )
        self.emotion_combo.pack(side="left")

        for color_id in ("green", "purple", "blue", "orange", "red"):
            color = COLORS[color_id]
            label = f"{color['emoji']} {color['name']} · {color['emotion']}"
            self._emotion_to_id[label] = color_id
            self._id_to_emotion[color_id] = label
        self.emotion_combo["values"] = tuple(self._id_to_emotion.values())

        self._form_label(form, 3, "文字描述")
        self.desc_entry = ttk.Entry(
            form,
            textvariable=self.desc_var,
            style="Field.TEntry",
            font=(self.font_family, 10),
            validate="key",
            validatecommand=(self.root.register(self._validate_description), "%P"),
        )
        self.desc_entry.grid(row=3, column=1, sticky="ew")
        self._form_hint(form, 3, "可留空")

        footer = tk.Frame(outer, bg=BG)
        footer.grid(
            row=2,
            column=0,
            columnspan=3,
            sticky="ew",
            pady=(self.u(12), 0),
        )
        footer.columnconfigure(1, weight=1)

        self.status_dot = tk.Canvas(
            footer,
            width=self.u(8),
            height=self.u(8),
            bg=BG,
            highlightthickness=0,
        )
        self.status_dot.grid(row=0, column=0, padx=(0, self.u(7)))
        self._status_dot_id = self.status_dot.create_oval(
            0,
            0,
            self.u(8),
            self.u(8),
            fill=NEUTRAL,
            outline="",
        )

        self.status_label = tk.Label(
            footer,
            text="正在读取本地数据…",
            bg=BG,
            fg=MUTED,
            font=(self.font_family, 9),
            anchor="nw",
            justify="left",
            wraplength=self.u(320),
            height=2,
        )
        self.status_label.grid(row=0, column=1, sticky="nw")

        self.auto_label = tk.Label(
            footer,
            text="本地自动保存",
            bg=BG,
            fg=FAINT,
            font=(self.font_family, 8),
            anchor="e",
        )
        self.auto_label.grid(row=0, column=2, sticky="ne", padx=(self.u(8), 0))

        self.root.update_idletasks()
        width = max(self.u(510), self.root.winfo_reqwidth())
        height = self.root.winfo_reqheight()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = max(0, (screen_w - width) // 2)
        y = max(30, (screen_h - height) // 3)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def _form_label(self, parent: tk.Frame, row: int, text: str) -> None:
        tk.Label(
            parent,
            text=text,
            bg=CARD,
            fg=INK,
            font=(self.font_family, 10),
            anchor="w",
            width=8,
        ).grid(row=row, column=0, sticky="w", pady=(0, self.u(10)))

    def _form_hint(self, parent: tk.Frame, row: int, text: str) -> None:
        tk.Label(
            parent,
            text=text,
            bg=CARD,
            fg=FAINT,
            font=(self.font_family, 8),
            anchor="w",
        ).grid(
            row=row,
            column=2,
            sticky="w",
            padx=(self.u(9), 0),
            pady=(0, self.u(10)),
        )

    @staticmethod
    def _validate_description(proposed: str) -> bool:
        return len(proposed) <= MAX_DESCRIPTION_LENGTH

    def _bind_events(self) -> None:
        self.date_var.trace_add("write", self._on_date_text)
        self.time_var.trace_add("write", self._on_field_changed)
        self.emotion_var.trace_add("write", self._on_emotion_changed)
        self.desc_var.trace_add("write", self._on_field_changed)
        self.period_combo.bind("<<ComboboxSelected>>", self._on_period_selected)
        self.date_entry.bind("<FocusOut>", self._on_date_focus_out)
        self.time_spin.bind("<FocusOut>", self._on_time_focus_out)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------- startup

    def _after_startup(self) -> None:
        period = self._current_period()
        if period:
            # Keep the derived HTML view in sync after a crash or a previous
            # HTML write failure. The JSON file remains the source of truth.
            try:
                write_period_html(period)
                self._html_stale = False
            except DataError:
                self._html_stale = True
                self._set_status("HTML 更新失败 · 数据已保存", "error")

        if period and self._loaded_date == date.today().isoformat():
            self._focus_time()
        else:
            self.new_button.focus_set()

    def _show_recovery_warning(self) -> None:
        messagebox.showwarning(
            "已恢复本地数据",
            self.warning
            + "\n\n程序会尝试把恢复后的数据写回主数据文件。",
            parent=self.root,
        )
        try:
            save_data(self.data)
        except DataError as exc:
            self._dirty = True
            self._set_status("恢复后的数据写回失败，请检查磁盘", "error")
            messagebox.showerror(
                "写回数据失败",
                f"{exc}\n\n当前窗口仍可使用，但关闭前请重试保存。",
                parent=self.root,
            )
            return

        period = self._current_period()
        if not period:
            self._set_status("已从备份恢复本地数据", "ok")
            return
        try:
            write_period_html(period)
        except DataError as exc:
            self._html_stale = True
            self._set_status("数据已恢复，但 HTML 更新失败", "error")
            messagebox.showerror(
                "HTML 更新失败",
                f"{exc}\n\n每日记录已恢复，但 HTML 月历尚未更新。关闭前请重试保存。",
                parent=self.root,
            )
            return
        self._html_stale = False
        self._set_status("已从备份恢复本地数据", "ok")

    # --------------------------------------------------------------- model

    def _current_period(self) -> dict[str, Any] | None:
        return find_period(self.data, self.current_period_id)

    def _refresh_periods(self, initial: bool = False) -> None:
        periods = self.data["periods"]
        self._period_by_name = {p["name"]: p["id"] for p in periods}
        self.period_combo["values"] = tuple(p["name"] for p in periods)

        if not periods:
            self.current_period_id = None
            self.period_combo.set("")
            self.period_combo.configure(state="disabled")
            self._set_form_enabled(False)
            self._set_status("还没有记录周期，点击右上角“＋ 新建”开始", "neutral")
            return

        self.period_combo.configure(state="readonly")
        period = find_period(self.data, self.data.get("last_period_id")) or periods[0]
        self.period_combo.set(period["name"])
        self.current_period_id = period["id"]
        self._load_default_day(initial=initial)

    def _load_default_day(self, initial: bool = False) -> None:
        period = self._current_period()
        if not period:
            return
        today = date.today()
        start = parse_iso_date(period["start"])
        end = parse_iso_date(period["end"])
        if today < start:
            day = start
        elif today > end:
            day = end
        else:
            day = today
        self._set_form_enabled(True)
        self._load_day(day.isoformat())
        if day != today:
            self._set_status(
                f"今天不在当前周期内 · 已定位到 {day.isoformat()}", "neutral"
            )
        if initial and day == today:
            self.root.after(100, self._focus_time)

    def _set_form_enabled(self, enabled: bool) -> None:
        self.date_entry.configure(state="normal" if enabled else "disabled")
        self._set_record_fields_enabled(enabled)

    def _set_record_fields_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        self.time_spin.configure(state=state)
        self.desc_entry.configure(state=state)
        self.emotion_combo.configure(state="readonly" if enabled else "disabled")

    def _focus_time(self) -> None:
        if not self._current_period():
            return
        try:
            self.time_spin.focus_set()
            self.time_spin.selection_range(0, "end")
        except tk.TclError:
            pass

    # ---------------------------------------------------------- day loading

    def _load_day(self, day_iso: str) -> None:
        period = self._current_period()
        if not period:
            return
        record = period["records"].get(day_iso)
        self._cancel_pending()
        self._loading = True
        try:
            self._loaded_date = day_iso
            self.date_var.set(day_iso)
            if record:
                self.time_var.set(format_hours(record["time"]))
                self.emotion_var.set(
                    self._id_to_emotion.get(record["color"], self._id_to_emotion[DEFAULT_COLOR])
                )
                self.desc_var.set(record.get("description", ""))
                self._set_swatch(record["color"])
            else:
                self.time_var.set("")
                self.emotion_var.set(self._id_to_emotion[DEFAULT_COLOR])
                self.desc_var.set("")
                self._set_swatch(DEFAULT_COLOR)
        finally:
            self._loading = False

        self._date_valid = True
        self._dirty = False
        self._save_error_shown = False
        self._set_record_fields_enabled(True)
        if record:
            self._set_status("已载入记录 · 修改后自动保存", "ok")
        else:
            self._set_status("未记录 · 输入学习时长后自动保存", "neutral")

    def _set_swatch(self, color_id: str) -> None:
        color = COLORS.get(color_id, COLORS[DEFAULT_COLOR])
        self.swatch.configure(bg=color["bg"])

    def _set_status(self, text: str, tone: str = "neutral") -> None:
        color = {
            "ok": OK,
            "pending": PENDING,
            "error": ERROR,
            "neutral": NEUTRAL,
        }.get(tone, NEUTRAL)
        self.status_label.configure(text=text, fg=ERROR if tone == "error" else MUTED)
        try:
            self.status_dot.itemconfigure(self._status_dot_id, fill=color)
        except tk.TclError:
            pass

    # -------------------------------------------------------- date handling

    def _on_date_text(self, *_args: Any) -> None:
        if self._loading or not self._current_period():
            return
        text = self.date_var.get().strip()
        if text == self._loaded_date:
            self._date_valid = True
            self._set_record_fields_enabled(True)
            if self._dirty:
                self._schedule_save()
                return
            period = self._current_period()
            if period and self._loaded_date in period["records"]:
                self._set_status("已载入记录 · 修改后自动保存", "ok")
            else:
                self._set_status("未记录 · 输入学习时长后自动保存", "neutral")
            return

        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            self._date_valid = False
            self._set_record_fields_enabled(False)
            self._set_status("请输入完整日期 YYYY-MM-DD", "neutral")
            return

        try:
            day = validate_record_date(self._current_period(), text)  # type: ignore[arg-type]
        except ValueError as exc:
            self._date_valid = False
            self._set_record_fields_enabled(False)
            self._set_status(str(exc), "error")
            return

        old_date = self._loaded_date
        if old_date is None:
            self._load_day(day.isoformat())
            return

        if self._dirty:
            result = self._save_now(old_date, autosave=True)
            if result == "data_failed":
                self._date_valid = False
                self._set_date_text(old_date)
                self._date_valid = True
                self._set_record_fields_enabled(True)
                return

        self._date_valid = True
        self._load_day(day.isoformat())

    def _on_date_focus_out(self, _event: tk.Event) -> None:
        if self._loading or not self._current_period():
            return
        if not self._date_valid:
            self._set_status(
                "日期无效：请使用 YYYY-MM-DD，且日期需在记录周期内", "error"
            )

    def _set_date_text(self, value: str) -> None:
        self._loading = True
        try:
            self.date_var.set(value)
        finally:
            self._loading = False

    # -------------------------------------------------------- field changes

    def _on_field_changed(self, *_args: Any) -> None:
        if self._loading or not self._current_period():
            return
        if not self._date_valid:
            if self._dirty or self._html_stale:
                self._set_status("日期未完成，修改暂未保存", "error")
            return

        period = self._current_period()
        time_text = self.time_var.get().strip()
        has_existing = bool(
            period and self._loaded_date in period["records"]  # type: ignore[index]
        )
        if time_text in ("", "."):
            self._cancel_pending()
            if has_existing:
                self._dirty = True
                self._set_status(
                    "学习时长未填写完整 · 原记录会在保存时保留", "neutral"
                )
            else:
                self._dirty = False
                self._set_status("未记录 · 输入学习时长后自动保存", "neutral")
            return
        self._schedule_save()

    def _on_emotion_changed(self, *_args: Any) -> None:
        color_id = self._emotion_to_id.get(self.emotion_var.get(), DEFAULT_COLOR)
        self._set_swatch(color_id)
        self._on_field_changed()

    def _schedule_save(self) -> None:
        self._cancel_pending()
        self._dirty = True
        self._set_status("正在保存…", "pending")
        self._after_id = self.root.after(self.AUTOSAVE_MS, self._autosave)

    def _cancel_pending(self) -> None:
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _autosave(self) -> None:
        self._after_id = None
        if not self._dirty or not self._current_period():
            return
        if not self._date_valid:
            self._set_status("日期无效，暂时无法保存", "error")
            return
        self._save_now(self._loaded_date or "", autosave=True)

    def _on_time_focus_out(self, _event: tk.Event) -> None:
        if self._loading:
            return
        raw = self.time_var.get().strip()
        period = self._current_period()
        before = (
            period["records"].get(self._loaded_date)
            if period and self._loaded_date
            else None
        )
        if raw in ("", "."):
            if before is not None:
                self._loading = True
                try:
                    self.time_var.set(format_hours(before["time"]))
                finally:
                    self._loading = False
                self._on_field_changed()
            elif raw == ".":
                self._loading = True
                try:
                    self.time_var.set("")
                finally:
                    self._loading = False
                self._on_field_changed()
            return
        if raw.endswith("."):
            raw = raw[:-1]
        if raw.startswith("."):
            raw = "0" + raw
        try:
            value = float(raw)
        except ValueError:
            return
        normalized = format_hours(value)
        if normalized != self.time_var.get():
            self._loading = True
            try:
                self.time_var.set(normalized)
            finally:
                self._loading = False
            self._on_field_changed()

    # -------------------------------------------------------------- saving

    def _save_now(self, day_iso: str, autosave: bool = False) -> str:
        """Save the current form.

        Returns "ok", "html_failed", or "data_failed". A data failure keeps the
        window open with the JSON still dirty; an HTML failure means the JSON
        source of truth is already safe.
        """
        if self._saving:
            return "data_failed"
        period = self._current_period()
        if not period or not day_iso:
            return "data_failed"

        time_text = self.time_var.get().strip()
        color_id = self._emotion_to_id.get(self.emotion_var.get(), DEFAULT_COLOR)
        description = self.desc_var.get()
        before = period["records"].get(day_iso)
        restored_hours = False

        if time_text in ("", "."):
            if before is not None:
                # Emptying the hours field is not a delete action: keep the
                # existing record and restore its time so no data is lost.
                time_text = format_hours(before["time"])
                restored_hours = True
                self._loading = True
                try:
                    self.time_var.set(time_text)
                finally:
                    self._loading = False
            else:
                time_text = ""

        try:
            if time_text:
                upsert_record(period, day_iso, time_text, color_id, description)
        except ValueError as exc:
            self._dirty = True
            self._set_status(str(exc), "error")
            if not autosave or not self._save_error_shown:
                messagebox.showerror(
                    "无法保存记录",
                    f"{exc}\n\n窗口不会关闭，数据不会静默丢弃。",
                    parent=self.root,
                )
                self._save_error_shown = True
            return "data_failed"

        after = period["records"].get(day_iso)
        record_changed = before != after
        self._saving = True
        try:
            if record_changed or self._dirty:
                self._set_status("正在保存…", "pending")
                self.root.update_idletasks()
                save_data(self.data)
                self._dirty = False

            write_period_html(period)
            self._html_stale = False
        except DataError as exc:
            self._saving = False
            if self._dirty:
                self._set_status("保存失败 · 请检查磁盘或权限", "error")
                title = "保存失败"
                detail = (
                    f"{exc}\n\n记录尚未写入本地数据文件，窗口不会关闭。"
                    "请检查磁盘空间或文件权限后重试。"
                )
            else:
                self._html_stale = True
                self._set_status("HTML 更新失败 · 数据已保存", "error")
                title = "HTML 更新失败"
                detail = (
                    f"{exc}\n\n每日记录已经写入本地数据文件，但可分享的 HTML "
                    "月历未能更新。窗口不会关闭，请检查文件是否被占用或目录权限。"
                )
            if not autosave or not self._save_error_shown:
                messagebox.showerror(title, detail, parent=self.root)
                self._save_error_shown = True
            return "data_failed" if self._dirty else "html_failed"
        finally:
            self._saving = False

        self._dirty = False
        self._html_stale = False
        self._save_error_shown = False
        if restored_hours:
            self._set_status("已保存 · 原学习时长已保留", "neutral")
        else:
            self._set_status(f"已保存 {datetime.now().strftime('%H:%M')}", "ok")
        return "ok"

    def _flush_pending(self, require_html: bool = False) -> str:
        if not self._current_period():
            return "ok"
        if not self._date_valid:
            if not self._dirty and not self._html_stale:
                return "ok"
            self._set_status("日期无效，请先修正日期", "error")
            self.date_entry.focus_set()
            return "invalid"

        self._cancel_pending()
        if not self._dirty and not self._html_stale:
            return "ok"

        result = self._save_now(self._loaded_date or "", autosave=False)
        if result == "html_failed" and not require_html:
            return "ok"
        return result

    # ------------------------------------------------------------ switching

    def _on_period_selected(self, _event: tk.Event) -> None:
        name = self.period_combo.get()
        new_id = self._period_by_name.get(name)
        if not new_id or new_id == self.current_period_id:
            return

        if self._flush_pending(require_html=False) != "ok":
            period = self._current_period()
            if period:
                self.period_combo.set(period["name"])
            return

        period = find_period(self.data, new_id)
        if not period:
            return
        self.current_period_id = new_id
        self.period_combo.set(period["name"])
        self._load_default_day()

    # --------------------------------------------------------------- create

    def _new_period(self) -> None:
        if self._dirty or self._html_stale:
            if self._flush_pending(require_html=False) != "ok":
                return

        existing = {p["name"].casefold() for p in self.data["periods"]}
        dialog = NewPeriodDialog(
            self.root,
            next_period_name(self.data),
            existing,
            self.font_family,
            self.scale,
        )
        self.root.wait_window(dialog)
        if not dialog.result:
            return

        name, start_text, end_text, exam_text, marker_text = dialog.result
        old_last = self.data.get("last_period_id")
        try:
            period = create_period(
                self.data,
                name,
                start_text,
                end_text,
                exam_text,
                marker_text,
            )
        except ValueError as exc:
            messagebox.showerror("无法创建周期", str(exc), parent=self.root)
            return

        try:
            save_data(self.data)
        except DataError as exc:
            self.data["periods"] = [
                item for item in self.data["periods"] if item["id"] != period["id"]
            ]
            self.data["last_period_id"] = old_last
            self._set_status("创建失败 · 数据文件无法写入", "error")
            messagebox.showerror(
                "无法创建记录周期",
                f"{exc}\n\n记录周期未被创建。",
                parent=self.root,
            )
            return

        self._dirty = False
        try:
            write_period_html(period)
            self._html_stale = False
            html_ok = True
        except DataError as exc:
            self._html_stale = True
            html_ok = False
            messagebox.showerror(
                "HTML 文件创建失败",
                f"{exc}\n\n周期配置已保存，但 HTML 月历尚未生成。"
                "窗口会保留该周期，下次保存时将再次尝试。",
                parent=self.root,
            )

        self.current_period_id = period["id"]
        self.period_combo["values"] = tuple(p["name"] for p in self.data["periods"])
        self.period_combo.configure(state="readonly")
        self.period_combo.set(period["name"])
        self._period_by_name = {
            p["name"]: p["id"] for p in self.data["periods"]
        }
        self._set_form_enabled(True)
        self._load_default_day()
        if html_ok:
            if self._loaded_date == date.today().isoformat():
                self._set_status("记录周期已创建 · 输入学习时长后自动保存", "ok")
                self._focus_time()
            else:
                self._set_status(
                    f"周期已创建 · 今天不在周期内，已定位到 {self._loaded_date}",
                    "neutral",
                )
        else:
            self._set_status("周期已创建，但 HTML 更新失败", "error")

    # ---------------------------------------------------------------- close

    def _on_close(self) -> None:
        if self._current_period():
            if not self._date_valid:
                if self._dirty or self._html_stale:
                    messagebox.showwarning(
                        "日期尚未完成",
                        "日期格式应为 YYYY-MM-DD，且需要在当前记录周期内。\n"
                        "请修正日期后再关闭，以免记录写到错误的日期。",
                        parent=self.root,
                    )
                    self.date_entry.focus_set()
                    return
                # Only an unfinished date was typed; nothing is pending.
                self._cancel_pending()
                self.root.destroy()
                return

            result = self._flush_pending(require_html=True)
            if result == "html_failed":
                should_close = messagebox.askyesno(
                    "HTML 月历尚未更新",
                    "每日记录已经保存到本地数据文件，但可分享的 HTML 月历未能更新。\n\n"
                    "现在关闭窗口吗？下次启动或保存时会再次尝试更新。",
                    parent=self.root,
                )
                if not should_close:
                    return
            elif result != "ok":
                return
        self._cancel_pending()
        self.root.destroy()

    # -------------------------------------------------------------- errors

    def _report_callback_exception(self, exc_type, exc_value, exc_tb) -> None:
        detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            ERROR_LOG.parent.mkdir(parents=True, exist_ok=True)
            with ERROR_LOG.open("a", encoding="utf-8") as handle:
                handle.write(
                    f"\n[{datetime.now().isoformat(timespec='seconds')}]\n{detail}\n"
                )
        except OSError:
            pass
        try:
            messagebox.showerror(
                "程序遇到错误",
                f"{exc_value}\n\n错误已记录到：\n{ERROR_LOG}\n\n"
                "窗口会保留，请尝试重试当前操作。",
                parent=self.root,
            )
        except Exception:
            _native_message(APP_TITLE, str(exc_value), 0x10)


def main() -> None:
    _enable_dpi_awareness()
    if not _acquire_single_instance():
        _native_message(
            APP_TITLE,
            "期末周打卡已经在运行。\n请从任务栏打开已打开的窗口。",
        )
        return

    try:
        data, warning = load_data()
    except DataError as exc:
        _native_message(
            "期末周打卡 · 数据无法读取",
            f"{exc}\n\n为避免覆盖数据，程序不会启动。",
            0x10,
        )
        return

    root = tk.Tk()
    app = StudyLogApp(root, data, warning)
    root.mainloop()


if __name__ == "__main__":
    main()
