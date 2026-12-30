# -*- coding: utf-8 -*-
"""Окно «Редактор переводов»: список строк, которые не удалось перевести
(или любых других), с правкой перевода прямо в таблице.

Столбцы: «Файл» (путь начиная с tl\\), «Оригинал строки», «Перевод»
(двойной щелчок — править). После правки нужно нажать «Применить»: перевод
записывается в файл игры, строка получает защиту от перезаписи при
следующем автопереводе и пропадает из списка «Не переведённые».

«Переведено корректно» (кнопка или правый щелчок) подтверждает, что готовый
перевод верен (например, ложное срабатывание в «Подозрительных»): текст не
меняется, строка защищается как правленная вручную и попадает в «Правленные
вручную». «Снять отметку» снимает любую из защит.

Фильтр «Показать»: «Не переведённые», «Все строки», «Правленные вручную»,
«Перевод не требуется», «Подозрительные» (готовые переводы, в которых
программа заметила возможную проблему — причина в последнем столбце),
«Имена» (файл имён персонажей) и «Система» (файлы common.rpy, screens.rpy,
gui.rpy, options.rpy: меню, Save/Load/Quit и т.п.). Столбец «Говорящий» —
кто произносит реплику. «Отмена последней правки» откатывает ещё не
применённые изменения по одному шагу.

Строки, которым перевод не нужен (например, просто "60" или
"{color=#f00}[item.name]{/color}"), можно выделить (несколько сразу —
Ctrl/Shift) и нажать «Перевод не требуется» (или правый щелчок): текст
остаётся как в оригинале, но строка перестаёт числиться непереведённой и
защищается от автоперевода. Такие строки видны в фильтре «Перевод не
требуется»; отметку можно снять кнопкой «Снять отметку». Как и правки,
отметки вступают в силу после «Применить».
"""

from i18n import mark, tr
import os
import bisect
import math
import tkinter as tk
import unicodedata
from tkinter import font as tkfont
from tkinter import filedialog, messagebox, ttk

import core
import editor_store
import prompts
import xlsx_transfer

MAX_ROWS = 3000
# Названия фильтров и «Все файлы» — ключи перевода; на экране они показываются
# через tr() и сравниваются через self.F / self.ALL (см. EditorWindow.__init__).
FILTER_KEYS = [mark("Подозрительные"), mark("Не переведённые"), mark("Все строки"),
               mark("Правленные вручную"), mark("Перевод не требуется"), mark("Имена"),
               mark("Система")]
ALL_FILES = mark("Все файлы")


def _kof(row):
    return (row["rel"], row["key"])


def _group(pairs):
    grouped = {}
    for rel, key in pairs:
        grouped.setdefault(rel, set()).add(key)
    return grouped


