# -*- coding: utf-8 -*-
"""
renpy_save_gui — интерфейс редактора сохранений Ren'Py (Tkinter).

Подключение в основную программу (нужны три файла рядом: renpy_save_core.py,
renpy_save_cheats.py, renpy_save_gui.py):

    from renpy_save_gui import open_save_picker
    ttk.Button(frame, text="Открыть редактор сохранений",
               command=lambda: open_save_picker(root, game_dir_var.get()))

Основные функции:
    open_save_picker(parent, game_dir) — окно выбора: последнее ручное / автосохранение / список
    open_editor(parent, path)          — сразу открыть файл в редакторе
"""
import base64
import os
import time
import tkinter as tk
from tkinter import ttk as _ttk, filedialog, messagebox as _messagebox
from i18n import tr


class _TranslatedTtk:
    """Локальная обёртка ttk: весь текст, переданный виджетам редактора,
    проходит через общую локализацию главной программы."""
    _TEXT_WIDGETS = {"Button", "Checkbutton", "Label", "LabelFrame", "Radiobutton"}

    def __init__(self, module):
        self._module = module

    def __getattr__(self, name):
        item = getattr(self._module, name)
        if name not in self._TEXT_WIDGETS:
            return item
        def make(*args, **kwargs):
            if isinstance(kwargs.get("text"), str):
                kwargs["text"] = tr(kwargs["text"])
            return item(*args, **kwargs)
        return make


class _TranslatedMessageBox:
    _PREFIXES = (
        "Некорректное значение:\n", "Не удалось открыть файл:\n",
        "Не удалось сохранить файл:\n", "Не удалось изменить значение:\n",
        "Не удалось добавить: ", "Не удалось удалить: ",
        "Не удалось вернуть значение:\n",
    )

    @staticmethod
    def _message(text):
        translated = tr(text)
        if translated != text:
            return translated
        for prefix in _TranslatedMessageBox._PREFIXES:
            if text.startswith(prefix):
                return tr(prefix) + text[len(prefix):]
        return text

    def __getattr__(self, name):
        item = getattr(_messagebox, name)
        def show(title, message, *args, **kwargs):
            return item(tr(title), self._message(message), *args, **kwargs)
        return show


ttk = _TranslatedTtk(_ttk)
messagebox = _TranslatedMessageBox()

try:
    from . import renpy_save_core as core
    from . import renpy_save_cheats as cheats
except ImportError:
    import renpy_save_core as core
    import renpy_save_cheats as cheats

APP_TITLE = "Редактор сохранений Ren'Py"
MAX_SEARCH_DEPTH = 8
KIND_TITLES = {"manual": "Ручное", "auto": "Авто", "quick": "Быстрое"}
CONF_TITLES = {"high": "точно", "mid": "вероятно", "unknown": "?"}


def fmt_time(ts):
    return time.strftime("%d.%m.%Y %H:%M:%S", time.localtime(ts))


def make_photo(png_bytes, target_width):
    """PNG → PhotoImage с уменьшением до ~target_width; None при ошибке."""
    try:
        img = tk.PhotoImage(data=base64.b64encode(png_bytes))
        k = max(1, round(img.width() / float(target_width)))
        return img.subsample(k) if k > 1 else img
    except Exception:
        return None


def path_label(path):
    parts = list(path)
    if parts and parts[0] == "store":
        parts = parts[1:]
    return " › ".join(str(p) for p in parts)


