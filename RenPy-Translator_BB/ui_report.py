# -*- coding: utf-8 -*-
"""Compact post-translation report window."""

import tkinter as tk
from tkinter import ttk

from i18n import tr


class TranslationReport(tk.Toplevel):
    def __init__(self, master, report, stats, open_editor, update_fonts, show_actions=True):
        super().__init__(master)
        self.title(tr("Отчёт о переводе"))
        self.transient(master)
        self.geometry("760x560")
        self.minsize(620, 420)
        self.report = report
        self._build(stats, open_editor, update_fonts, show_actions)
        self.grab_set()

    def _build(self, stats, open_editor, update_fonts, show_actions=True):
        outer = ttk.Frame(self, padding=16)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text=tr("Перевод завершён"), font=("Segoe UI", 16, "bold")).pack(anchor="w")
        cards = ttk.Frame(outer)
        cards.pack(fill="x", pady=(12, 14))
        values = [
            (tr("Переведено строк"), stats.get("translated", 0)),
            (tr("Уже было переведено"), stats.get("skipped", 0)),
            (tr("Ошибки перевода"), max(stats.get("errors", 0), stats.get("failed", 0))),
            (tr("Замечания проверок"), sum(len(x) for x in self.report["groups"].values())),
            (tr("Обращений к переводчику"), stats.get("requests", 0)),
            (tr("Автоисправлений"), sum(
                1 for issue in self.report["groups"].get("auto", []) if issue.get("fixed"))),
        ]
        for i, (label, value) in enumerate(values):
            card = ttk.LabelFrame(cards, text=label, padding=(12, 8))
            card.grid(row=i // 3, column=i % 3, sticky="ew", padx=(0, 8), pady=4)
            ttk.Label(card, text=str(value), font=("Segoe UI", 18, "bold")).pack(anchor="w")
        for column in range(3):
            cards.columnconfigure(column, weight=1)

        ttk.Label(outer, text=tr("Результаты проверки"), font=("Segoe UI", 11, "bold")).pack(anchor="w")
        columns = ("result", "location", "details")
        tree = ttk.Treeview(outer, columns=columns, show="tree headings", height=13)
        tree.heading("#0", text=tr("Раздел"))
        tree.heading("result", text=tr("Результат"))
        tree.heading("location", text=tr("Файл / строка"))
        tree.heading("details", text=tr("Подробности"))
        tree.column("#0", width=155, stretch=False)
        tree.column("result", width=115, stretch=False)
        tree.column("location", width=180, stretch=False)
        tree.column("details", width=280)
        tree.pack(fill="both", expand=True, pady=(6, 8))
        scroll = ttk.Scrollbar(outer, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.place(in_=tree, relx=1.0, rely=0, relheight=1.0, anchor="ne")
        groups = self.report["groups"]
        labels = [("critical", tr("Работоспособность")),
                  ("structure", tr("Структура перевода")),
                  ("review", tr("Требуют просмотра")),
                  ("auto", tr("Исправлено автоматически"))]
        issue_labels = {"empty": tr("Пустая строка"), "original": tr("Остался оригинал"),
                        "tag": tr("Теги или подстановки"), "short": tr("Подозрительно короткий перевод"),
                        "long": tr("Подозрительно длинный перевод"),
                        "duplicate": tr("Повторяющийся перевод"), "read": tr("Не удалось прочитать файл"),
                        "id_duplicate": tr("Повторяющийся ID блока"), "id_missing": tr("ID не найден в исходнике"),
                        "repair": tr("Автоисправление")}
        for key, title in labels:
            issues = groups.get(key, [])
            result = tr("Есть замечания") if issues else tr("Пройдена")
            if key == "auto" and issues and all(issue.get("fixed") for issue in issues):
                result = tr("Все найденные ошибки исправлены")
            top = tree.insert("", "end", text=title,
                              values=(result, "", ""), open=True)
            for issue in issues:
                location = issue.get("path", "")
                if issue.get("line"):
                    location += ":{0}".format(issue["line"])
                tree.insert(top, "end", text=issue_labels.get(issue["kind"], issue["kind"]),
                            values=(tr("Найдено"), location, issue.get("details", "")))
        lint = self.report.get("lint", {})
        lint_status = lint.get("status", "unavailable")
        lint_label = {"passed": tr("Пройдена"), "passed_filtered": tr("Пройдена"),
                      "issues": tr("Есть замечания в файлах перевода"),
                      "unavailable": tr("Не запускалась"), "failed": tr("Не удалось запустить")}.get(lint_status, tr("Неизвестно"))
        lint_item = tree.insert("", "end", text=tr("Ren’Py Lint"), values=(lint_label, lint.get("sdk", ""), ""), open=True)
        for line in (lint.get("output") or "").splitlines()[-100:]:
            if line.strip():
                tree.insert(lint_item, "end", text="", values=("", "", line[:500]))
        if lint_status == "passed":
            tree.insert(lint_item, "end", text="", values=("", "", tr("SDK не сообщил об ошибках.")))

        buttons = ttk.Frame(outer)
        buttons.pack(fill="x", pady=(4, 0))
        if show_actions:
            ttk.Button(buttons, text=tr("Открыть редактор переводов"),
                       command=lambda: self._close_then(open_editor)).pack(side="left")
            ttk.Button(buttons, text=tr("Обновить шрифты, включить язык"),
                       command=lambda: self._close_then(update_fonts)).pack(side="left", padx=8)
        ttk.Button(buttons, text=tr("Закрыть"), command=self.destroy).pack(side="right")

    def _close_then(self, callback):
        self.destroy()
        callback()