class VariableRows(ttk.Frame):
    """Scrollable table whose rows can have independent wrapped heights."""
    WEIGHTS = (16, 8, 28, 32, 16)

    def __init__(self, master, columns, titles, sort_callback, activate_callback, context_callback):
        super().__init__(master)
        self.columns = columns
        self.titles = titles
        self.sort_callback = sort_callback
        self.activate_callback = activate_callback
        self.context_callback = context_callback
        self.row_widgets = {}
        self.row_values = {}
        self.row_tags = {}
        self.item_order = []
        self.row_heights = []
        self.row_starts = []
        self.window_items = {}
        self.selected = []
        self.anchor_iid = None
        self._resize_after = None
        self.column_widths = [200, 100, 360, 360, 200]

        self.header = ttk.Frame(self)
        self.header.pack(fill="x")
        self.header_buttons = []
        for index, (column, title) in enumerate(zip(columns, titles)):
            button = ttk.Button(self.header, text=title, command=lambda c=column: sort_callback(c))
            button.grid(row=0, column=index, sticky="nsew")
            self.header_buttons.append(button)
            self.header.columnconfigure(index, weight=self.WEIGHTS[index], uniform="columns")

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(body, highlightthickness=0, background="white")
        self.vscroll = ttk.Scrollbar(body, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vscroll.set)
        self.canvas.configure(yscrollincrement=40)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vscroll.pack(side="right", fill="y")
        # Direct Canvas children keep virtualization effective: only rows in
        # and around the viewport exist as Tk widgets.
        self.canvas.bind("<Configure>", self._resize_columns)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-4>", self._on_wheel)
        self.canvas.bind("<Button-5>", self._on_wheel)
        self.canvas.configure(yscrollcommand=self._on_yview)
        self.row_font = tkfont.nametofont("TkDefaultFont")

    def _on_yview(self, *args):
        self.vscroll.set(*args)
        self._schedule_visible_render()

    def _resize_columns(self, event):
        width = max(700, event.width - 2)
        total = sum(self.WEIGHTS)
        self.column_widths = [max(50, int(width * weight / total)) for weight in self.WEIGHTS]
        self.column_widths[-1] += width - sum(self.column_widths)
        for child in self.row_widgets.values():
            for index, label in enumerate(child._cell_labels):
                label.configure(wraplength=max(45, self.column_widths[index] - 18))
                child.columnconfigure(index, minsize=self.column_widths[index],
                                      weight=self.WEIGHTS[index], uniform="columns")
        for index, button in enumerate(self.header_buttons):
            self.header.columnconfigure(index, minsize=self.column_widths[index],
                                        weight=self.WEIGHTS[index], uniform="columns")
            button.configure(width=max(8, self.column_widths[index] // 9))
        if self.item_order:
            if self._resize_after is not None:
                self.after_cancel(self._resize_after)
            self._resize_after = self.after(120, self._finish_resize)

    def _finish_resize(self):
        self._resize_after = None
        if self.winfo_exists():
            self.finish_rows()

    def _on_wheel(self, event):
        if getattr(event, "num", None) == 4:
            steps = -3
        elif getattr(event, "num", None) == 5:
            steps = 3
        else:
            delta = getattr(event, "delta", 0)
            steps = -int(delta / 120) * 3
            if not steps and delta:
                steps = -1 if delta > 0 else 1
        if steps:
            self.canvas.yview_scroll(steps, "units")
            self._schedule_visible_render()
        return "break"

    def _bind_wheel(self, widget):
        widget.bind("<MouseWheel>", self._on_wheel)
        widget.bind("<Button-4>", self._on_wheel)
        widget.bind("<Button-5>", self._on_wheel)

    def _schedule_visible_render(self, _event=None):
        if getattr(self, "_visible_after", None) is None:
            self._visible_after = self.after_idle(self._render_visible)

    def finish_rows(self):
        """Measure rows cheaply and draw only the visible rows plus a small buffer."""
        if not self.item_order:
            self.row_heights = []
            self.row_starts = [0]
            self.canvas.configure(scrollregion=(0, 0, max(1, self.canvas.winfo_width()), 1))
            return
        line_height = self.row_font.metrics("linespace")
        heights = []
        for iid in self.item_order:
            max_lines = 1
            for index, value in enumerate(self.row_values[iid]):
                width = max(45, self.column_widths[index] - 18)
                capacity = max(6, int(width / 7.5))
                text = str(value)
                lines = 0
                for paragraph in text.splitlines() or [""]:
                    units = sum(2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
                                for char in paragraph)
                    lines += max(1, int(math.ceil(float(units) / capacity)))
                max_lines = max(max_lines, lines)
            heights.append(max(28, max_lines * line_height + 12))
        self.row_heights = heights
        self.row_starts = [0]
        for height in heights:
            self.row_starts.append(self.row_starts[-1] + height)
        self.canvas.configure(scrollregion=(0, 0, max(1, self.canvas.winfo_width()), self.row_starts[-1]))
        self._render_visible()

    def _render_visible(self, _event=None):
        self._visible_after = None
        count = len(self.item_order)
        if not count:
            for frame in list(self.row_widgets.values()):
                frame.destroy()
            self.row_widgets.clear()
            self.window_items.clear()
            return
        top = self.canvas.canvasy(0)
        bottom = top + max(1, self.canvas.winfo_height())
        first = max(0, bisect.bisect_right(self.row_starts, top) - 2)
        last = min(count, bisect.bisect_left(self.row_starts, bottom) + 2)
        wanted = set(self.item_order[first:last])
        for iid in list(self.row_widgets):
            if iid not in wanted:
                window_id = self.window_items.pop(iid, None)
                if window_id is not None:
                    self.canvas.delete(window_id)
                self.row_widgets.pop(iid).destroy()
        width = max(1, self.canvas.winfo_width() - 2)
        for index in range(first, last):
            iid = self.item_order[index]
            frame = self.row_widgets.get(iid)
            if frame is None:
                frame = self._make_row(iid)
                self.row_widgets[iid] = frame
                self.window_items[iid] = self.canvas.create_window(
                    0, self.row_starts[index], anchor="nw", window=frame,
                    width=width, height=self.row_heights[index])
            else:
                self.canvas.coords(self.window_items[iid], 0, self.row_starts[index])
                self.canvas.itemconfigure(self.window_items[iid], width=width,
                                          height=self.row_heights[index])
        self._paint_selection()

    def _make_row(self, iid):
        frame = tk.Frame(self.canvas, bd=0, highlightthickness=1, highlightbackground="#d8d8d8")
        labels = []
        values = self.row_values[iid]
        for index, value in enumerate(values):
            label = tk.Label(frame, text=value, anchor="nw", justify="left", padx=8, pady=5,
                             wraplength=max(45, self.column_widths[index] - 18),
                             font="TkDefaultFont", bd=0)
            label.grid(row=0, column=index, sticky="nsew")
            frame.columnconfigure(index, minsize=self.column_widths[index],
                                  weight=self.WEIGHTS[index], uniform="columns")
            labels.append(label)
            label.bind("<Button-1>", lambda event, key=iid: self._select(event, key))
            if index == 3:
                label.bind("<Double-1>", lambda _event, key=iid: self.activate_callback(key))
            label.bind("<Button-3>", lambda event, key=iid: self.context_callback(event, key))
            self._bind_wheel(label)
        frame._cell_labels = labels
        self._bind_wheel(frame)
        return frame

    def set_sort_indicator(self, column, direction):
        arrows = {"asc": "▲", "desc": "▼", None: ""}
        for name, button, title in zip(self.columns, self.header_buttons, self.titles):
            mark = arrows[direction] if name == column else ""
            button.configure(text=(title + ("  " + mark if mark else "")))

    def clear(self):
        for widget in self.row_widgets.values():
            widget.destroy()
        for window_id in self.window_items.values():
            self.canvas.delete(window_id)
        self.row_widgets.clear()
        self.row_values.clear()
        self.row_tags.clear()
        self.item_order.clear()
        self.row_heights.clear()
        self.row_starts.clear()
        self.window_items.clear()
        self.selected = []
        self.canvas.configure(scrollregion=(0, 0, max(1, self.canvas.winfo_width()), 1))

    def insert_row(self, iid, values, tags=()):
        self.row_values[iid] = values
        self.row_tags[iid] = tags
        self.item_order.append(iid)

    def update_row(self, iid, values, tags=()):
        frame = self.row_widgets.get(iid)
        if not frame:
            self.row_values[iid] = values
            self.row_tags[iid] = tags
            self.finish_rows()
            return
        self.row_values[iid] = values
        self.row_tags[iid] = tags
        for label, value in zip(frame._cell_labels, values):
            label.configure(text=value)
        self._paint_selection()
        self.finish_rows()

    def _select(self, event, iid):
        ids = self.item_order
        if event.state & 0x0001 and self.anchor_iid in ids:
            first, last = sorted((ids.index(self.anchor_iid), ids.index(iid)))
            self.selected = ids[first:last + 1]
        elif event.state & 0x0004:
            self.selected = [key for key in self.selected if key != iid] if iid in self.selected else self.selected + [iid]
            self.anchor_iid = iid
        else:
            self.selected = [iid]
            self.anchor_iid = iid
        self._paint_selection()

    def _paint_selection(self):
        for iid, frame in self.row_widgets.items():
            tags = self.row_tags.get(iid, ())
            if iid in self.selected:
                bg, fg = "#0878d1", "white"
            elif "edited" in tags:
                bg, fg = "#e6f4ea", "black"
            elif "skipped" in tags:
                bg, fg = "#e8eefc", "black"
            else:
                bg, fg = "white", "black"
            frame.configure(background=bg)
            for label in getattr(frame, "_cell_labels", ()):
                label.configure(background=bg, foreground=fg)

    def selection(self):
        return tuple(self.selected)

    def selection_set(self, iid):
        self.selected = [iid] if iid in self.row_widgets else []
        self.anchor_iid = iid
        self._paint_selection()

    def get_children(self):
        return tuple(self.row_widgets)

    def yview(self):
        return self.canvas.yview()

    def yview_moveto(self, fraction):
        self.canvas.yview_moveto(fraction)

    def edit_widget(self, iid, column):
        frame = self.row_widgets.get(iid)
        if not frame:
            return None
        label = frame._cell_labels[column]
        entry = ttk.Entry(label)
        entry.insert(0, self.row_values[iid][column])
        entry.place(x=0, y=0, relwidth=1, relheight=1)
        entry.lift()
        return entry

    def bind(self, sequence=None, func=None, add=None):
        return super().bind(sequence, func, add)


class EditorWindow(tk.Toplevel):
    def __init__(self, master, lang_dir, lang_folder, log=None, dest_code=None,
                 export_dir=None, prompt_loader=None, initial_size=None,
                 on_geometry_save=None):
        super().__init__(master)
        self.export_dir = export_dir or os.getcwd()
        # prompt_loader() -> (текст выбранного в главном окне промпта | None, код языка
        # оригинала, код языка перевода) — для файла экспорта.
        self.prompt_loader = prompt_loader
        self.import_notes = {}     # (rel, key) -> причина, по которой строка осталась после импорта
        self.title(tr("Редактор переводов"))
        try:
            width, height = (initial_size or (1300, 650))
            width, height = max(900, int(width)), max(480, int(height))
        except (TypeError, ValueError):
            width, height = 1300, 650
        self.geometry("%sx%s" % (width, height))
        self.minsize(900, 480)
        self.on_geometry_save = on_geometry_save
        self.lang_dir = lang_dir
        self.lang_folder = lang_folder
        self.dest_code = dest_code     # язык перевода (для проверки «Подозрительные»)
        self.history = []              # снимки (edits, skips, unskips) для отмены
        self.log = log or (lambda msg: None)
        self.edits = {}        # (rel, key) -> новый текст (внутри кавычек)
        self.skips = set()     # (rel, key) — отметить «перевод не требуется» (ещё не применено)
        self.unskips = set()   # (rel, key) — снять отметку (ещё не применено)
        self.confirms = set()    # (rel, key) — «Переведено корректно» (ещё не применено)
        self.unconfirms = set()  # (rel, key) — снять защиту «вручную/корректно» (ещё не применено)
        self.rows = []         # результат editor_store.scan()
        self.iid_row = {}      # iid -> строка из self.rows
        self.info_base = ""
        self.sort_column = None
        self.sort_reverse = False
        self._data_refresh_after = None

        self.F = {k: tr(k) for k in FILTER_KEYS}   # ключ -> название на языке интерфейса
        self.ALL = tr(ALL_FILES)
        self.file_rel_by_display = {}
        self.filter_var = tk.StringVar(value=self.F[FILTER_KEYS[0]])
        self.file_var = tk.StringVar(value=self.ALL)
        self.search = tk.StringVar()

        top = ttk.Frame(self)
        top.pack(fill="x", padx=8, pady=(8, 2))
        ttk.Label(top, text=tr("Показать:")).pack(side="left")
        ttk.Combobox(top, textvariable=self.filter_var, values=[self.F[k] for k in FILTER_KEYS],
                     state="readonly", width=22).pack(side="left", padx=6)
        ttk.Label(top, text=tr("Файл:")).pack(side="left", padx=(12, 0))
        self.file_combo = ttk.Combobox(top, textvariable=self.file_var, values=[self.ALL],
                                       state="readonly", width=40)
        self.file_combo.pack(side="left", padx=6)
        ttk.Label(top, text=tr("Поиск:")).pack(side="left", padx=(12, 0))
        ttk.Entry(top, textvariable=self.search, width=24).pack(side="left", padx=6)
        for v in (self.filter_var, self.file_var, self.search):
            v.trace_add("write", lambda *a: self._schedule_data_refresh())
        ttk.Button(top, text=tr("Применить"), command=self.apply).pack(side="right")
        ttk.Button(top, text=tr("Обновить список"), command=self.reload).pack(side="right", padx=(0, 8))
        ttk.Button(top, text=tr("Экспорт/импорт строк"), command=self.export_import).pack(side="right", padx=(0, 8))

        bar2 = ttk.Frame(self)
        bar2.pack(fill="x", padx=8, pady=(0, 2))
        ttk.Button(bar2, text=tr("Перевод не требуется"), command=self.mark_skip_selected).pack(side="left")
        ttk.Button(bar2, text=tr("Переведено корректно"), command=self.mark_confirm_selected).pack(side="left", padx=(8, 0))
        ttk.Button(bar2, text=tr("Снять отметку"), command=self.unmark_selected).pack(side="left", padx=(8, 0))
        ttk.Button(bar2, text=tr("Отмена последней правки"), command=self.undo_last).pack(side="left", padx=(8, 0))
        ttk.Label(
            bar2,
            text=tr("Выделите строки (Ctrl/Shift — несколько). Правый щелчок — то же меню."),
        ).pack(side="left", padx=(12, 0), fill="x", expand=True)
        self.info = ttk.Label(bar2, text="", anchor="e")
        self.info.pack(side="right", padx=(8, 0))

        cols = ("file", "who", "src", "tr", "note")
        titles = (tr("Файл"), tr("Говорящий"), tr("Оригинал строки"),
                  tr("Перевод (двойной щелчок — править)"), tr("Замечание"))
        self.tree = VariableRows(self, cols, titles, self.sort_by,
                                 self.on_double, self.on_right_click)
        self.tree.pack(fill="both", expand=True, padx=8, pady=6)
        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label=tr("Переведено корректно"), command=self.mark_confirm_selected)
        self.menu.add_command(label=tr("Перевод не требуется"), command=self.mark_skip_selected)
        self.menu.add_command(label=tr("Снять отметку"), command=self.unmark_selected)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.reload()

    # ---- данные ---------------------------------------------------------
    def reload(self):
        self.rows = editor_store.scan(self.lang_dir, dest_code=self.dest_code)
        files = sorted({r["rel"] for r in self.rows})
        self.file_rel_by_display = {
            editor_store.display_path(self.lang_folder, rel): rel for rel in files
        }
        self.file_combo.configure(values=[self.ALL] + [
            editor_store.display_path(self.lang_folder, f) for f in files])
        self.refresh()

    def pending_count(self):
        return (len(self.edits) + len(self.skips) + len(self.unskips)
                + len(self.confirms) + len(self.unconfirms))

    def eff_manual(self, row):
        """Строка сейчас защищена как «переведена вручную / корректно» (с
        учётом ещё не применённых изменений)."""
        k = _kof(row)
        if k in self.edits or k in self.confirms:
            return True
        return row["manual"] and k not in self.unconfirms and k not in self.skips

    def eff_skip(self, row):
        """Строка сейчас числится «перевод не требуется» (с учётом ещё не
        применённых отметок)."""
        k = _kof(row)
        return k in self.skips or (row["skip"] and k not in self.unskips)

    def shown_translation(self, row):
        k = _kof(row)
        if k in self.edits:
            return self.edits[k]
        if k in self.skips:
            return row["orig"]
        return row["cur"]

    def match(self, row, needle, only_file):
        mode = self.filter_var.get()
        k = _kof(row)
        edited = k in self.edits
        skip = self.eff_skip(row)
        manual = self.eff_manual(row)
        if mode == self.F["Не переведённые"] and not ((row["raw_untranslated"] and not skip and not manual)
                                               or edited):
            return False
        if mode == self.F["Правленные вручную"] and not manual:
            return False
        if mode == self.F["Перевод не требуется"] and not skip:
            return False
        if mode == self.F["Подозрительные"] and not (row["suspicious"] and not edited and not skip
                                              and not manual):
            return False
        if mode == self.F["Имена"] and not editor_store.is_names_rel(row["rel"]):
            return False
        if mode == self.F["Система"] and not editor_store.is_system_rel(row["rel"]):
            return False
        if only_file != self.ALL and self.file_rel_by_display.get(only_file) != row["rel"]:
            return False
        if needle:
            hay = (row["rel"] + " " + row["orig"] + " " + self.shown_translation(row)).lower()
            if needle not in hay:
                return False
        return True

    def refresh(self):
        self.tree.clear()
        self.iid_row = {}
        needle = self.search.get().strip().lower()
        only_file = self.file_var.get()
        shown = total = 0
        ordered = self.rows
        if self.sort_column:
            col_index = {"file": 0, "who": 1, "src": 2, "tr": 3, "note": 4}[self.sort_column]
            ordered = sorted(self.rows, key=lambda row: str(self.values_of(row)[col_index]).casefold(),
                             reverse=self.sort_reverse)
        matched = []
        for row in ordered:
            if not self.match(row, needle, only_file):
                continue
            total += 1
            if len(matched) < MAX_ROWS:
                matched.append(row)
        for row in matched:
            iid = str(len(self.iid_row))
            self.tree.insert_row(iid, self.values_of(row), tags=self.tags_of(row))
            self.iid_row[iid] = row
            shown += 1
        self.tree.finish_rows()
        if self.sort_column:
            self.tree.set_sort_indicator(self.sort_column, "desc" if self.sort_reverse else "asc")
        else:
            self.tree.set_sort_indicator(None, None)
        self.info_base = tr("Строк: {0}{1}").format(
            total,
            tr(" (показаны первые {0} — уточните фильтр или поиск)").format(MAX_ROWS) if total > shown else "",
        )
        self.update_info()

    def sort_by(self, column):
        if self.sort_column == column:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_column = column
            self.sort_reverse = False
        self.refresh()

    def _schedule_data_refresh(self):
        if self._data_refresh_after is not None:
            self.after_cancel(self._data_refresh_after)
        self._data_refresh_after = self.after(180, self._run_data_refresh)

    def _run_data_refresh(self):
        self._data_refresh_after = None
        if self.winfo_exists():
            self.refresh()

    def refresh_keep_scroll(self):
        pos = self.tree.yview()[0]
        self.refresh()
        self.tree.yview_moveto(pos)

    def values_of(self, row):
        k = _kof(row)
        if k in self.edits and k in self.import_notes:
            note = tr("Импорт: {0}").format(self.import_notes[k])
        elif k in self.edits or k in self.skips or k in self.confirms:
            note = ""
        else:
            note = row["note"]
        return (
            editor_store.display_path(self.lang_folder, row["rel"]),
            row["who"],
            row["orig"],
            self.shown_translation(row),
            note,
        )

    def tags_of(self, row):
        if _kof(row) in self.edits or _kof(row) in self.confirms:
            return ("edited",)
        if self.eff_skip(row):
            return ("skipped",)
        return ()

    # ---- правка ---------------------------------------------------------
    def on_double(self, iid):
        if iid not in self.iid_row:
            return
        row = self.iid_row[iid]
        ent = self.tree.edit_widget(iid, 3)
        if ent is None:
            return
        ent.focus_set()
        ent.icursor("end")

        def commit(_e=None):
            if not ent.winfo_exists():
                return
            value = ent.get()
            ent.destroy()
            if value.strip() == self.shown_translation(row).strip():
                return
            inner, error = editor_store.normalize(value)
            if error:
                messagebox.showerror(tr("Редактор переводов"), error)
                return
            problems = core.tag_problems(row["orig"], inner)
            if problems and not messagebox.askyesno(
                tr("Редактор переводов"),
                tr("Теги и подстановки в переводе не совпадают с оригиналом:\n\n- {0}\n\n"
                "Игра может отобразить строку неправильно или выдать ошибку. "
                "Всё равно сохранить?").format("\n- ".join(problems)),
            ):
                return
            k = _kof(row)
            self.push_history()
            self.edits[k] = inner
            self.confirms.discard(k)
            # Правка отменяет отметку «перевод не требуется» (и ещё не
            # применённую, и уже сохранённую).
            self.skips.discard(k)
            if row["skip"]:
                self.unskips.add(k)
            self.tree.update_row(iid, self.values_of(row), tags=self.tags_of(row))
            self.update_info()

        ent.bind("<Return>", commit)
        ent.bind("<Escape>", lambda _e: ent.destroy())
        ent.bind("<FocusOut>", commit)

    # ---- «Перевод не требуется» ---------------------------------------------
    def on_right_click(self, event, iid):
        if iid and iid not in self.tree.selection():
            self.tree.selection_set(iid)
        if self.tree.selection():
            self.menu.tk_popup(event.x_root, event.y_root)

    def selected_rows(self):
        return [self.iid_row[i] for i in self.tree.selection() if i in self.iid_row]

    def mark_skip_selected(self):
        rows = self.selected_rows()
        if not rows:
            messagebox.showinfo(tr("Редактор переводов"), tr("Сначала выделите одну или несколько строк."))
            return
        replaced = [
            r for r in rows
            if _kof(r) in self.edits
            or r["cur"].strip() not in ("", r["orig"].strip())
        ]
        if replaced and not messagebox.askyesno(
            tr("Редактор переводов"),
            tr("У {0} из выбранных строк уже есть перевод (или несохранённая правка). "
            "Если отметить их как «Перевод не требуется», вместо перевода "
            "в файл будет записан оригинал. Продолжить?").format(len(replaced)),
        ):
            return
        self.push_history()
        for row in rows:
            k = _kof(row)
            self.edits.pop(k, None)
            self.confirms.discard(k)
            self.unskips.discard(k)
            if not row["skip"]:
                self.skips.add(k)
        self.refresh_keep_scroll()

    def mark_confirm_selected(self):
        """«Переведено корректно»: текст не меняется, строка защищается как
        переведённая вручную (и уходит из «Подозрительных»/«Не переведённых»)."""
        rows = self.selected_rows()
        if not rows:
            messagebox.showinfo(tr("Редактор переводов"), tr("Сначала выделите одну или несколько строк."))
            return
        self.push_history()
        for row in rows:
            k = _kof(row)
            self.skips.discard(k)
            if row["skip"]:
                self.unskips.add(k)
            self.unconfirms.discard(k)
            if not row["manual"]:
                self.confirms.add(k)
        self.refresh_keep_scroll()

    def unmark_selected(self):
        rows = self.selected_rows()
        if not rows:
            messagebox.showinfo(tr("Редактор переводов"), tr("Сначала выделите одну или несколько строк."))
            return
        self.push_history()
        for row in rows:
            k = _kof(row)
            self.skips.discard(k)
            if row["skip"]:
                self.unskips.add(k)
            self.confirms.discard(k)
            if row["manual"]:
                self.unconfirms.add(k)
        self.refresh_keep_scroll()

    # ---- отмена последней правки ------------------------------------------
    def push_history(self):
        """Запоминает состояние ещё не применённых изменений — перед
        каждым новым действием (правка, отметка, снятие отметки)."""
        self.history.append((dict(self.edits), set(self.skips), set(self.unskips),
                             set(self.confirms), set(self.unconfirms)))

    def undo_last(self):
        if not self.history:
            messagebox.showinfo(
                tr("Редактор переводов"),
                tr("Нечего отменять: отменяются только ещё не применённые правки."))
            return
        (self.edits, self.skips, self.unskips,
         self.confirms, self.unconfirms) = self.history.pop()
        self.refresh_keep_scroll()

    def update_info(self):
        text = self.info_base
        if self.pending_count():
            text += tr("   Изменено, но не применено: {0}").format(self.pending_count())
        self.info.configure(text=text)

    # ---- экспорт / импорт строк -------------------------------------------
    def export_import(self):
        choice = self._ask_export_import()
        if choice == "export":
            self.do_export()
        elif choice == "import":
            self.do_import()
        elif choice == "export_xlsx":
            self.do_export_xlsx()
        elif choice == "import_xlsx":
            self.do_import_xlsx()

    def _ask_export_import(self):
        result = {"v": None}
        dlg = tk.Toplevel(self)
        dlg.title(tr("Экспорт/импорт строк"))
        dlg.transient(self)
        dlg.resizable(False, False)
        ttk.Label(
            dlg, justify="left", wraplength=480,
            text=tr("Экспорт в .txt включает промпт и формат для нейросети. XLSX содержит те же строки "
                    "на листе Translations, а промпт — на листе Prompt. Импорт обоих форматов "
                    "записывает прошедшие проверку строки в игру; остальные остаются в редакторе."),
        ).pack(padx=16, pady=(14, 10), anchor="w")

        def pick(v):
            result["v"] = v
            dlg.destroy()

        ttk.Button(dlg, text=tr("Экспортировать строки в .txt"), command=lambda: pick("export")).pack(
            fill="x", padx=16, pady=3)
        ttk.Button(dlg, text=tr("Импортировать переведённый .txt"), command=lambda: pick("import")).pack(
            fill="x", padx=16, pady=3)
        ttk.Button(dlg, text=tr("Экспортировать строки в .XLSX"), command=lambda: pick("export_xlsx")).pack(
            fill="x", padx=16, pady=3)
        ttk.Button(dlg, text=tr("Импортировать переведённый .XLSX"), command=lambda: pick("import_xlsx")).pack(
            fill="x", padx=16, pady=3)
        ttk.Button(dlg, text=tr("Отмена"), command=dlg.destroy).pack(fill="x", padx=16, pady=(8, 14))
        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        dlg.update_idletasks()
        dlg.grab_set()
        self.wait_window(dlg)
        return result["v"]

    def do_export(self):
        entries = editor_store.export_entries(self.rows)
        if not entries:
            messagebox.showinfo(
                tr("Экспорт/импорт строк"),
                tr("Нечего экспортировать: в группах «Подозрительные» и «Не переведённые» нет строк."))
            return
        prompt_text, src_code, dest_code = (None, None, self.dest_code)
        if self.prompt_loader:
            try:
                prompt_text, src_code, dest_code = self.prompt_loader()
            except Exception as e:
                self.log(tr("Не удалось получить промпт для экспорта: {0}").format(e))
        text = editor_store.build_export_text(
            entries, prompt_text,
            prompts.language_name(src_code) if src_code else None,
            prompts.language_name(dest_code) if dest_code else None)
        path = editor_store.export_file_path(self.export_dir, self.lang_dir)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        except Exception as e:
            messagebox.showerror(tr("Экспорт/импорт строк"), tr("Не удалось сохранить файл: {0}").format(e))
            return
        self.log(tr("Экспорт строк: {0} записей -> {1}").format(len(entries), path))
        note = "" if prompt_text else "\n\n" + tr(
            "Внимание: выбранный в главном окне промпт не найден — в файле только пояснение формата.")
        messagebox.showinfo(
            tr("Экспорт/импорт строк"),
            tr("Экспортировано записей: {0} (одинаковые оригиналы одного говорящего — один раз).\n"
               "Файл: {1}\n\nЗаполните переводы в файле и импортируйте его обратно этой же кнопкой.").format(
                   len(entries), path) + note)

    def do_import(self):
        path = filedialog.askopenfilename(
            parent=self, title=tr("Выберите переведённый .txt"), initialdir=self.export_dir,
            filetypes=[(tr("Текстовые файлы"), "*.txt"), (tr("Все файлы"), "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                text = f.read()
        except Exception as e:
            messagebox.showerror(tr("Экспорт/импорт строк"), tr("Не удалось прочитать файл: {0}").format(e))
            return
        entries = editor_store.parse_import_text(text)
        self._import_entries(entries, path)

    def do_export_xlsx(self):
        entries = editor_store.export_entries(self.rows)
        if not entries:
            messagebox.showinfo(
                tr("Экспорт/импорт строк"),
                tr("Нечего экспортировать: в группах «Подозрительные» и «Не "
                   "переведённые» нет строк."))
            return
        initial = {}
        for row in self.rows:
            if row["manual"] or row["skip"] or not (row["untranslated"] or row["suspicious"]):
                continue
            key = (row["who"], row["orig"].strip())
            value = self.shown_translation(row).strip()
            initial[key] = "" if value == row["orig"].strip() else value
        prompt_text, _src_code, _dest_code = (None, None, self.dest_code)
        if self.prompt_loader:
            try:
                prompt_text, _src_code, _dest_code = self.prompt_loader()
            except Exception as e:
                self.log(tr("Не удалось получить промпт для экспорта: {0}").format(e))
        base_path = editor_store.export_file_path(self.export_dir, self.lang_dir)
        path = os.path.splitext(base_path)[0] + ".xlsx"
        try:
            xlsx_transfer.write(path, entries, initial, prompt_text=prompt_text)
        except Exception as e:
            messagebox.showerror(tr("Экспорт/импорт строк"), tr("Не удалось сохранить файл: {0}").format(e))
            return
        self.log(tr("Экспорт строк: {0} записей -> {1}").format(len(entries), path))
        note = "" if prompt_text else "\n\n" + tr(
            "Внимание: выбранный в главном окне промпт не найден — в файле только пояснение формата.")
        messagebox.showinfo(
            tr("Экспорт/импорт строк"),
            tr("Экспортировано записей: {0} (одинаковые оригиналы одного говорящего — один раз).\n"
               "Файл: {1}\n\nЗаполните переводы в файле и импортируйте его обратно этой же кнопкой.").format(
                   len(entries), path) + note)

    def do_import_xlsx(self):
        path = filedialog.askopenfilename(
            parent=self, title=tr("Выберите файл .XLSX"), initialdir=self.export_dir,
            filetypes=[(tr("Книги Excel"), "*.xlsx"), (tr("Все файлы"), "*.*")])
        if not path:
            return
        try:
            entries = xlsx_transfer.read(path)
        except Exception as e:
            messagebox.showerror(tr("Экспорт/импорт строк"), tr("Не удалось прочитать файл: {0}").format(e))
            return
        self._import_entries(entries, path)

    def _import_entries(self, entries, path):
        if not entries:
            messagebox.showerror(
                tr("Экспорт/импорт строк"),
                tr("В файле не найдено ни одной строки с оригиналом и переводом."))
            return
        res = editor_store.evaluate_import(self.rows, entries, self.dest_code)
        applied = 0
        if res["edits"]:
            try:
                applied = editor_store.write_translations(self.lang_dir, res["edits"], log=self.log)
            except Exception as e:
                messagebox.showerror(tr("Экспорт/импорт строк"), tr("Не удалось записать переводы: {0}").format(e))
                return
        kept = 0
        if res["kept"]:
            self.push_history()
            for k, (inner, reason) in res["kept"].items():
                if inner is not None:
                    self.edits[k] = inner
                    self.import_notes[k] = reason
                    self.skips.discard(k)
                    self.confirms.discard(k)
                    kept += 1
        self.log(tr("Импорт строк: записано в игру — {0}, оставлено в редакторе — {1}, не найдено — {2}, "
                    "пустых — {3}.").format(applied, kept, res["not_found"], res["empty"]))
        self.reload()
        messagebox.showinfo(
            tr("Экспорт/импорт строк"),
            tr("Импорт завершён.\n\nПрошли проверки и записаны в файлы игры: {0}.\nНе прошли проверки — "
               "остались в редакторе с переводом из файла (проверьте, исправьте и нажмите «Применить»; причина "
               "в столбце «Замечание»): {1}.\nНе найдены в редакторе (оригинал в файле изменён или строка "
               "уже переведена): {2}.\nС пустым переводом: {3}.").format(
                   applied, kept, res["not_found"], res["empty"]))

    # ---- применение -------------------------------------------------------
    def apply(self):
        if not self.pending_count():
            messagebox.showinfo(tr("Редактор переводов"), tr("Нет изменений для применения."))
            return True
        by_file = {}
        for (rel, key), inner in self.edits.items():
            by_file.setdefault(rel, {})[key] = inner
        try:
            n_edit = editor_store.apply_edits(self.lang_dir, by_file, log=self.log) if self.edits else 0
            n_skip = editor_store.mark_skip(self.lang_dir, _group(self.skips), log=self.log) if self.skips else 0
            n_unskip = editor_store.unmark_skip(self.lang_dir, _group(self.unskips)) if self.unskips else 0
            n_conf = editor_store.mark_confirmed(self.lang_dir, _group(self.confirms)) if self.confirms else 0
            n_unconf = editor_store.unmark_manual(self.lang_dir, _group(self.unconfirms)) if self.unconfirms else 0
        except Exception as e:
            messagebox.showerror(tr("Редактор переводов"), tr("Не удалось применить изменения: {0}").format(e))
            return False
        self.log(
            tr("Редактор переводов: переведено вручную — {0}, отмечено «Перевод не "
            "требуется» — {1}, снято отметок — {2}, подтверждено «Переведено "
            "корректно» — {3}, снято защит — {4}. Защищённые строки не "
            "перезаписываются при следующем автопереводе.").format(
                n_edit, n_skip, n_unskip, n_conf, n_unconf))
        self.edits = {}
        self.skips = set()
        self.unskips = set()
        self.confirms = set()
        self.unconfirms = set()
        self.import_notes = {}
        self.history = []     # применённое откатить кнопкой нельзя
        self.reload()
        parts = []
        if n_edit:
            parts.append(tr("записано переводов: {0}").format(n_edit))
        if n_skip:
            parts.append(tr("отмечено «Перевод не требуется»: {0}").format(n_skip))
        if n_unskip:
            parts.append(tr("снято отметок: {0}").format(n_unskip))
        if n_conf:
            parts.append(tr("подтверждено как корректное: {0}").format(n_conf))
        if n_unconf:
            parts.append(tr("снято защит: {0}").format(n_unconf))
        messagebox.showinfo(
            tr("Редактор переводов"),
            tr("Готово: {0}.\nСтроки с ручным переводом и с отметкой «Перевод не "
            "требуется» защищены от перезаписи при следующем автопереводе.").format(
                "; ".join(parts) if parts else tr("изменений не потребовалось")))
        return True

    def on_close(self):
        if self.pending_count():
            answer = messagebox.askyesnocancel(
                tr("Редактор переводов"), tr("Есть изменения, которые не применены. Применить их перед закрытием?"))
            if answer is None:
                return
            if answer and not self.apply():
                return
        if self.on_geometry_save:
            self.on_geometry_save(self.winfo_width(), self.winfo_height())
        self.destroy()