# =============================================================================
#  Диалог значения
# =============================================================================
class ValueDialog(tk.Toplevel):
    """Ввод значения (и ключа, если with_key). Для bool — переключатель True/False."""

    def __init__(self, master, title, value=None, with_key=False):
        super().__init__(master)
        self.title(tr(title))
        self.transient(master)
        self.result = None
        self.with_key = with_key

        frm = ttk.Frame(self, padding=12)
        frm.pack(fill="both", expand=True)
        frm.columnconfigure(1, weight=1)
        row = 0
        self.key_var = tk.StringVar()
        self.ktype_var = tk.StringVar(value="str")
        self.key_entry = None
        if with_key:
            ttk.Label(frm, text="Ключ:").grid(row=row, column=0, sticky="w", pady=3)
            kf = ttk.Frame(frm)
            kf.grid(row=row, column=1, sticky="ew", pady=3)
            ttk.Combobox(kf, textvariable=self.ktype_var, values=["str", "int"],
                         width=6, state="readonly").pack(side="left")
            self.key_entry = ttk.Entry(kf, textvariable=self.key_var, width=34)
            self.key_entry.pack(side="left", padx=(6, 0), fill="x", expand=True)
            row += 1

        ttk.Label(frm, text="Тип:").grid(row=row, column=0, sticky="w", pady=3)
        tname = core.type_name(value) if value is not None else "None"
        if tname not in core.TYPES:
            tname = "str"
        self.type_var = tk.StringVar(value=tname)
        cb = ttk.Combobox(frm, textvariable=self.type_var, values=core.TYPES,
                          width=10, state="readonly")
        cb.grid(row=row, column=1, sticky="w", pady=3)
        cb.bind("<<ComboboxSelected>>", self._type_changed)
        row += 1

        ttk.Label(frm, text="Значение:").grid(row=row, column=0, sticky="nw", pady=3)
        holder = ttk.Frame(frm)
        holder.grid(row=row, column=1, sticky="nsew", pady=3)
        frm.rowconfigure(row, weight=1)
        self.text = tk.Text(holder, width=52, height=6, wrap="word", undo=True)
        self.bool_var = tk.StringVar(value="True" if value is True else "False")
        self.bool_frame = ttk.Frame(holder)
        ttk.Radiobutton(self.bool_frame, text="True (включено)", value="True",
                        variable=self.bool_var).pack(anchor="w", pady=2)
        ttk.Radiobutton(self.bool_frame, text="False (выключено)", value="False",
                        variable=self.bool_var).pack(anchor="w", pady=2)
        if value is not None and not isinstance(value, bool):
            self.text.insert("1.0", str(value))
        row += 1
        self._show_editor()

        bf = ttk.Frame(frm)
        bf.grid(row=row, column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(bf, text="OK (Ctrl+Enter)", command=self._ok).pack(side="left", padx=4)
        ttk.Button(bf, text="Отмена", command=self.destroy).pack(side="left")

        self.bind("<Control-Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())
        try:
            if master.winfo_viewable():
                self.wait_visibility()
                self.grab_set()
        except tk.TclError:
            pass
        (self.key_entry or self.text).focus_set()
        self.geometry("+%d+%d" % (master.winfo_rootx() + 80, master.winfo_rooty() + 80))
        self.wait_window(self)

    def _show_editor(self):
        self.text.pack_forget()
        self.bool_frame.pack_forget()
        if self.type_var.get() == "bool":
            self.bool_frame.pack(anchor="w")
        else:
            self.text.pack(fill="both", expand=True)

    def _type_changed(self, _e=None):
        t = self.type_var.get()
        cur = self.text.get("1.0", "end-1c").strip()
        if t == "None":
            self.text.delete("1.0", "end")
        elif t in ("int", "float"):
            try:
                float(cur.replace(",", "."))
            except ValueError:
                self.text.delete("1.0", "end")
                self.text.insert("1.0", "0")
        self._show_editor()

    def _ok(self):
        try:
            if self.type_var.get() == "bool":
                value = self.bool_var.get() == "True"
            else:
                value = core.parse_value(self.type_var.get(), self.text.get("1.0", "end-1c"))
            key = None
            if self.with_key:
                k = self.key_var.get()
                if k == "":
                    raise ValueError("Ключ не может быть пустым")
                key = int(k) if self.ktype_var.get() == "int" else k
        except ValueError as e:
            messagebox.showerror(APP_TITLE, "Некорректное значение:\n%s" % e, parent=self)
            return
        self.result = {"key": key, "value": value}
        self.destroy()


# =============================================================================
#  Окно редактора
# =============================================================================
class Node:
    __slots__ = ("key", "obj", "parent", "loaded", "iid")

    def __init__(self, key, obj, parent):
        self.key = key
        self.obj = obj
        self.parent = parent
        self.loaded = False
        self.iid = ""


NO_QUERY = ("", "")


class EditorWindow(tk.Toplevel):
    def __init__(self, master, path, history=None, rules=None):
        super().__init__(master)
        self.withdraw()
        self.history = history or core.EditHistory()
        self.rules = rules or cheats.CheatRules()
        self.doc = None
        self.root_obj = None
        self.rootnode = None
        self.nodes = {}
        self.edits = {}            # path_key -> {"path", "orig", "edited"}
        self.edit_iids = {}
        self.cheat_items = {}
        self.dirty = False
        self.changes = 0
        self.sort_col = None
        self.sort_rev = False
        self.cheat_sort_col = None
        self.cheat_sort_rev = False
        self.main_stale = False
        self.cheats_stale = False
        self._after = None
        self._muted = False
        self._shot = None
        self._tip_shown = False

        self.name_var = tk.StringVar()
        self.value_var = tk.StringVar()
        self.hide_private = tk.BooleanVar(value=True)
        self.cheat_name_q = tk.StringVar()
        self.cheat_value_q = tk.StringVar()
        self.cheat_unknown = tk.BooleanVar(value=False)

        self.build_ui()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        if not self.load(path):
            self.destroy()
            return
        self.deiconify()

    # ------------------------------------------------------------------ UI
    def build_ui(self):
        self.geometry("1280x740")
        self.minsize(950, 520)
        style = ttk.Style(self)
        style.configure("Treeview", rowheight=24)
        # Более заметные вкладки редактора, без смены глобальной темы Tk.
        style.configure("SaveEditor.TNotebook.Tab", padding=(20, 9),
                        font=("TkDefaultFont", 10, "bold"))
        style.map("SaveEditor.TNotebook.Tab",
                  foreground=[("selected", "#17365d"), ("!selected", "#344054")],
                  background=[("selected", "#dbeafe"), ("!selected", "#e9edf3")])

        tb = ttk.Frame(self, padding=(8, 6))
        tb.pack(fill="x")
        ttk.Button(tb, text="Открыть другой файл…", command=self.open_other).pack(side="left")
        ttk.Button(tb, text="Сохранить (Ctrl+S)", command=self.save).pack(side="left", padx=6)
        ttk.Button(tb, text="Сохранить как…", command=self.save_as).pack(side="left")

        self.status = tk.StringVar()
        ttk.Label(self, textvariable=self.status, relief="sunken", anchor="w",
                  padding=(6, 2)).pack(side="bottom", fill="x")

        pw = ttk.PanedWindow(self, orient="horizontal")
        pw.pack(fill="both", expand=True, padx=8, pady=(0, 6))

        self.nb = ttk.Notebook(pw, style="SaveEditor.TNotebook")
        pw.add(self.nb, weight=5)
        self.nb.add(self._build_main_tab(self.nb), text=tr("Все данные"))
        self.nb.add(self._build_cheats_tab(self.nb), text=tr("Читы"))
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.on_tab_changed())

        right = ttk.Frame(pw)
        pw.add(right, weight=2)
        info = ttk.LabelFrame(right, text="О сохранении", padding=8)
        info.pack(fill="x")
        self.shot_label = ttk.Label(info)
        self.shot_label.pack(anchor="w")
        bg = ttk.Style().lookup("TFrame", "background") or "#f0f0f0"
        self.info = tk.Text(info, width=34, height=7, wrap="word", relief="flat",
                            state="disabled", background=bg)
        self.info.pack(fill="x", pady=(6, 0))

        edf = ttk.LabelFrame(right, text="Мои правки (можно откатить)", padding=6)
        edf.pack(fill="both", expand=True, pady=(8, 0))
        self.edit_tree = ttk.Treeview(edf, columns=("orig", "now"), height=8)
        self.edit_tree.heading("#0", text=tr("Переменная"))
        self.edit_tree.heading("orig", text=tr("Было"))
        self.edit_tree.heading("now", text=tr("Стало"))
        self.edit_tree.column("#0", width=150, minwidth=80)
        self.edit_tree.column("orig", width=70, minwidth=40)
        self.edit_tree.column("now", width=70, minwidth=40)
        self.edit_tree.pack(fill="both", expand=True)
        self.edit_tree.bind("<Double-1>", lambda e: self.revert_selected_edit())
        ebf = ttk.Frame(edf)
        ebf.pack(fill="x", pady=(6, 0))
        ttk.Button(ebf, text="Откатить выбранное", command=self.revert_selected_edit).pack(side="left")
        ttk.Button(ebf, text="Откатить все", command=self.revert_all_edits).pack(side="left", padx=6)

        self.bind("<Control-s>", lambda e: self.save())
        self.bind("<Control-f>", lambda e: self.name_entry.focus_set())

    def _build_main_tab(self, parent):
        main = ttk.Frame(parent, padding=(0, 6, 0, 0))
        bar = ttk.Frame(main)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Label(bar, text="Имя:").pack(side="left")
        self.name_entry = ttk.Entry(bar, textvariable=self.name_var, width=20)
        self.name_entry.pack(side="left", padx=(4, 10))
        ttk.Label(bar, text="Значение:").pack(side="left")
        ttk.Entry(bar, textvariable=self.value_var, width=20).pack(side="left", padx=(4, 6))
        ttk.Button(bar, text="Сброс", width=7, command=self.reset_search).pack(side="left")
        ttk.Checkbutton(bar, text="Скрывать служебные (_имя)", variable=self.hide_private,
                        command=lambda: self.rebuild(keep_open=True)).pack(side="left", padx=10)
        ttk.Button(bar, text="Переключить True/False",
                   command=self.toggle_selected).pack(side="left")
        self.name_var.trace_add("write", self.schedule_rebuild)
        self.value_var.trace_add("write", self.schedule_rebuild)

        wrap = ttk.Frame(main)
        wrap.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(wrap, columns=("type", "value"), selectmode="browse")
        self.tree.column("#0", width=280, minwidth=120)
        self.tree.column("type", width=110, minwidth=60, stretch=False)
        self.tree.column("value", width=420, minwidth=100)
        self.tree.tag_configure("edited", background="#fff3bf")
        self.update_headings()
        ys = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(wrap, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        wrap.rowconfigure(0, weight=1)
        wrap.columnconfigure(0, weight=1)

        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label=tr("Изменить значение"), command=self.edit_selected)
        self.menu.add_command(label=tr("Переключить True/False"), command=self.toggle_selected)
        self.menu.add_command(label=tr("Вернуть исходное значение"), command=self.revert_selected_node)
        self.menu.add_separator()
        self.menu.add_command(label=tr("Добавить элемент…"), command=self.add_item)
        self.menu.add_command(label=tr("Удалить"), command=self.delete_selected)
        self.menu.add_separator()
        self.menu.add_command(label=tr("Копировать значение"), command=lambda: self.copy_selected("value"))
        self.menu.add_command(label=tr("Копировать имя"), command=lambda: self.copy_selected("name"))

        t = self.tree
        t.bind("<<TreeviewOpen>>", self.on_open)
        t.bind("<Double-1>", self.on_double)
        t.bind("<Return>", self.edit_selected)
        t.bind("<Delete>", self.delete_selected)
        t.bind("<Button-3>", self.popup)
        t.bind("<Button-2>", self.popup)
        return main

    def _build_cheats_tab(self, parent):
        tab = ttk.Frame(parent, padding=(0, 6, 0, 0))
        top = ttk.Frame(tab)
        top.pack(fill="x", pady=(0, 4))
        ttk.Label(top, text="Переменная:").pack(side="left")
        self.cheat_name_entry = ttk.Entry(top, textvariable=self.cheat_name_q, width=20)
        self.cheat_name_entry.pack(side="left", padx=(4, 12))
        ttk.Label(top, text="Значение:").pack(side="left")
        self.cheat_value_entry = ttk.Entry(top, textvariable=self.cheat_value_q, width=18)
        self.cheat_value_entry.pack(side="left", padx=(4, 8))
        ttk.Button(top, text="Сброс", width=7,
                   command=self.reset_cheat_search).pack(side="left", padx=(0, 10))
        ttk.Checkbutton(top, text="Показывать неопознанные числа",
                        variable=self.cheat_unknown,
                        command=self.refresh_cheats).pack(side="left")
        self.cheat_name_q.trace_add("write", lambda *a: self.refresh_cheats())
        self.cheat_value_q.trace_add("write", lambda *a: self.refresh_cheats())

        quick = ttk.Frame(tab)
        quick.pack(fill="x", pady=6)
        ttk.Label(quick, text="Выбранные:").pack(side="left")
        for label, fn in (("+10", lambda v: v + 10), ("+100", lambda v: v + 100),
                          ("+1000", lambda v: v + 1000), ("×2", lambda v: v * 2),
                          ("×10", lambda v: v * 10)):
            ttk.Button(quick, text=label, width=6,
                       command=lambda f=fn: self.cheat_apply(f)).pack(side="left", padx=2)
        ttk.Button(quick, text="Задать…", command=self.cheat_set).pack(side="left", padx=(8, 2))
        ttk.Button(quick, text="Переключить", command=self.cheat_toggle).pack(side="left", padx=2)
        ttk.Button(quick, text="Откатить", command=self.cheat_revert).pack(side="left", padx=2)

        wrap = ttk.Frame(tab)
        wrap.pack(fill="both", expand=True)
        self.cheat_tree = ttk.Treeview(wrap, columns=("conf", "value"), selectmode="extended")
        self.update_cheat_headings()
        self.cheat_tree.column("#0", width=320, minwidth=150)
        self.cheat_tree.column("conf", width=90, minwidth=60, stretch=False)
        self.cheat_tree.column("value", width=200, minwidth=80)
        self.cheat_tree.tag_configure("edited", background="#fff3bf")
        self.cheat_tree.tag_configure("group", font=("TkDefaultFont", 9, "bold"))
        ys = ttk.Scrollbar(wrap, orient="vertical", command=self.cheat_tree.yview)
        self.cheat_tree.configure(yscrollcommand=ys.set)
        self.cheat_tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        wrap.rowconfigure(0, weight=1)
        wrap.columnconfigure(0, weight=1)
        self.cheat_tree.bind("<Double-1>", self.cheat_double)
        self.cheat_tree.bind("<Button-3>", self.cheat_popup)
        self.cheat_tree.bind("<Button-2>", self.cheat_popup)
        return tab

    # -------------------------------------------------------------- состояние
    def update_title(self):
        name = os.path.basename(self.doc.path) if self.doc else "—"
        self.title("%s%s — %s" % ("* " if self.dirty else "", name, tr(APP_TITLE)))
        if self.doc:
            kind = tr("сохранение") if self.doc.kind == "save" else "persistent"
            self.status.set(tr("{0}  |  {1}  |  правок в файле: {2}").format(
                self.doc.path, kind, len(self.edits)))

    def mark_dirty(self):
        self.dirty = True
        self.changes += 1
        self.update_title()

    def busy(self, on):
        self.config(cursor="watch" if on else "")
        self.update_idletasks()

    # ----------------------------------------------------------------- файлы
    def confirm_discard(self):
        if not self.dirty:
            return True
        ans = messagebox.askyesnocancel(APP_TITLE, "Есть несохранённые изменения. Сохранить их?",
                                        parent=self)
        if ans is None:
            return False
        return self.save() if ans else True

    def open_other(self):
        p = filedialog.askopenfilename(
            parent=self, title="Открыть сохранение Ren'Py",
            initialdir=os.path.dirname(self.doc.path) if self.doc else None,
            filetypes=[("Сохранения Ren'Py", "*.save"), ("persistent", "persistent"),
                       ("Все файлы", "*.*")])
        if p:
            self.load(p)

    def load(self, path):
        if self.doc is not None and not self.confirm_discard():
            return False
        self.busy(True)
        try:
            doc = core.SaveDocument.open(path)
        except Exception as e:
            self.busy(False)
            messagebox.showerror(APP_TITLE, "Не удалось открыть файл:\n%s" % e, parent=self)
            return False
        self.busy(False)
        self.doc = doc
        self.root_obj = doc.root_obj
        active, st = core.reconcile(self.root_obj, self.history.get(path))
        self.history.put(path, active)       # правки, которые игра перезаписала, становятся базой
        self.edits = {core.path_key(r["path"]): r for r in active}
        self.dirty = False
        self.changes = 0
        self._muted = True
        self.name_var.set("")
        self.value_var.set("")
        self._muted = False
        self.rebuild()
        self.refresh_cheats()
        self.refresh_edits_panel()
        self.update_info()
        self.update_title()
        notes = []
        if st["game_changed"]:
            notes.append("значений обновила игра: %d (приняты как новые исходные)" % st["game_changed"])
        if st["reverted"]:
            notes.append("уже возвращены: %d" % st["reverted"])
        if notes:
            self.status.set(self.status.get() + "  |  " + "; ".join(notes))
        return True

    def save(self):
        if self.doc is None:
            return False
        return self.write_file(self.doc.path)

    def save_as(self):
        if self.doc is None:
            return False
        p = filedialog.asksaveasfilename(
            parent=self, title="Сохранить как…",
            initialdir=os.path.dirname(self.doc.path),
            initialfile=os.path.basename(self.doc.path))
        return self.write_file(p) if p else False

    def write_file(self, path):
        self.busy(True)
        try:
            self.doc.write(path)
            self.history.put(path, list(self.edits.values()))
        except Exception as e:
            self.busy(False)
            messagebox.showerror(APP_TITLE, "Не удалось сохранить файл:\n%s" % e, parent=self)
            return False
        self.busy(False)
        self.dirty = False
        self.update_title()
        self.status.set(self.status.get() + "  |  сохранено (копия оригинала: .bak)")
        if self.doc.kind == "save" and not self._tip_shown:
            self._tip_shown = True
            messagebox.showinfo(
                APP_TITLE,
                "Сохранено.\n\nЕсли Ren'Py при загрузке спросит про «сохранение создано "
                "на другом устройстве» — это нормально (подпись файла изменена), "
                "подтвердите загрузку.", parent=self)
        return True

    def on_close(self):
        if self.confirm_discard():
            self.destroy()

    def update_info(self):
        meta = self.doc.meta() if self.doc.kind == "save" else {}
        lines = []
        self._shot = None
        self.shot_label.configure(image="")
        if self.doc.kind == "save":
            if meta.get("renpy_version"):
                lines.append("Ren'Py: " + meta["renpy_version"])
            for k, v in list(meta.get("info", {}).items())[:10]:
                lines.append("%s: %s" % (k, v))
            if meta.get("screenshot"):
                img = make_photo(meta["screenshot"], 300)
                if img:
                    self._shot = img
                    self.shot_label.configure(image=img)
            if meta.get("signed"):
                lines.append("")
                lines.append(tr("Подпись файла будет удалена при сохранении — Ren'Py может "
                                "попросить подтвердить загрузку."))
        else:
            lines.append("Файл persistent (глобальные данные игры)")
        self.info.configure(state="normal")
        self.info.delete("1.0", "end")
        self.info.insert("1.0", "\n".join(lines))
        self.info.configure(state="disabled")

    # ------------------------------------------------------------- дерево
    def query(self):
        return (self.name_var.get().strip().lower(), self.value_var.get().strip().lower())

    def reset_search(self):
        self.name_var.set("")
        self.value_var.set("")

    def path_of(self, node):
        keys = []
        n = node
        while n is not None and n.parent is not None:
            keys.append(n.key)
            n = n.parent
        return tuple(reversed(keys))

    def children_of(self, node):
        hide = self.hide_private.get()
        seq = isinstance(node.obj, (list, tuple, set, frozenset))
        out = []
        for k, v in core.iter_children(node.obj):
            if hide and not seq and isinstance(k, str) and k.startswith("_"):
                continue
            out.append(Node(k, v, node))
        col, rev = self.sort_col, self.sort_rev
        if col == "name":
            out.sort(key=lambda n: core.natural_key(self.label_of(n)), reverse=rev)
        elif col == "type":
            out.sort(key=lambda n: core.type_name(n.obj).lower(), reverse=rev)
        elif col == "value":
            out.sort(key=lambda n: core.value_sort_key(n.obj), reverse=rev)
        elif node is self.rootnode:
            out.sort(key=lambda n: (n.key != "store", str(n.key)))
        return out

    def label_of(self, node):
        if isinstance(node.parent.obj, (list, tuple, set, frozenset)):
            return "[%s]" % node.key
        return node.key if isinstance(node.key, str) else repr(node.key)

    def insert(self, parent_iid, node):
        o = node.obj
        tags = ()
        if self.edits and core.path_key(self.path_of(node)) in self.edits:
            tags = ("edited",)
        iid = self.tree.insert(parent_iid, "end", text=self.label_of(node),
                               values=(core.type_name(o), core.describe(o)), tags=tags)
        node.iid = iid
        self.nodes[iid] = node
        if core.has_children(o):
            self.tree.insert(iid, "end", text="…")
        return iid

    def own_match(self, node, q):
        nq, vq = q
        o = node.obj
        if core.is_container(o):
            return bool(nq) and not vq and nq in str(node.key).lower()
        # имя ищется по всему пути: «affection» найдёт и affection › kate
        if nq and nq not in " ".join(str(k) for k in self.path_of(node)).lower():
            return False
        if vq and vq not in str(o).lower():
            return False
        return True

    def sub_match(self, node, q, depth, seen):
        o = node.obj
        if depth <= 0 or not core.has_children(o) or id(o) in seen:
            return False
        seen = seen | {id(o)}
        for ch in self.children_of(node):
            if self.own_match(ch, q) or self.sub_match(ch, q, depth - 1, seen):
                return True
        return False

    def fill(self, parent_iid, node, q, seen):
        for c in self.tree.get_children(parent_iid):
            self.tree.delete(c)
        node.loaded = True
        seen = seen | {id(node.obj)}
        active = bool(q[0] or q[1])
        for ch in self.children_of(node):
            sub = False
            if active:
                own = self.own_match(ch, q)
                sub = (not own) and self.sub_match(ch, q, MAX_SEARCH_DEPTH, seen)
                if not (own or sub):
                    continue
            iid = self.insert(parent_iid, ch)
            if sub:
                self.fill(iid, ch, q, seen)
                self.tree.item(iid, open=True)

    def is_open(self, iid):
        return str(self.tree.item(iid, "open")).lower() in ("1", "true", "yes")

    def restore_open(self, parent_iid, open_paths):
        for c in self.tree.get_children(parent_iid):
            node = self.nodes.get(c)
            if node and core.path_key(self.path_of(node)) in open_paths:
                if not node.loaded:
                    self.fill(c, node, NO_QUERY, frozenset())
                self.tree.item(c, open=True)
                self.restore_open(c, open_paths)

    def rebuild(self, keep_open=False):
        self.main_stale = False
        q = self.query()
        open_paths = set()
        if keep_open and not (q[0] or q[1]):
            open_paths = {core.path_key(self.path_of(n)) for i, n in self.nodes.items()
                          if self.is_open(i)}
        self.tree.delete(*self.tree.get_children())
        self.nodes.clear()
        if self.root_obj is None:
            return
        self.rootnode = Node(None, self.root_obj, None)
        self.fill("", self.rootnode, q, frozenset())
        if open_paths:
            self.restore_open("", open_paths)
        elif not (q[0] or q[1]):
            self.open_store()

    def open_store(self):
        for iid, node in self.nodes.items():
            if node.key == "store" and node.parent is self.rootnode:
                if not node.loaded:
                    self.fill(iid, node, NO_QUERY, frozenset())
                self.tree.item(iid, open=True)
                break

    def schedule_rebuild(self, *_):
        if self._muted:
            return
        if self._after:
            self.after_cancel(self._after)
        self._after = self.after(350, lambda: self.rebuild(keep_open=True))

    def on_open(self, _e):
        iid = self.tree.focus()
        node = self.nodes.get(iid)
        if node and not node.loaded:
            self.fill(iid, node, NO_QUERY, frozenset())

    def selected_node(self):
        sel = self.tree.selection()
        return self.nodes.get(sel[0] if sel else self.tree.focus())

    def refresh_row(self, node):
        if self.nodes.get(node.iid) is not node:
            return
        tags = ("edited",) if core.path_key(self.path_of(node)) in self.edits else ()
        self.tree.item(node.iid, values=(core.type_name(node.obj), core.describe(node.obj)),
                       tags=tags)

    # ---------------------------------------------------------- сортировка
    def update_headings(self):
        titles = {"name": "Имя", "type": "Тип", "value": "Значение"}
        arrow = " ▼" if self.sort_rev else " ▲"
        for col, cid in (("name", "#0"), ("type", "type"), ("value", "value")):
            text = tr(titles[col]) + (arrow if self.sort_col == col else "")
            self.tree.heading(cid, text=text, command=lambda c=col: self.on_sort(c))

    def on_sort(self, col):
        if self.sort_col != col:
            self.sort_col, self.sort_rev = col, False
        elif not self.sort_rev:
            self.sort_rev = True
        else:
            self.sort_col, self.sort_rev = None, False
        self.update_headings()
        self.rebuild(keep_open=True)

    # ---------------------------------------------------- изменение данных
    def apply_edit(self, path, new):
        """Единая точка изменения значения: запоминает исходное значение."""
        try:
            old = core.get_by_path(self.root_obj, path)
            new_root = core.set_by_path(self.root_obj, path, new)
        except Exception as e:
            messagebox.showerror(APP_TITLE, "Не удалось изменить значение:\n%s" % e, parent=self)
            return False
        if new_root is not self.root_obj:
            self.doc.set_root(new_root)
            self.root_obj = new_root
        pk = core.path_key(path)
        rec = self.edits.get(pk)
        if rec is None:
            if core.is_editable(old) and not core.same_val(old, new):
                self.edits[pk] = {"path": tuple(path), "orig": old, "edited": new}
        elif core.same_val(rec["orig"], new):
            del self.edits[pk]
        else:
            rec["edited"] = new
        self.mark_dirty()
        self.refresh_edits_panel()
        return True

    def set_node_value(self, node, new):
        immutable_above = False
        n = node.parent
        while n is not None:
            if isinstance(n.obj, (tuple, frozenset)):
                immutable_above = True
                break
            n = n.parent
        if not self.apply_edit(self.path_of(node), new):
            return
        self.cheats_stale = True
        node.obj = new
        if immutable_above:
            self.rebuild(keep_open=True)
        else:
            self.refresh_row(node)

    def edit_node(self, node):
        dlg = ValueDialog(self, "Изменить: %s" % self.label_of(node), value=node.obj)
        if dlg.result is None:
            return
        new = dlg.result["value"]
        if core.same_val(new, node.obj):
            return
        self.set_node_value(node, new)

    def toggle_node(self, node):
        if type(node.obj) is bool:
            self.set_node_value(node, not node.obj)

    def toggle_selected(self):
        node = self.selected_node()
        if node is None or type(node.obj) is not bool:
            messagebox.showinfo(APP_TITLE, "Выберите переменную со значением True/False.", parent=self)
            return
        self.toggle_node(node)

    def on_double(self, event):
        iid = self.tree.identify_row(event.y)
        node = self.nodes.get(iid)
        if node and core.is_editable(node.obj):
            self.tree.selection_set(iid)
            if type(node.obj) is bool:
                self.toggle_node(node)
            else:
                self.edit_node(node)
            return "break"

    def edit_selected(self, _e=None):
        node = self.selected_node()
        if node is None:
            return "break"
        if type(node.obj) is bool:
            self.toggle_node(node)
        elif core.is_editable(node.obj):
            self.edit_node(node)
        elif core.has_children(node.obj):
            self.tree.item(node.iid, open=not self.is_open(node.iid))
        else:
            messagebox.showinfo(APP_TITLE, "Это значение нельзя редактировать напрямую.", parent=self)
        return "break"

    def add_item(self):
        if self.root_obj is None:
            return
        node = self.selected_node()
        mutable = (dict, list, set, core.StubObject)
        if node is not None and isinstance(node.obj, mutable):
            target = node
        elif node is not None:
            target = node.parent
        else:
            target = self.rootnode
        c = target.obj
        if not isinstance(c, mutable):
            messagebox.showinfo(APP_TITLE, "В этот контейнер (tuple/frozenset) добавлять нельзя.",
                                parent=self)
            return
        with_key = isinstance(c, (dict, core.StubObject))
        dlg = ValueDialog(self, "Добавить элемент", value="", with_key=with_key)
        if dlg.result is None:
            return
        key, val = dlg.result["key"], dlg.result["value"]
        try:
            if isinstance(c, dict):
                c[key] = val
            elif isinstance(c, core.StubObject):
                c.__dict__[str(key)] = val
            elif isinstance(c, list):
                c.append(val)
            else:
                c.add(val)
        except Exception as e:
            messagebox.showerror(APP_TITLE, "Не удалось добавить: %s" % e, parent=self)
            return
        self.mark_dirty()
        self.cheats_stale = True
        self.rebuild(keep_open=True)

    def delete_selected(self, _e=None):
        node = self.selected_node()
        if node is None or node.parent is None:
            return
        if not messagebox.askyesno(APP_TITLE, "Удалить «%s»?" % self.label_of(node), parent=self):
            return
        path = self.path_of(node)
        try:
            new_root = core.remove_by_path(self.root_obj, path)
        except Exception as e:
            messagebox.showerror(APP_TITLE, "Не удалось удалить: %s" % e, parent=self)
            return
        if new_root is not self.root_obj:
            self.doc.set_root(new_root)
            self.root_obj = new_root
        for pk in [k for k, r in self.edits.items() if tuple(r["path"][:len(path)]) == tuple(path)]:
            del self.edits[pk]
        self.mark_dirty()
        self.cheats_stale = True
        self.refresh_edits_panel()
        self.rebuild(keep_open=True)

    def copy_selected(self, what):
        node = self.selected_node()
        if node is None:
            return
        self.clipboard_clear()
        self.clipboard_append(str(node.obj) if what == "value" else str(node.key))

    def popup(self, event):
        iid = self.tree.identify_row(event.y)
        if iid:
            self.tree.selection_set(iid)
            self.tree.focus(iid)
        self.menu.tk_popup(event.x_root, event.y_root)

    # ------------------------------------------------------------- откат
    def revert_edit(self, pk, refresh=True):
        rec = self.edits.get(pk)
        if not rec:
            return
        try:
            new_root = core.set_by_path(self.root_obj, rec["path"], rec["orig"])
        except Exception as e:
            messagebox.showerror(APP_TITLE, "Не удалось вернуть значение:\n%s" % e, parent=self)
            return
        if new_root is not self.root_obj:
            self.doc.set_root(new_root)
            self.root_obj = new_root
        del self.edits[pk]
        self.mark_dirty()
        if refresh:
            self.after_bulk_change()

    def after_bulk_change(self):
        self.main_stale = True
        self.cheats_stale = True
        self.refresh_edits_panel()
        self.on_tab_changed()

    def revert_selected_node(self):
        node = self.selected_node()
        if node is None:
            return
        pk = core.path_key(self.path_of(node))
        if pk not in self.edits:
            messagebox.showinfo(APP_TITLE, "Это значение не изменялось.", parent=self)
            return
        self.revert_edit(pk)

    def revert_selected_edit(self):
        sel = self.edit_tree.selection()
        if not sel:
            return
        self.revert_edit(self.edit_iids.get(sel[0]))

    def revert_all_edits(self):
        if not self.edits:
            return
        if not messagebox.askyesno(APP_TITLE, "Откатить все правки (%d)?" % len(self.edits),
                                   parent=self):
            return
        for pk in list(self.edits):
            self.revert_edit(pk, refresh=False)
        self.after_bulk_change()

    def refresh_edits_panel(self):
        t = self.edit_tree
        t.delete(*t.get_children())
        self.edit_iids = {}
        for n, (pk, rec) in enumerate(self.edits.items()):
            iid = "e%d" % n
            self.edit_iids[iid] = pk
            t.insert("", "end", iid=iid, text=path_label(rec["path"]),
                     values=(core.describe(rec["orig"]), core.describe(rec["edited"])))
        self.update_title()

    # --------------------------------------------------------- вкладки
    def reset_cheat_search(self):
        self.cheat_name_q.set("")
        self.cheat_value_q.set("")

    def on_tab_changed(self):
        try:
            idx = self.nb.index(self.nb.select())
        except tk.TclError:
            return
        if idx == 0 and self.main_stale:
            self.rebuild(keep_open=True)
        elif idx == 1 and self.cheats_stale:
            self.refresh_cheats()

    # ------------------------------------------------------------- читы
    def update_cheat_headings(self):
        titles = {"name": "Переменная", "conf": "Уверенность", "value": "Значение"}
        arrow = " ▼" if self.cheat_sort_rev else " ▲"
        for col, cid in (("name", "#0"), ("conf", "conf"), ("value", "value")):
            title = tr(titles[col]) + (arrow if self.cheat_sort_col == col else "")
            self.cheat_tree.heading(cid, text=title,
                                   command=lambda c=col: self.on_cheat_sort(c))

    def on_cheat_sort(self, col):
        if self.cheat_sort_col != col:
            self.cheat_sort_col, self.cheat_sort_rev = col, False
        elif not self.cheat_sort_rev:
            self.cheat_sort_rev = True
        else:
            self.cheat_sort_col, self.cheat_sort_rev = None, False
        self.update_cheat_headings()
        self.refresh_cheats()

    def refresh_cheats(self):
        self.cheats_stale = False
        ct = self.cheat_tree
        keep = {core.path_key(self.cheat_items[i].path) for i in ct.selection()
                if i in self.cheat_items}
        ct.delete(*ct.get_children())
        self.cheat_items = {}
        if self.root_obj is None or self.doc is None:
            return
        only = ("store",) if (self.doc.kind == "save" and isinstance(self.root_obj, dict)
                              and "store" in self.root_obj) else None
        items = self.rules.scan(self.root_obj, only_roots=only,
                                include_unknown=self.cheat_unknown.get())
        name_q = self.cheat_name_q.get().strip().casefold()
        value_q = self.cheat_value_q.get().strip().casefold()
        groups = {}
        for it in items:
            if name_q and name_q not in it.label.casefold():
                continue
            if value_q:
                # Ищем как в отображаемом значении, так и в обычном str(),
                # чтобы были доступны числа, булевы значения и контейнеры.
                shown_value = core.describe(it.value).casefold()
                raw_value = str(it.value).casefold()
                if value_q not in shown_value and value_q not in raw_value:
                    continue
            groups.setdefault(it.category, []).append(it)
        reselect = []
        for cat in cheats.CATEGORY_ORDER:
            lst = groups.get(cat)
            if not lst:
                continue
            if self.cheat_sort_col == "name":
                lst.sort(key=lambda it: core.natural_key(it.label),
                         reverse=self.cheat_sort_rev)
            elif self.cheat_sort_col == "value":
                lst.sort(key=lambda it: core.value_sort_key(it.value),
                         reverse=self.cheat_sort_rev)
            elif self.cheat_sort_col == "conf":
                confidence_order = {"high": 0, "mid": 1, "unknown": 2}
                lst.sort(key=lambda it: confidence_order.get(it.confidence, 99),
                         reverse=self.cheat_sort_rev)
            else:
                lst.sort(key=lambda it: (it.confidence != "high",
                                         core.natural_key(it.label)))
            gid = ct.insert("", "end", iid="cat:" + cat, open=cat not in ("flags", "other"),
                            text="%s — %d" % (tr(cheats.CATEGORY_TITLES[cat]), len(lst)),
                            tags=("group",))
            for it in lst:
                pk = core.path_key(it.path)
                iid = ct.insert(gid, "end", text=it.label,
                                values=(tr(CONF_TITLES[it.confidence]), core.describe(it.value)),
                                tags=("edited",) if pk in self.edits else ())
                self.cheat_items[iid] = it
                if pk in keep:
                    reselect.append(iid)
        if reselect:
            ct.selection_set(reselect)

    def cheat_selected(self):
        return [i for i in self.cheat_tree.selection() if i in self.cheat_items]

    def cheat_update_row(self, iid, new):
        it = self.cheat_items[iid]._replace(value=new)
        self.cheat_items[iid] = it
        pk = core.path_key(it.path)
        self.cheat_tree.item(iid, values=(tr(CONF_TITLES[it.confidence]), core.describe(new)),
                             tags=("edited",) if pk in self.edits else ())
        self.main_stale = True

    def cheat_apply(self, fn):
        for iid in self.cheat_selected():
            v = self.cheat_items[iid].value
            if type(v) is bool:
                continue
            try:
                new = fn(v)
            except Exception:
                continue
            if self.apply_edit(self.cheat_items[iid].path, new):
                self.cheat_update_row(iid, new)

    def cheat_set(self):
        sel = self.cheat_selected()
        nums = [i for i in sel if type(self.cheat_items[i].value) is not bool]
        if not nums:
            messagebox.showinfo(APP_TITLE, "Выберите числовые переменные.", parent=self)
            return
        dlg = ValueDialog(self, "Задать значение (%d шт.)" % len(nums),
                          value=self.cheat_items[nums[0]].value)
        if dlg.result is None:
            return
        new = dlg.result["value"]
        for iid in nums:
            if self.apply_edit(self.cheat_items[iid].path, new):
                self.cheat_update_row(iid, new)

    def cheat_toggle(self):
        for iid in self.cheat_selected():
            v = self.cheat_items[iid].value
            if type(v) is bool and self.apply_edit(self.cheat_items[iid].path, not v):
                self.cheat_update_row(iid, not v)

    def cheat_revert(self):
        done = False
        for iid in self.cheat_selected():
            pk = core.path_key(self.cheat_items[iid].path)
            if pk in self.edits:
                self.revert_edit(pk, refresh=False)
                done = True
        if done:
            self.after_bulk_change()

    def cheat_double(self, event):
        iid = self.cheat_tree.identify_row(event.y)
        if iid not in self.cheat_items:
            return
        self.cheat_tree.selection_set(iid)
        v = self.cheat_items[iid].value
        if type(v) is bool:
            self.cheat_toggle()
        else:
            self.cheat_set()
        return "break"

    def cheat_popup(self, event):
        iid = self.cheat_tree.identify_row(event.y)
        if iid not in self.cheat_items:
            return
        if iid not in self.cheat_tree.selection():
            self.cheat_tree.selection_set(iid)
        name = self.cheat_items[iid].path[-1]
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Откатить", command=self.cheat_revert)
        m.add_separator()
        sub = tk.Menu(m, tearoff=0)
        for cat in ("money", "resources", "stats", "relations", "story", "progress", "flags"):
            sub.add_command(label=tr(cheats.CATEGORY_TITLES[cat]),
                            command=lambda c=cat: self._rule_name(c, name))
        m.add_cascade(label=tr("«{0}» — это…").format(name), menu=sub)
        m.add_command(label=tr("Больше не показывать «{0}»").format(name),
                      command=lambda: self._rule_block(name))
        m.tk_popup(event.x_root, event.y_root)

    def _rule_name(self, cat, name):
        self.rules.add_name(cat, name)
        self.refresh_cheats()

    def _rule_block(self, name):
        self.rules.block(name)
        self.refresh_cheats()


def open_editor(parent, path, history=None, rules=None):
    """Открыть файл сохранения в окне редактора."""
    return EditorWindow(parent, path, history, rules)


# =============================================================================
#  Выбор файла сохранения
# =============================================================================
class SaveListWindow(tk.Toplevel):
    """Список сохранений с мини-превью, названием файла и временем."""

    def __init__(self, master, saves, on_choose):
        super().__init__(master)
        self.title(tr("Выбор сохранения"))
        self.geometry("900x560")
        self.saves = saves
        self.on_choose = on_choose
        self.images = {}
        self.cache = {}
        self.rows = []
        self.filter_var = tk.StringVar(value="all")
        self._gen = 0

        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")
        for text, val in (("Все", "all"), ("Ручные", "manual"), ("Автосохранения", "auto"),
                          ("Быстрые", "quick")):
            ttk.Radiobutton(top, text=tr(text), value=val, variable=self.filter_var,
                            command=self.populate).pack(side="left", padx=4)

        style = ttk.Style(self)
        style.configure("Saves.Treeview", rowheight=78)
        wrap = ttk.Frame(self, padding=(8, 0))
        wrap.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(wrap, style="Saves.Treeview", selectmode="browse",
                                 columns=("title", "kind", "time", "folder"))
        self.tree.heading("#0", text=tr("Файл"))
        self.tree.heading("title", text=tr("Название"))
        self.tree.heading("kind", text=tr("Тип"))
        self.tree.heading("time", text=tr("Время"))
        self.tree.heading("folder", text=tr("Папка"))
        self.tree.column("#0", width=290, minwidth=160)
        self.tree.column("title", width=130)
        self.tree.column("kind", width=80, stretch=False)
        self.tree.column("time", width=140, stretch=False)
        self.tree.column("folder", width=200)
        ys = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        wrap.rowconfigure(0, weight=1)
        wrap.columnconfigure(0, weight=1)
        self.tree.bind("<Double-1>", lambda e: self.choose())
        self.tree.bind("<Return>", lambda e: self.choose())

        bf = ttk.Frame(self, padding=8)
        bf.pack(fill="x")
        ttk.Button(bf, text="Открыть в редакторе", command=self.choose).pack(side="left")
        ttk.Button(bf, text="Другой файл на диске…", command=self.browse).pack(side="left", padx=8)
        ttk.Button(bf, text="Закрыть", command=self.destroy).pack(side="right")
        self.populate()

    def populate(self):
        self._gen += 1
        self.tree.delete(*self.tree.get_children())
        self.images = {}
        self.rows = []
        f = self.filter_var.get()
        for s in self.saves:
            if f != "all" and s.category != f:
                continue
            iid = self.tree.insert("", "end", text="  " + s.name,
                                   values=("", tr(KIND_TITLES.get(s.category, s.category)),
                                           fmt_time(s.mtime), s.folder))
            self.rows.append((iid, s))
        self._load_previews(0, self._gen)

    def _load_previews(self, i, gen):
        if gen != self._gen or i >= len(self.rows) or not self.winfo_exists():
            return
        iid, s = self.rows[i]
        if s.path not in self.cache:
            png, title = core.read_preview(s.path)
            self.cache[s.path] = (make_photo(png, 128) if png else None, title)
        img, title = self.cache[s.path]
        if img:
            self.images[iid] = img
            self.tree.item(iid, image=img)
        self.tree.set(iid, "title", title)
        self.after(5, lambda: self._load_previews(i + 1, gen))

    def choose(self):
        sel = self.tree.selection()
        if not sel:
            return
        path = dict(self.rows)[sel[0]].path
        self.destroy()
        self.on_choose(path)

    def browse(self):
        p = filedialog.askopenfilename(parent=self, title=tr("Открыть сохранение Ren'Py"),
                                       filetypes=[(tr("Сохранения Ren'Py"), "*.save"),
                                                  ("persistent", "persistent"),
                                                  (tr("Все файлы"), "*.*")])
        if p:
            self.destroy()
            self.on_choose(p)


class SavePicker(tk.Toplevel):
    """Первое окно: последнее ручное / последнее авто / выбрать вручную."""

    def __init__(self, master, game_dir):
        super().__init__(master)
        self.title(tr(APP_TITLE))
        self.transient(master)
        self.resizable(False, False)
        self.parent = master
        self.game_dir = game_dir
        self.saves = core.find_saves(game_dir)
        dirs = core.find_save_dirs(game_dir)

        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=tr("Какое сохранение редактировать?"),
                  font=("TkDefaultFont", 11, "bold")).pack(anchor="w")
        found = (tr("Найдено сохранений: {0}\nПапки: {1}").format(len(self.saves), "; ".join(dirs))
                 if dirs else tr("Папки сохранений не найдены — выберите файл вручную."))
        ttk.Label(frm, text=found, foreground="#666", wraplength=460,
                  justify="left").pack(anchor="w", pady=(2, 12))

        manual = core.latest_save(self.saves, ("manual", "quick"))
        auto = core.latest_save(self.saves, ("auto",))
        self._choice(frm, tr("Последнее ручное сохранение"), manual)
        self._choice(frm, tr("Последнее автосохранение"), auto)
        ttk.Button(frm, text="Выбрать из списка…", width=48,
                   command=self.open_list).pack(pady=(4, 2), ipady=4)
        ttk.Button(frm, text="Выбрать файл на диске…", width=48,
                   command=self.browse).pack(pady=2, ipady=4)

        self.update_idletasks()
        self.geometry("+%d+%d" % (master.winfo_rootx() + 60, master.winfo_rooty() + 60))
        try:
            if master.winfo_viewable():
                self.wait_visibility()
                self.grab_set()
        except tk.TclError:
            pass

    def _choice(self, frm, title, info):
        box = ttk.Frame(frm)
        box.pack(fill="x", pady=4)
        btn = ttk.Button(box, text=title, width=48,
                         command=(lambda p=info.path: self.choose(p)) if info else None,
                         state="normal" if info else "disabled")
        btn.pack(ipady=4)
        sub = ("%s — %s" % (info.name, fmt_time(info.mtime))) if info else tr("не найдено")
        ttk.Label(box, text=sub, foreground="#666").pack(anchor="w", padx=4)

    def choose(self, path):
        parent = self.parent
        self.destroy()
        open_editor(parent, path)

    def open_list(self):
        if not self.saves:
            messagebox.showinfo(APP_TITLE, "Сохранения не найдены.", parent=self)
            return
        parent = self.parent
        saves = self.saves
        self.destroy()
        win = SaveListWindow(parent, saves, lambda p: open_editor(parent, p))
        win.transient(parent)

    def browse(self):
        p = filedialog.askopenfilename(
            parent=self, title="Открыть сохранение Ren'Py",
            initialdir=self.saves[0].folder if self.saves else self.game_dir,
            filetypes=[("Сохранения Ren'Py", "*.save"), ("persistent", "persistent"),
                       ("Все файлы", "*.*")])
        if p:
            self.choose(p)


def open_save_picker(parent, game_dir):
    """Главная точка входа для основной программы."""
    game_dir = (game_dir or "").strip()
    if not game_dir or not os.path.isdir(game_dir):
        messagebox.showerror(APP_TITLE, "Укажите существующую папку игры.", parent=parent)
        return None
    return SavePicker(parent, game_dir)
