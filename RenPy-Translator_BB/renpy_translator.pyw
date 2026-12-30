# -*- coding: utf-8 -*-
"""
RenPy-Translator_BB (свободная утилита)
------------------------------------------------
Программа с окном для автоматического перевода игр на движке
Ren'Py (game/tl/<язык>/*.rpy) через Google Translate, DeepL,
LibreTranslate или локальные нейросети.

"""

import i18n
from i18n import mark, tr
import concurrent.futures
import hashlib
import inspect
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import character_names
import core
import deepl_translate
import editor_store
import engine_tl
import eta
import game_patcher
import gemma4_translate
import google_api_translate
import argos_packages
import gemma_launcher
import gtranslate
import libretranslate_launcher
import libretranslate_translate
import project
import prompts
import renpy_sdk
import tl_ids
import user_fonts
import renpy_save_gui
import renpy_tl_generator
import rpa_tools
import rpy_autofix
import rpy_quarantine
import setup_wizard
import translate_gemma
import ui_editor
import ui_report
import translation_report
import translation_runner
import game_preparation
import translation_generation
import unrpyc_manager

APP_TITLE = "RenPy-Translator_BB      v1.5"

# Небольшой набор популярных языков для "Язык оригинала"/"Язык
# перевода". Код языка — стандартный код Google Translate. Список можно
# расширять по необходимости.
LANGUAGES = [
    (mark("Английский"), "en"),
    (mark("Русский"), "ru"),
    (mark("Украинский"), "uk"),
    (mark("Немецкий"), "de"),
    (mark("Французский"), "fr"),
    (mark("Испанский"), "es"),
    (mark("Итальянский"), "it"),
    (mark("Польский"), "pl"),
    (mark("Португальский"), "pt"),
    (mark("Китайский (упрощ.)"), "zh-CN"),
    (mark("Японский"), "ja"),
    (mark("Корейский"), "ko"),
    (mark("Турецкий"), "tr"),
    (mark("Арабский"), "ar"),
    (mark("Хинди"), "hi"),
    (mark("Индонезийский"), "id"),
    (mark("Вьетнамский"), "vi"),
]
# Русские названия — «канонические» (они же ключи перевода); на экране язык
# показывается через tr(). Внутри программы и в настройках язык — всегда
# код ("en", "ru", ...), поэтому смена языка интерфейса ничего не ломает.
LANG_NAME_TO_CODE = dict(LANGUAGES)
LANG_CODE_TO_NAME = {v: k for k, v in LANGUAGES}


def lang_display(code):
    """Название языка по коду — на языке интерфейса."""
    return tr(LANG_CODE_TO_NAME.get(code, code))


def lang_choices():
    return [tr(n) for n, _ in LANGUAGES]


def lang_code(display, default):
    """Код языка по тексту из выпадающего списка (на любом языке интерфейса)."""
    for name, code in LANGUAGES:
        if display in (name, tr(name)):
            return code
    return default


# Движки перевода: (внутренний ключ, название). Название содержит латинское имя
# сервиса, по которому движок опознаётся на любом языке интерфейса.
ENGINE_CHOICES = [
    ("google", mark("Google Translate (онлайн)")),
    ("deepl", mark("DeepL (онлайн)")),
    ("libretranslate", mark("LibreTranslate (оффлайн)")),
    ("gemma", mark("Translate Gemma (оффлайн)")),
    ("gemma4", mark("Gemma 4 (оффлайн)")),
]


# «Тип перевода» (параметры выборки Gemma, см. gemma_launcher.SAMPLING_PRESETS).
MODE_NAMES = [mark("Точный"), mark("Баланс"), mark("Свободный")]


def mode_display(code):
    return tr(gemma_launcher.MODE_LABELS.get(code, gemma_launcher.MODE_LABELS[gemma_launcher.DEFAULT_MODE]))


def mode_choices():
    return [mode_display(c) for c in gemma_launcher.TRANSLATION_MODES]


def engine_display(key):
    for k, name in ENGINE_CHOICES:
        if k == key:
            return tr(name)
    return tr(ENGINE_CHOICES[0][1])


def engine_choices():
    return [tr(name) for _k, name in ENGINE_CHOICES]

# Строка для кнопки «Проверить переводчик»: длинная намеренно — по ней видно,
# что ответ не обрывается (слово "End" в конце) и что движок вообще отвечает.
TEST_TEXT = (
    "This is a long text string used to test the translator's settings. "
    "If the text appears in your language and you see the word \"End\" (or a "
    "synonym) at the end of this window, you can proceed with translating the "
    "game—the translator has started correctly and is ready for use. If the "
    "final word is missing, try increasing the \"Context window\" setting. "
    "This ensures that game strings are translated fully without being cut "
    "off. End."
)

# "Имя языка" (для Ren'Py SDK / кнопки шрифтов) — программа работает
# только с этими языками, поэтому это закрытый список, а не свободный
# ввод.


# Языки перевода, для которых «Учитывать пол говорящего» не имеет смысла (в них
# глаголы/прилагательные не меняются по роду говорящего) — галочки скрываются.
NO_GENDER_AGREEMENT_LANGS = {"en", "de", "zh", "zh-cn", "ja", "ko", "tr", "id", "vi"}


def renpy_lang_code(lang_code):
    """Код языка в Ren'Py — он же имя папки game/tl/<код> и язык в меню игры.
    Берётся из «Языка перевода»; китайский "zh-CN" -> "zh", остальные коды
    как есть (в нижнем регистре)."""
    code = (lang_code or "").strip().lower()
    return {"zh-cn": "zh"}.get(code, code)

# Готовые варианты разделителя (маркера защиты тегов/подстановок).
# core.DEFAULT_MARKER_TEMPLATE — текущий формат по умолчанию (третья
# итерация, см. историю в core.py). Поле также принимает свой вариант,
# набранный вручную — единственное требование к нему описано в
# core.parse_marker_template().
def marker_presets():
    return [
        tr(core.NO_MARKER_LABEL),   # без маркеров: в переводчик уходит исходная строка с тегами
        "@@{N}@@",
        "Zqtx{N}xtqZ",
        "[ZXQPROTECTEDTOKEN{N}QXZ]",
        "{tag{N}}",
        "[TOKEN{N}]",
    ]

# Значения по умолчанию для размера пачки/задержки — берутся прямо из
# самих классов движков (единственный источник правды), чтобы подсказка
# в интерфейсе никогда не разошлась с реальным поведением программы.
ENGINE_DEFAULTS = {
    "google": {
        "batch_items": gtranslate.CachedTranslator.BATCH_ITEMS,
        "batch_chars": gtranslate.CachedTranslator.BATCH_CHARS,
        "delay": gtranslate.CachedTranslator.BASE_DELAY,
    },
    "deepl": {
        "batch_items": deepl_translate.DeepLTranslator.BATCH_ITEMS,
        "batch_chars": deepl_translate.DeepLTranslator.BATCH_CHARS,
        "delay": deepl_translate.DeepLTranslator.BASE_DELAY,
    },
    # Google с введённым ключом (официальный Cloud Translation API)
    "google_api": {
        "batch_items": google_api_translate.GoogleApiTranslator.BATCH_ITEMS,
        "batch_chars": google_api_translate.GoogleApiTranslator.BATCH_CHARS,
        "delay": google_api_translate.GoogleApiTranslator.BASE_DELAY,
    },
    "libretranslate": {
        "batch_items": libretranslate_translate.LibreTranslator.BATCH_ITEMS,
        "batch_chars": libretranslate_translate.LibreTranslator.BATCH_CHARS,
        "delay": libretranslate_translate.LibreTranslator.BASE_DELAY,
    },
}


def _libre_codes(src, dest):
    """Коды языков LibreTranslate для пары (у пары pt↔es — прямые модели)."""
    return libretranslate_launcher.libre_codes(src, dest)


def _libre_code(code):
    """Код языка для LibreTranslate (китайский "zh-CN" -> "zh")."""
    return libretranslate_launcher.libre_code(code)


class _GenerateResult:
    """Результат одного запуска renpy_sdk.generate_translations() —
    удобная обёртка, чтобы TranslationGenerationRunner.run_sdk мог организовать несколько
    попыток подряд, не полагаясь на исключения для управления потоком."""

    def __init__(self, ok, output_lines, silent=False):
        self.ok = ok
        self.output_lines = output_lines
        # SDK завершился без ошибки, но файлов перевода нет (типично для игр с проверкой клиента магазина).
        self.silent = silent


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self._install_layout_independent_shortcuts()
        self.title(APP_TITLE)
        self.geometry("900x800")
        self.minsize(720, 680)

        self.project_path = tk.StringVar()
        self.tl_dir = None
        self.game_dir = None
        self.script_dir = os.path.dirname(os.path.abspath(__file__))
        self.tools_dir = os.path.join(self.script_dir, "tools", "unrpyc")
        # Папка с шрифтами/выбором языка, которую копирует кнопка
        # «Обновить шрифты, включить язык» — см. game_patcher.py и
        # прилагающийся README. Лежит рядом с программой.
        self.fonts_bundle_dir = os.path.join(self.script_dir, "game")
        self.settings_path = os.path.join(self.script_dir, "_translator_settings.json")
        self.settings = project.load_settings(self.settings_path)
        # Размеры окна сохраняются отдельно для простого и экспертного режимов.
        try:
            expert_saved = bool(self.settings.get("expert_mode", False))
            width_key = "window_width_expert" if expert_saved else "window_width_simple"
            height_key = "window_height_expert" if expert_saved else "window_height_simple"
            width = int(self.settings.get(width_key, self.settings.get("window_width", 900) if expert_saved else 760))
            height = int(self.settings.get(height_key, self.settings.get("window_height", 800) if expert_saved else 520))
            width = max(720 if expert_saved else 520, width)
            height = max(680 if expert_saved else 460, height)
            self.geometry(f"{width}x{height}")
        except (ValueError, TypeError):
            self.geometry("900x800")
        # Самый первый запуск (файла настроек ещё нет): откроется «Мастер установки».
        self._first_run = not self.settings
        self._wizard = None
        self._editor = None
        # Язык интерфейса: сохранённый; при самом первом запуске (настроек ещё
        # нет) — язык системы; у старых установок без этой настройки — русский.
        if "ui_language" in self.settings:
            i18n.set_language(self.settings["ui_language"])
        elif self.settings:
            i18n.set_language("ru")
        else:
            i18n.set_language(i18n.detect_system_language())
        self.ui_lang_var = tk.StringVar(value=self._ui_lang_name(i18n.get_language()))

        self.clobber_var = tk.BooleanVar(value=False)
        # Строка под выбором папки игры: определённая версия Ren'Py и SDK
        # (SDK берутся из папки "RenPy SDK" рядом с программой, см. renpy_sdk.py).
        self.renpy_info_var = tk.StringVar(value="")
        # «Использовать последний SDK»: намеренно не сохраняется между запусками.
        self.use_latest_sdk_var = tk.BooleanVar(value=False)
        self.expert_mode_var = tk.BooleanVar(value=bool(self.settings.get("expert_mode", False)))
        self.src_lang_var = tk.StringVar(value=lang_display("en"))
        self.dest_lang_var = tk.StringVar(value=lang_display("ru"))
        self.overwrite_var = tk.BooleanVar(value=False)
        self.use_cache_var = tk.BooleanVar(value=True)
        # Не сохраняется между запусками программы намеренно — при
        # закрытии/открытии программы имена в самой игре остаются такими,
        # какими их оставили в прошлый раз; чтобы их вернуть, галочку
        # нужно снять руками (см. _on_translate_names_toggled).
        self.translate_names_var = tk.BooleanVar(value=False)
        self.engine_var = tk.StringVar(value=engine_display("google"))
        self.deepl_key_var = tk.StringVar()
        # Необязательный ключ официального Google Cloud Translation API (пусто =
        # бесплатный неофициальный эндпоинт). Поле ключа в окне общее для
        # Google и DeepL, но значения у них раздельные.
        self.google_key_var = tk.StringVar()
        self.libre_url_var = tk.StringVar(value=libretranslate_translate.DEFAULT_URL)
        self.libre_key_var = tk.StringVar()
        self.google_key_var.trace_add("write", lambda *a: self._refresh_defaults_hint())
        self.marker_var = tk.StringVar(value=core.DEFAULT_MARKER_TEMPLATE)
        # Служебное (нередактируемое) поле «Код перевода»: код языка перевода
        # для Ren'Py и имя папки game/tl/<код> (см. _update_lang_code).
        self.lang_code_var = tk.StringVar(value="ru")

        # --- Translate Gemma (см. group_gemma в _build_ui) -------------
        self.gemma_llama_folder_var = tk.StringVar(value=self.settings.get("gemma_llama_folder", ""))
        self.gemma_model_path_var = tk.StringVar(value=self.settings.get("gemma_model_path", ""))
        self.gemma_ngl_var = tk.StringVar()
        self.gemma_np_var = tk.StringVar()
        self.gemma_ctx_var = tk.StringVar()
        self.gemma_ntokens_var = tk.StringVar()
        self.gemma_mtp_var = tk.StringVar()    # «Предлагать MTP токенов» у Translate Gemma
        self.gemma_url_var = tk.StringVar(value=translate_gemma.DEFAULT_URL)

        # --- Gemma 4 (обычная LLM, одна строка за запрос, без контекста).
        # Папка llama.cpp общая с Translate Gemma (gemma_llama_folder_var),
        # остальное — свои отдельные поля и свои значения по умолчанию.
        self.gemma4_model_path_var = tk.StringVar(value=self.settings.get("gemma4_model_path", ""))
        self.gemma4_ngl_var = tk.StringVar()
        self.gemma4_np_var = tk.StringVar()
        self.gemma4_ctx_var = tk.StringVar()
        self.gemma4_ntokens_var = tk.StringVar()
        self.gemma4_mtp_var = tk.StringVar()   # «Предлагать MTP токенов» (пусто/0 — без MTP)
        self.gemma4_url_var = tk.StringVar(value=gemma4_translate.DEFAULT_URL)
        # «Тип перевода» для нейросетевых движков (Gemma): параметры выборки задаются при
        # запуске сервера. _server_info: {"gemma"|"gemma4": {"proc": Popen, "mode": код}} —
        # какие серверы запущены этой программой и с каким типом (для запроса на перезапуск).
        self.mode_var = tk.StringVar(value=mode_display(gemma_launcher.DEFAULT_MODE))
        self._server_info = {}
        self._easy_pipeline = None
        self._easy_state = None
        self._easy_states = {}
        # Выбор промпта для нейросетевых движков (см. prompts.py).
        self.prompt_var = tk.StringVar(value=prompts.default_label())
        # «Учитывать пол говорящего».
        self.gender_var = tk.BooleanVar(value=False)
        # «Жёсткое согласование по полу» у Translate Gemma: построчно, «Имя: текст», как у Gemma 4.
        self.gemma_hard_var = tk.BooleanVar(value=False)
        # Игрок — женский персонаж (в запросе «Player (female)» вместо «Player (male)»).
        self.player_female_var = tk.BooleanVar(value=False)
        # Сохранять ли ключи API (DeepL / Google / LibreTranslate) в файле
        # настроек — в открытом виде.
        self.remember_keys_var = tk.BooleanVar(value=False)
        # Окно «Проверить переводчик»: номер запуска и (номер, окно, текстовое поле).
        self._test_seq = 0
        self._test_dialog = None

        self.log_queue = queue.Queue()
        self.worker_thread = None
        self._translation_runner = None
        self.stop_requested = False
        # Состояние прогноза времени (см. eta.py и _refresh_eta): момент
        # старта счётчика и последние известные (сделано, всего) строк.
        # Обновляется только из главного потока (_poll_queue).
        self._eta_start = None
        self._eta_done = 0
        self._eta_total = 0

        self._build_ui()
        self._apply_saved_settings()
        self._on_engine_changed()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll_queue)
        if self._first_run:
            self.after(700, lambda: self._open_wizard(auto=True))

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self):
        pad = {"padx": 8, "pady": 6}

        # --- Язык интерфейса и папка игры -------------------------------
        frame_top = ttk.Frame(self)
        frame_top.pack(fill="x", **pad)

        # Общая строка: название папки слева, выбор языка справа
        header_row = ttk.Frame(frame_top)
        header_row.pack(fill="x")

        ttk.Label(
            header_row,
            text=tr("Папка игры:")
        ).pack(side="left", anchor="w")

        ui_lang_combo = ttk.Combobox(
            header_row,
            textvariable=self.ui_lang_var,
            state="readonly",
            width=17,
            values=[name for name, _c in i18n.UI_LANGUAGES],
        )
        ui_lang_combo.pack(side="right")
        ui_lang_combo.bind(
            "<<ComboboxSelected>>",
            self._on_ui_language_selected
        )

        ttk.Label(
            header_row,
            text="Language / Язык / 语言 / Idioma:"
        ).pack(side="right", padx=(0, 6))

        # Кнопки мастера и редактора сохранений — посередине верхней строки.
        # Редактор активируется только после выбора папки игры.
        self.save_editor_btn = ttk.Button(
            header_row, text=tr("Редактор сохранений"), command=self._open_save_editor,
            state="disabled",
        )
        self.save_editor_btn.pack(side="left", expand=True, padx=(12, 0))
        self.wizard_btn = ttk.Button(
            header_row, text=tr("Мастер установки"), command=self._open_wizard
        )
        self.wizard_btn.pack(side="left", expand=True)

        # Строка выбора папки
        row = ttk.Frame(frame_top)
        row.pack(fill="x", pady=(2, 0))

        entry = ttk.Entry(row, textvariable=self.project_path)
        entry.pack(side="left", fill="x", expand=True)

        ttk.Button(
            row,
            text=tr("Обзор..."),
            command=self._choose_folder
        ).pack(side="left", padx=(6, 0))

        row_prepare_opts = ttk.Frame(frame_top)
        row_prepare_opts.pack(fill="x", pady=(4, 0))
        ttk.Checkbutton(
            row_prepare_opts,
            text=tr("Перезаписать уже раскомпилированные .rpy (--clobber)"),
            variable=self.clobber_var,
        ).pack(side="left")
        # Справа — «Удалить запакованные .rpa» (освобождает место после распаковки),
        # левее неё — «Подготовить игру».
        self.delete_rpa_btn = ttk.Button(
            row_prepare_opts, text=tr("Удалить запакованные .rpa"),
            command=self._delete_rpa, state="disabled",
        )
        self.delete_rpa_btn.pack(side="right")
        self.prepare_btn = ttk.Button(
            row_prepare_opts, text=tr("Подготовить игру (распаковать .rpa / .rpyc)"),
            command=self._start_prepare, state="disabled",
        )
        self.prepare_btn.pack(side="right", padx=(0, 8))
        row_renpy_info = ttk.Frame(frame_top)
        row_renpy_info.pack(fill="x", pady=(4, 0))
        ttk.Label(row_renpy_info, textvariable=self.renpy_info_var).pack(side="left")
        ttk.Checkbutton(
            row_renpy_info, text=tr("Использовать последний SDK"),
            variable=self.use_latest_sdk_var, command=self._update_renpy_info,
        ).pack(side="left", padx=(16, 0))
        self.expert_mode_check = ttk.Checkbutton(
            row_renpy_info, text=tr("Экспертный режим"),
            variable=self.expert_mode_var, command=self._toggle_expert_mode,
        )
        self.expert_mode_check.pack(side="right")

        # --- Переводчик + ключ DeepL + LibreTranslate --------------------
        frame_engine = ttk.Frame(self)
        frame_engine.pack(fill="x", **pad)
        ttk.Label(frame_engine, text=tr("Переводчик:")).grid(row=0, column=0, sticky="w")
        self.engine_combo = ttk.Combobox(
            frame_engine, textvariable=self.engine_var, state="readonly", width=30,
            values=engine_choices(),
        )
        self.engine_combo.grid(row=1, column=0, sticky="w", pady=(2, 0))
        self.engine_combo.bind("<<ComboboxSelected>>", self._on_engine_changed)

        self.api_key_label = ttk.Label(frame_engine, text=tr("Ключ DeepL API:"))
        self.api_key_label.grid(row=0, column=1, sticky="w", padx=(20, 0))
        self.deepl_key_entry = ttk.Entry(
            frame_engine, textvariable=self.deepl_key_var, width=30,
            state="disabled",
        )
        self.deepl_key_entry.grid(row=1, column=1, sticky="w", padx=(20, 0), pady=(2, 0))

        # Поля адреса/запуска для LibreTranslate и Translate Gemma живут
        # в ОДНИХ И ТЕХ ЖЕ ячейках грида (row0-1, column2-3) и просто
        # показываются/скрываются через grid()/grid_remove() в
        # _on_engine_changed() в зависимости от выбранного движка — так
        # уже введённые значения не теряются при переключении туда и
        # обратно (grid_remove(), в отличие от destroy(), не забывает
        # свои прежние grid()-параметры).
        self.libre_url_label = ttk.Label(frame_engine, text=tr("Адрес LibreTranslate:"))
        self.libre_url_label.grid(row=0, column=2, sticky="w", padx=(20, 0))
        self.libre_url_entry = ttk.Entry(frame_engine, textvariable=self.libre_url_var, width=22)
        self.libre_url_entry.grid(row=1, column=2, sticky="w", padx=(20, 0), pady=(2, 0))

        # Правая часть строки — «Проверка / Запуск / Кэш». Колонки 3–5 растягиваются
        # вместе с окном (weight=1), а каждая пара «подпись + кнопка» лежит в своей
        # ячейке по центру колонки: промежутки между блоками и до краёв получаются
        # равными — так же, как у кнопок «Редактор сохранений» / «Мастер установки».
        for _col in (3, 4, 5):
            frame_engine.columnconfigure(_col, weight=1)

        def engine_cell(label_text, button_text, command, column):
            cell = ttk.Frame(frame_engine)
            label = ttk.Label(cell, text=label_text)
            label.grid(row=0, column=0, sticky="w")
            button = ttk.Button(cell, text=button_text, command=command)
            button.grid(row=1, column=0, sticky="w", pady=(2, 0))
            cell.grid(row=0, column=column, rowspan=2, sticky="n", padx=8)
            return cell, label, button

        # Запуск локальных движков: у каждого своя ячейка в колонке 4 — показывается
        # только ячейка выбранного движка (см. _on_engine_changed).
        (self.launch_libre_cell, self.launch_libre_label, self.launch_libre_btn) = engine_cell(
            tr("Только для LibreTranslate:"), tr("Запустить LibreTranslate"),
            self._start_launch_libretranslate, 4)

        self.gemma_url_label = ttk.Label(frame_engine, text=tr("Адрес Translate Gemma:"))
        self.gemma_url_label.grid(row=0, column=2, sticky="w", padx=(20, 0))
        self.gemma_url_entry = ttk.Entry(frame_engine, textvariable=self.gemma_url_var, width=22)
        self.gemma_url_entry.grid(row=1, column=2, sticky="w", padx=(20, 0), pady=(2, 0))

        (self.launch_gemma_cell, self.gemma_launch_label, self.launch_gemma_btn) = engine_cell(
            tr("Только для Translate Gemma:"), tr("Запустить Translate Gemma"),
            self._start_launch_gemma, 4)

        self.gemma4_url_label = ttk.Label(frame_engine, text=tr("Адрес Gemma 4:"))
        self.gemma4_url_label.grid(row=0, column=2, sticky="w", padx=(20, 0))
        self.gemma4_url_entry = ttk.Entry(frame_engine, textvariable=self.gemma4_url_var, width=22)
        self.gemma4_url_entry.grid(row=1, column=2, sticky="w", padx=(20, 0), pady=(2, 0))

        (self.launch_gemma4_cell, self.gemma4_launch_label, self.launch_gemma4_btn) = engine_cell(
            tr("Только для Gemma 4:"), tr("Запустить Gemma 4"),
            self._start_launch_gemma4, 4)

        # Очистка кэша выбранного переводчика (для любого движка) — правее кнопки запуска.
        (self.clear_cache_cell, self.clear_cache_label, self.clear_cache_btn) = engine_cell(
            tr("Кэш:"), tr("Очистить кэш переводчика"), self._clear_cache, 5)

        # Проверка переводчика (для любого движка): ничего не запускает и не
        # меняет, только отправляет тестовую строку и показывает ответ. Всегда
        # стоит в колонке 3 — левее «Запустить...» (у онлайновых движков — левее
        # галочки «Запомнить ключ», см. _on_engine_changed).
        (self.test_cell, self.test_label, self.test_btn) = engine_cell(
            tr("Проверка:"), tr("Проверить переводчик"), self._start_test_translator, 3)
        self.remember_keys_check = ttk.Checkbutton(
            frame_engine, text=tr("Запомнить ключ"), variable=self.remember_keys_var,
        )

        # --- Настройка Translate Gemma (отдельный блок, показывается
        # только для этого движка — см. _on_engine_changed) -------------
        self.group_gemma = self._make_llama_group(
            tr("Настройка Translate Gemma"), tr("Модель Translate Gemma .gguf:"),
            self.gemma_model_path_var, self._choose_gemma_model_file,
            self.gemma_ngl_var, self.gemma_np_var, self.gemma_ctx_var, self.gemma_ntokens_var,
            tr("По умолчанию:  -ngl {0}  /  -np {1}  /  -c {2}  /  -n {3}  /  MTP {4}  "
            "(пустые поля = эти значения)")
            .format(translate_gemma.DEFAULT_NGL, translate_gemma.DEFAULT_NP,
                    translate_gemma.DEFAULT_CTX, translate_gemma.DEFAULT_N_PREDICT,
                    translate_gemma.DEFAULT_MTP),
            mtp_var=self.gemma_mtp_var,
        )
        self.group_gemma4 = self._make_llama_group(
            tr("Настройка Gemma 4"), tr("Модель Gemma 4 .gguf:"),
            self.gemma4_model_path_var, self._choose_gemma4_model_file,
            self.gemma4_ngl_var, self.gemma4_np_var, self.gemma4_ctx_var, self.gemma4_ntokens_var,
            tr("По умолчанию:  -ngl {0}  /  -np {1}  /  -c {2}  /  -n {3}  /  MTP {4}  "
            "(пустые поля = эти значения)")
            .format(gemma4_translate.DEFAULT_NGL, gemma4_translate.DEFAULT_NP,
                    gemma4_translate.DEFAULT_CTX, gemma4_translate.DEFAULT_N_PREDICT,
                    gemma4_translate.DEFAULT_MTP),
            mtp_var=self.gemma4_mtp_var,
        )

        # --- Две группы: Настройка перевода / Настройки языка -----------
        self.frame_groups = ttk.Frame(self)
        frame_groups = self.frame_groups
        frame_groups.pack(fill="x", **pad)
        frame_groups.columnconfigure(0, weight=1)
        frame_groups.columnconfigure(1, weight=1)

        group_translate = ttk.LabelFrame(frame_groups, text=tr("Настройка перевода"))
        group_translate.grid(row=0, column=0, sticky="nwe", padx=(0, 8))
        group_lang = ttk.LabelFrame(frame_groups, text=tr("Настройки языка"))
        group_lang.grid(row=0, column=1, sticky="nwe", padx=(8, 0))

        def field_cell(group, column):
            """Колонка «подпись над полем». Колонка группы тянется вместе с окном
            (weight=1), а сама ячейка стоит в ней по центру — поля распределяются
            с равными промежутками между собой и до краёв группы."""
            cell = ttk.Frame(group)
            cell.grid(row=0, column=column, sticky="n", padx=8, pady=(4, 4))
            group.columnconfigure(column, weight=1)
            return cell

        def put_field(label, widget):
            label.grid(row=0, column=0, sticky="w")
            widget.grid(row=1, column=0, sticky="w", pady=(2, 0))

        tr_c0 = field_cell(group_translate, 0)
        tr_c1 = field_cell(group_translate, 1)
        tr_c2 = field_cell(group_translate, 2)

        self.marker_combo = ttk.Combobox(
            tr_c0, textvariable=self.marker_var, width=18,
            values=marker_presets(),
        )
        put_field(ttk.Label(tr_c0, text=tr("Разделитель:")), self.marker_combo)

        self.batch_items_label = ttk.Label(tr_c1, text=tr("Строк в пачке:"))
        self.batch_items_var = tk.StringVar(value="")
        self.batch_items_entry = ttk.Entry(tr_c1, textvariable=self.batch_items_var, width=8)
        put_field(self.batch_items_label, self.batch_items_entry)

        self.batch_delay_label = ttk.Label(tr_c2, text=tr("Задержка запросов, сек:"))
        self.batch_delay_var = tk.StringVar(value="")
        self.batch_delay_entry = ttk.Entry(tr_c2, textvariable=self.batch_delay_var, width=8)
        put_field(self.batch_delay_label, self.batch_delay_entry)

        # Выбор промпта — на тех же ячейках, что и «Строк в пачке» (у
        # нейросетевых движков пакетов нет, а у пакетных нет промпта), см.
        # _on_engine_changed().
        self.prompt_label = ttk.Label(tr_c1, text=tr("Промпт:"))
        self.prompt_combo = ttk.Combobox(
            tr_c1, textvariable=self.prompt_var, state="readonly", width=10,
            values=[label for label, _f in prompts.list_prompts()],
            postcommand=self._refresh_prompt_list,
        )
        put_field(self.prompt_label, self.prompt_combo)
        # «Тип перевода» — правее промпта (на ячейках «Задержка запросов», которых у
        # нейросетевых движков нет), см. _on_engine_changed().
        self.mode_label = ttk.Label(tr_c2, text=tr("Тип перевода:"))
        self.mode_combo = ttk.Combobox(
            tr_c2, textvariable=self.mode_var, state="readonly", width=11,
            values=mode_choices(),
        )
        put_field(self.mode_label, self.mode_combo)
        self.mode_combo.bind("<<ComboboxSelected>>", self._on_mode_changed)
        self.batch_defaults_label = ttk.Label(group_translate, text="", justify="center")
        self.batch_defaults_label.grid(row=2, column=0, columnspan=3, padx=8, pady=(2, 0))
        self.batch_note_label = ttk.Label(
            group_translate,
            text=tr("(оставьте поля пустыми, чтобы использовать эти значения)"),
        )
        self.batch_note_label.grid(row=3, column=0, columnspan=3, padx=8, pady=(6, 8))
        # Галочки — одним блоком по центру группы (внутри блока выровнены по левому краю).
        gender_cell = ttk.Frame(group_translate)
        gender_cell.grid(row=4, column=0, columnspan=3)
        # Включается только для Gemma 4 (см. _on_engine_changed). Translate
        # Gemma и так получает имя говорящего через RULES в контекстном режиме.
        self.gender_check = ttk.Checkbutton(
            gender_cell, text=tr("Учитывать пол говорящего"),
            variable=self.gender_var, state="disabled",
            command=self._update_gender_widgets,
        )
        self.gender_check.grid(row=0, column=0, sticky="w", pady=(0, 2))
        # Доступна только вместе с «Согласованием по роду».
        self.player_female_check = ttk.Checkbutton(
            gender_cell, text=tr("Игрок — женский персонаж"),
            variable=self.player_female_var, state="disabled",
        )
        self.player_female_check.grid(row=1, column=0, sticky="w", pady=(0, 8))

        lg_c0 = field_cell(group_lang, 0)
        lg_c1 = field_cell(group_lang, 1)
        lg_c2 = field_cell(group_lang, 2)
        self.src_combo = ttk.Combobox(
            lg_c0, textvariable=self.src_lang_var, state="readonly", width=16,
            values=lang_choices(),
        )
        put_field(ttk.Label(lg_c0, text=tr("Язык оригинала:")), self.src_combo)
        self.dest_combo = ttk.Combobox(
            lg_c1, textvariable=self.dest_lang_var, state="readonly", width=16,
            values=lang_choices(),
        )
        put_field(ttk.Label(lg_c1, text=tr("Язык перевода:")), self.dest_combo)
        self.dest_combo.bind("<<ComboboxSelected>>", self._on_dest_lang_changed)
        # Код перевода — только для чтения: его подставляет программа по
        # «Языку перевода».
        self.lang_code_entry = ttk.Entry(
            lg_c2, textvariable=self.lang_code_var, width=8, state="readonly",
        )
        put_field(ttk.Label(lg_c2, text=tr("Код перевода:")), self.lang_code_entry)

        self.generate_tl_btn = ttk.Button(
            group_lang, text=tr("Сгенерировать файлы перевода"),
            command=self._generate_tl_files, state="disabled",
        )
        self.generate_tl_btn.grid(row=2, column=0, columnspan=3, sticky="we", padx=8, pady=(6, 3))
        # Экспериментальный встроенный генератор (без Ren'Py SDK, только
        # НОВАЯ языковая папка) — см. renpy_tl_generator.py.
        self.generate_tl_experimental_btn = ttk.Button(
            group_lang, text=tr("Экспериментально — создать без SDK"),
            command=self._generate_tl_files_experimental, state="disabled",
        )
        self.generate_tl_experimental_btn.grid(
            row=3, column=0, columnspan=3, sticky="we", padx=8, pady=(3, 8),
        )

        # --- Опции + кнопки перевода/шрифтов -----------------------------
        frame_opts = ttk.Frame(self)
        frame_opts.pack(fill="x", **pad)
        # Три колонки одинаково тянутся вместе с окном, каждая — ячейка по центру:
        # промежутки между колонками и до краёв окна равные.
        opt_cells = []
        for _col in range(3):
            frame_opts.columnconfigure(_col, weight=1)
            cell = ttk.Frame(frame_opts)
            cell.grid(row=0, column=_col, sticky="n", padx=8)
            opt_cells.append(cell)
        opt0, opt1, opt2 = opt_cells
        ttk.Checkbutton(
            opt0, text=tr("Перезаписывать уже переведённые строки"),
            variable=self.overwrite_var,
        ).grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(
            opt1, text=tr("Использовать кэш переводов"),
            variable=self.use_cache_var,
        ).grid(row=0, column=0, sticky="w")
        self.translate_names_check = ttk.Checkbutton(
            opt2, text=tr("Применить локализованные имена"),
            variable=self.translate_names_var, command=self._on_translate_names_toggled,
        )
        self.translate_names_check.grid(row=0, column=0, sticky="w")

        frame_btns_left = ttk.Frame(opt0)
        frame_btns_left.grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.start_btn = ttk.Button(frame_btns_left, text=tr("Начать перевод"), command=self._start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(frame_btns_left, text=tr("Остановить"), command=self._stop, state="disabled")
        self.stop_btn.pack(side="left", padx=(8, 0))

        self.update_fonts_btn = ttk.Button(
            opt1, text=tr("Обновить шрифты, включить язык"),
            command=self._start_update_fonts, state="disabled",
        )
        self.update_fonts_btn.grid(row=1, column=0, sticky="w", pady=(8, 0))

        self.editor_btn = ttk.Button(
            opt2, text=tr("Редактор переводов"), command=self._open_editor,
        )
        self.editor_btn.grid(row=1, column=0, sticky="w", pady=(8, 0))


        self.status_var = tk.StringVar(value="")
        self.eta_var = tk.StringVar(value="")
        row_status = ttk.Frame(self)
        row_status.pack(fill="x", padx=8, pady=2)
        status_label = ttk.Label(row_status, textvariable=self.status_var)
        status_label.pack(side="left", pady=3)
        ttk.Label(row_status, textvariable=self.eta_var).pack(side="right")

        # Список шрифтов: в строке состояния, ровно под кнопкой обновления шрифтов.
        self.game_font_var = tk.StringVar(
            value=self.settings.get("game_font") or user_fonts.DEFAULT_NAME)
        self.font_combo = ttk.Combobox(
            self, textvariable=self.game_font_var, state="readonly",
            postcommand=self._refresh_fonts,
        )

        def place_font_combo(_event=None):
            # Список шрифтов — под кнопкой обновления шрифтов, по её центру, но
            # немного уже самой кнопки. Положение пересчитывается при любом
            # изменении размеров окна, поэтому он «едет» вместе с кнопкой.
            if not self.expert_mode_var.get():
                self.font_combo.place_forget()
                return
            btn_w = self.update_fonts_btn.winfo_width()
            if btn_w <= 1:
                return
            width = max(110, int(btn_w * 0.78))
            x = (self.update_fonts_btn.winfo_rootx() - row_status.winfo_rootx()
                 + (btn_w - width) // 2)
            if x > 0:
                self.font_combo.place(in_=row_status, x=x, rely=0.5, anchor="w", width=width)
                status_label.configure(wraplength=max(x - 8, 100))

        # Перерасчёт откладывается до конца раскладки (after_idle): при растягивании окна
        # кнопка переезжает вместе со своей ячейкой, и в момент самого события её
        # координаты на экране ещё старые.
        placing = {"pending": False}

        def place_font_combo_later(_event=None):
            if placing["pending"]:
                return
            placing["pending"] = True

            def run():
                placing["pending"] = False
                place_font_combo()
            self.after_idle(run)

        for _w in (row_status, frame_opts, opt1, self.update_fonts_btn):
            _w.bind("<Configure>", place_font_combo_later, add="+")
        self.lang_code_var.trace_add("write", lambda *_a: self._refresh_fonts(reset_to_default=True))
        self._refresh_fonts()
        self.progress = ttk.Progressbar(self, mode="determinate")
        self.progress.pack(fill="x", **pad)

        row_log_header = ttk.Frame(self)
        row_log_header.pack(fill="x", padx=8)
        ttk.Label(row_log_header, text=tr("Журнал:")).pack(side="left")
        ttk.Button(
            row_log_header, text=tr("Сохранить журнал в файл..."),
            command=self._save_log,
        ).pack(side="right")
        log_frame = ttk.Frame(self)
        log_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.log_text = tk.Text(log_frame, wrap="word")
        self.log_text.bind("<Key>", self._log_text_keypress)
        scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")

        # Упрощённый экран использует те же переменные и обработчики, что и
        # экспертный: смена режима не сбрасывает выбранные игру и параметры.
        self._shared_widgets = [row_status, self.progress, row_log_header, log_frame]
        self._expert_widgets = [w for w in self.winfo_children() if w not in self._shared_widgets]
        self._expert_pack_options = [
            (w, w.pack_info()) for w in self._expert_widgets if w.winfo_manager() == "pack"
        ]
        self._shared_pack_options = [(w, w.pack_info()) for w in self._shared_widgets]
        self.simple_frame = ttk.Frame(self)
        self._build_simple_ui()
        self._toggle_expert_mode(initial=True)

    def _build_simple_ui(self):
        pad = {"padx": 4, "pady": 4}
        top = ttk.Frame(self.simple_frame)
        top.pack(fill="x", **pad)
        ttk.Button(top, text=tr("Редактор сохранений"), command=self._open_save_editor,
                   state="disabled" if not self.project_path.get() else "normal").pack(side="left", expand=True, padx=(12, 0))
        ttk.Button(top, text=tr("Мастер установки"), command=self._open_wizard).pack(side="left", expand=True)
        simple_ui_lang = ttk.Combobox(top, textvariable=self.ui_lang_var, state="readonly", width=17,
                                      values=[name for name, _c in i18n.UI_LANGUAGES])
        simple_ui_lang.pack(side="right")
        ttk.Label(top, text="Language / Язык / 语言 / Idioma:").pack(side="right", padx=(0, 6))
        simple_ui_lang.bind("<<ComboboxSelected>>", self._on_ui_language_selected)
        ttk.Label(self.simple_frame, text=tr("Папка игры:")).pack(anchor="w", padx=8)
        path_row = ttk.Frame(self.simple_frame)
        path_row.pack(fill="x", padx=8, pady=(0, 4))
        ttk.Entry(path_row, textvariable=self.project_path).pack(side="left", fill="x", expand=True)
        ttk.Button(path_row, text=tr("Обзор..."), command=self._choose_folder).pack(side="left", padx=(6, 0))
        self.simple_expert_check = ttk.Checkbutton(
            self.simple_frame, text=tr("Экспертный режим"), variable=self.expert_mode_var,
            command=self._toggle_expert_mode,
        )
        self.simple_expert_check.pack(anchor="e", padx=8, pady=(0, 2))
        controls = ttk.Frame(self.simple_frame)
        controls.pack(fill="x", padx=8, pady=(4, 8))
        languages = ttk.LabelFrame(controls, text=tr("Настройки языка"))
        languages.pack(side="left", fill="both", expand=True, padx=(0, 8))
        engine = ttk.LabelFrame(controls, text=tr("Переводчик:"))
        engine.pack(side="left", fill="both", expand=True)
        lang_row = ttk.Frame(languages)
        lang_row.pack(fill="x", padx=6, pady=6)
        for label, variable in ((tr("Язык оригинала:"), self.src_lang_var),
                                (tr("Язык перевода:"), self.dest_lang_var)):
            cell = ttk.Frame(lang_row)
            cell.pack(side="left", fill="x", expand=True, padx=4)
            ttk.Label(cell, text=label).pack(anchor="w")
            combo = ttk.Combobox(cell, textvariable=variable, state="readonly", width=16, values=lang_choices())
            combo.pack(fill="x")
            if variable is self.dest_lang_var:
                combo.bind("<<ComboboxSelected>>", self._on_dest_lang_changed)
        self.simple_engine_combo = ttk.Combobox(engine, textvariable=self.engine_var, state="readonly",
                                                values=engine_choices())
        self.simple_engine_combo.pack(fill="x", padx=6, pady=2)
        self.simple_engine_combo.bind("<<ComboboxSelected>>", self._on_engine_changed)
        self.simple_save_editor_btn = top.winfo_children()[0]
        buttons = ttk.Frame(engine)
        buttons.pack(anchor="center", padx=6, pady=(2, 6))
        self.simple_start_btn = ttk.Button(buttons, text=tr("Начать перевод"), command=self._start_simple)
        self.simple_start_btn.pack(side="left")
        self.simple_stop_btn = ttk.Button(buttons, text=tr("Остановить"), command=self._stop, state="disabled")
        self.simple_stop_btn.pack(side="left", padx=6)

    def _toggle_expert_mode(self, initial=False):
        expert = bool(self.expert_mode_var.get())
        if not initial:
            old_suffix = "simple" if expert else "expert"
            self.settings[f"window_width_{old_suffix}"] = max(1, self.winfo_width())
            self.settings[f"window_height_{old_suffix}"] = max(1, self.winfo_height())
        for widget in self._expert_widgets:
            manager = widget.winfo_manager()
            if manager == "pack":
                widget.pack_forget()
            elif manager == "place":
                widget.place_forget()
        for widget in self._shared_widgets:
            widget.pack_forget()
        if expert:
            self.simple_frame.pack_forget()
            for widget, options in self._expert_pack_options:
                widget.pack(**options)
            self.minsize(720, 680)
            self._on_engine_changed()
            self._refresh_fonts()
        else:
            self.simple_frame.pack(fill="x")
            self.minsize(520, 460)
            self.simple_save_editor_btn.configure(state="normal" if self.game_dir else "disabled")
        for widget, options in self._shared_pack_options:
            widget.pack(**options)
        suffix = "expert" if expert else "simple"
        width = self.settings.get(f"window_width_{suffix}", 900 if expert else 760)
        height = self.settings.get(f"window_height_{suffix}", 800 if expert else 520)
        self.geometry(f"{max(720 if expert else 520, int(width))}x{max(680 if expert else 460, int(height))}")
        self._save_settings() if not initial else None

    def _start_simple(self):
        """Оркестрация простого режима; экспертный запуск остаётся прежним."""
        if self.worker_thread is not None and self.worker_thread.is_alive():
            return
        self.stop_requested = False
        if not self.game_dir:
            messagebox.showerror(tr("Ошибка"), tr("Сначала выберите папку игры."))
            return
        key = (os.path.normcase(os.path.abspath(self.game_dir)), self.lang_code_var.get().strip())
        self._easy_state = self._easy_states.setdefault(
            key, {"key": key, "prepared": False, "generated": False,
                 "server_started": False, "pass": 0})
        self._easy_pipeline = self._easy_state
        self._easy_pipeline.update(marker=self.marker_var.get(), overwrite=self.overwrite_var.get(),
                                   use_cache=self.use_cache_var.get())
        self.simple_start_btn.configure(state="disabled")
        self.simple_stop_btn.configure(state="normal")
        self.overwrite_var.set(False)
        self.use_cache_var.set(True)
        self._save_settings()
        if not self._easy_pipeline["prepared"]:
            self._log(tr("Шаг 1/5: подготовка игры."))
            self._start_prepare()
        elif not self._easy_pipeline["generated"]:
            self._easy_after_prepare()
        elif self._easy_pipeline["pass"] is not None:
            self._easy_after_generation(resume=True)

    def _easy_state_for_current(self):
        if not self.game_dir:
            return None
        key = (os.path.normcase(os.path.abspath(self.game_dir)), self.lang_code_var.get().strip())
        state = self._easy_states.setdefault(
            key, {"key": key, "prepared": False, "generated": False,
                  "server_started": False, "pass": 0})
        self._easy_state = state
        return state

    def _easy_after_prepare(self):
        """Генерация языковых файлов тем же SDK worker'ом, что в экспертном режиме."""
        sdk_dir, sdk_info = self._resolve_sdk_dir()
        if not sdk_dir:
            choice = messagebox.askyesnocancel(
                tr("Не найден Ren'Py SDK"),
                tr("SDK недоступен. Да — открыть мастер установки SDK. Нет — создать файлы встроенным экспериментальным генератором."),
            )
            if choice is None:
                self._easy_pause()
                return
            if choice:
                self._easy_pause()
                self._open_wizard()
                return
            self._easy_start_experimental()
            return
        self._log(sdk_info)
        self.status_var.set(tr("Шаг 2/5: генерация файлов перевода через Ren'Py SDK..."))
        project_dir = game_patcher.project_root_of(self.game_dir)
        runner = self._make_translation_generation_runner()
        threading.Thread(
            target=runner.run_sdk,
            args=(sdk_dir, self.lang_code_var.get().strip(), project_dir), daemon=True,
        ).start()

    def _easy_start_experimental(self):
        self.status_var.set(tr("Шаг 2/5: экспериментальная генерация файлов перевода..."))
        runner = self._make_translation_generation_runner()
        threading.Thread(
            target=runner.run_experimental,
            args=(self.game_dir, self.lang_code_var.get().strip(),
                  os.path.join(self.game_dir, "tl", self.lang_code_var.get().strip()),
                  game_patcher.project_root_of(self.game_dir)), daemon=True,
        ).start()

    def _easy_after_generation(self, resume=False):
        lang_dir = os.path.join(self.game_dir, "tl", self.lang_code_var.get().strip())
        if not project.find_rpy_files(lang_dir):
            self._log(tr("Языковые файлы не найдены; пробую встроенный экспериментальный генератор."))
            self._easy_start_experimental()
            return
        engine = self._current_engine_key()
        if engine in ("gemma", "gemma4"):
            model_var = self.gemma_model_path_var if engine == "gemma" else self.gemma4_model_path_var
            if not self.gemma_llama_folder_var.get().strip() or not model_var.get().strip():
                if not self._easy_ask_model_paths(engine):
                    self._easy_pause()
                    return
            existing = self._server_info.get(engine)
            running = existing and existing.get("proc") and existing["proc"].poll() is None
            started = True if running else (self._start_launch_gemma4() if engine == "gemma4" else self._start_launch_gemma())
            if started:
                self._easy_pipeline["server_started"] = True
                self._easy_wait_for_server(engine)
            else:
                self._easy_pause()
            return
        if engine == "libretranslate":
            existing = self._server_info.get(engine)
            running = existing and existing.get("proc") and existing["proc"].poll() is None
            if not running:
                self._start_launch_libretranslate()
            self._easy_pipeline["server_started"] = True
            self._easy_wait_for_server(engine)
            return
        self._easy_start_translation_pass(0)

    def _easy_ask_model_paths(self, engine):
        model_var = self.gemma_model_path_var if engine == "gemma" else self.gemma4_model_path_var
        dlg = tk.Toplevel(self)
        dlg.title(tr("Настройка локальной модели"))
        dlg.transient(self)
        dlg.grab_set()
        folder_var = tk.StringVar(value=self.gemma_llama_folder_var.get())
        model_path_var = tk.StringVar(value=model_var.get())
        body = ttk.Frame(dlg, padding=12); body.pack(fill="both", expand=True)
        ttk.Label(body, text=tr("Папка llama.cpp:")).grid(row=0, column=0, sticky="w")
        ttk.Entry(body, textvariable=folder_var, width=52).grid(row=1, column=0, sticky="ew")
        ttk.Button(body, text=tr("Обзор..."), command=lambda: folder_var.set(filedialog.askdirectory() or folder_var.get())).grid(row=1, column=1, padx=6)
        ttk.Label(body, text=tr("Модель Gemma .gguf:")).grid(row=2, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(body, textvariable=model_path_var, width=52).grid(row=3, column=0, sticky="ew")
        ttk.Button(body, text=tr("Обзор..."), command=lambda: model_path_var.set(filedialog.askopenfilename(filetypes=[(tr("Модели GGUF"), "*.gguf"), (tr("Все файлы"), "*.*")]) or model_path_var.get())).grid(row=3, column=1, padx=6)
        result = {"ok": False}
        def accept():
            if not os.path.isdir(folder_var.get()) or not os.path.isfile(model_path_var.get()):
                messagebox.showerror(tr("Ошибка"), tr("Укажите существующую папку llama.cpp и файл модели .gguf."), parent=dlg)
                return
            self.gemma_llama_folder_var.set(folder_var.get())
            model_var.set(model_path_var.get())
            result["ok"] = True
            dlg.destroy()
        ttk.Button(body, text=tr("Продолжить"), command=accept).grid(row=4, column=0, sticky="w", pady=(10, 0))
        ttk.Button(body, text=tr("Отмена"), command=dlg.destroy).grid(row=4, column=1, sticky="e", pady=(10, 0))
        body.columnconfigure(0, weight=1)
        self.wait_window(dlg)
        return result["ok"]

    def _easy_wait_for_server(self, engine):
        self.status_var.set(tr("Шаг 3/5: жду готовности переводчика..."))
        url = (self.gemma_url_var.get() if engine == "gemma" else
               self.gemma4_url_var.get() if engine == "gemma4" else self.libre_url_var.get()).strip().rstrip("/")
        def poll():
            deadline = time.monotonic() + 900
            launch_grace = time.monotonic() + 45
            endpoint = url + ("/languages" if engine == "libretranslate" else "/health")
            while time.monotonic() < deadline:
                info = self._server_info.get(engine)
                if (info and info.get("proc") and info["proc"].poll() is not None
                        and time.monotonic() >= launch_grace):
                    self.log_queue.put(("__EASY_ERROR__", tr("Сервер переводчика завершился до сообщения готовности.")))
                    return
                try:
                    with urllib.request.urlopen(endpoint, timeout=3):
                        self.log_queue.put("__EASY_SERVER_READY__")
                        return
                except Exception:
                    time.sleep(1)
            self.log_queue.put(("__EASY_ERROR__", tr("Переводчик не сообщил о готовности за 15 минут.")))
        threading.Thread(target=poll, daemon=True).start()

    def _easy_start_translation_pass(self, pass_index):
        self._easy_pipeline["pass"] = pass_index
        self.marker_var.set("{tag{N}}" if pass_index == 0 else "@@{N}@@")
        self.overwrite_var.set(False)
        self.use_cache_var.set(True)
        self._log(tr("Шаг 4/5: перевод, проход {0}.").format(pass_index + 1))
        self._start()

    def _easy_finish(self):
        self.status_var.set("")
        if self._easy_pipeline is not None:
            self.marker_var.set(self._easy_pipeline.get("marker", self.marker_var.get()))
            self.overwrite_var.set(self._easy_pipeline.get("overwrite", False))
            self.use_cache_var.set(self._easy_pipeline.get("use_cache", True))
        info = self._server_info.pop(self._current_engine_key(), None)
        if info and info.get("proc") and info["proc"].poll() is None:
            gemma_launcher.stop_process(info["proc"])
        self._easy_pipeline = None
        self.start_btn.configure(state="normal")
        if hasattr(self, "simple_start_btn"):
            self.simple_start_btn.configure(state="normal")
            self.simple_stop_btn.configure(state="disabled")
        self._save_settings()

    def _easy_pause(self):
        """Keep completed stages and stop our local server for a clean resume."""
        if self._easy_pipeline is not None:
            self.marker_var.set(self._easy_pipeline.get("marker", self.marker_var.get()))
            self.overwrite_var.set(self._easy_pipeline.get("overwrite", False))
            self.use_cache_var.set(self._easy_pipeline.get("use_cache", True))
        engine = self._current_engine_key()
        info = self._server_info.pop(engine, None)
        if info and info.get("proc") and info["proc"].poll() is None:
            gemma_launcher.stop_process(info["proc"])
        if self._easy_state is not None:
            self._easy_state["server_started"] = False
        self._easy_pipeline = None
        self.simple_start_btn.configure(state="normal")
        self.simple_stop_btn.configure(state="disabled")
        self.status_var.set(tr("Перевод остановлен. Нажмите «Начать перевод», чтобы продолжить."))
        self._save_settings()

    def _easy_finish_translation(self, pending_report):
        self.status_var.set(tr("Шаг 5/5: применяю шрифт и завершаю проверки..."))
        info = self._server_info.pop(self._current_engine_key(), None)
        if info and info.get("proc") and info["proc"].poll() is None:
            gemma_launcher.stop_process(info["proc"])
        lang = self.lang_code_var.get().strip()
        self._refresh_fonts(reset_to_default=True)
        user_font = self._selected_user_font()
        def finish_worker():
            try:
                result = game_patcher.apply_all(
                    self.fonts_bundle_dir, self.game_dir, lang, log=self._log,
                    user_font=user_font,
                )
                game_patcher.write_default_language(self.game_dir, lang, self._log)
                self._fix_tl_ids(lang)
                if "error" in result.values():
                    self._log(tr("Шрифт применён с замечаниями; см. журнал."))
            except Exception as exc:
                self._log(tr("Не удалось автоматически применить шрифт: {0}").format(exc))
            self.log_queue.put(("__EASY_FINAL_REPORT__", pending_report))
        threading.Thread(target=finish_worker, daemon=True).start()

    # ------------------------------------------------------------------
    # Действия пользователя
    # ------------------------------------------------------------------
    def _make_llama_group(self, title, model_label, model_var, choose_model_cmd,
                          ngl_var, np_var, ctx_var, n_var, hint, mtp_var=None):
        """Блок настроек llama-server (Translate Gemma / Gemma 4). Папка
        llama.cpp у обоих движков общая (gemma_llama_folder_var)."""
        group = ttk.LabelFrame(self, text=title)
        group.columnconfigure(0, weight=1)

        ttk.Label(group, text=tr("Папка llama.cpp:")).grid(
            row=0, column=0, sticky="w", padx=8, pady=(6, 0))
        ttk.Label(group, text=tr("Загрузка GPU")).grid(
            row=0, column=1, sticky="w", padx=(16, 0), pady=(6, 0))
        ttk.Label(group, text=tr("Число потоков")).grid(
            row=0, column=2, sticky="w", padx=(16, 0), pady=(6, 0))

        row_folder = ttk.Frame(group)
        row_folder.grid(row=1, column=0, sticky="we", padx=8, pady=(2, 0))
        ttk.Entry(row_folder, textvariable=self.gemma_llama_folder_var).pack(
            side="left", fill="x", expand=True)
        ttk.Button(row_folder, text=tr("Обзор..."), command=self._choose_gemma_llama_folder).pack(
            side="left", padx=(6, 0))

        row_ngl = ttk.Frame(group)
        row_ngl.grid(row=1, column=1, sticky="w", padx=(16, 0), pady=(2, 0))
        ttk.Entry(row_ngl, textvariable=ngl_var, width=8).pack(side="left")
        ttk.Label(row_ngl, text="-ngl").pack(side="left", padx=(4, 0))

        row_np = ttk.Frame(group)
        row_np.grid(row=1, column=2, sticky="w", padx=(16, 0), pady=(2, 0))
        ttk.Entry(row_np, textvariable=np_var, width=8).pack(side="left")
        ttk.Label(row_np, text="-np").pack(side="left", padx=(4, 0))

        ttk.Label(group, text=model_label).grid(
            row=2, column=0, sticky="w", padx=8, pady=(8, 0))
        ttk.Label(group, text=tr("Контекстное окно")).grid(
            row=2, column=1, sticky="w", padx=(16, 0), pady=(8, 0))
        ttk.Label(group, text=tr("Токенов в ответе (max)")).grid(
            row=2, column=2, sticky="w", padx=(16, 0), pady=(8, 0))

        row_model = ttk.Frame(group)
        row_model.grid(row=3, column=0, sticky="we", padx=8, pady=(2, 0))
        ttk.Entry(row_model, textvariable=model_var).pack(side="left", fill="x", expand=True)
        ttk.Button(row_model, text=tr("Обзор..."), command=choose_model_cmd).pack(
            side="left", padx=(6, 0))

        row_ctx = ttk.Frame(group)
        row_ctx.grid(row=3, column=1, sticky="w", padx=(16, 0), pady=(2, 0))
        ttk.Entry(row_ctx, textvariable=ctx_var, width=8).pack(side="left")
        ttk.Label(row_ctx, text="-c").pack(side="left", padx=(4, 0))

        row_n = ttk.Frame(group)
        row_n.grid(row=3, column=2, sticky="w", padx=(16, 0), pady=(2, 0))
        ttk.Entry(row_n, textvariable=n_var, width=8).pack(side="left")
        ttk.Label(row_n, text="-n").pack(side="left", padx=(4, 0))

        if mtp_var is None:
            ttk.Label(group, text=hint).grid(
                row=4, column=0, columnspan=3, sticky="w", padx=8, pady=(6, 8))
        else:
            # Gemma 4: «Предлагать MTP токенов» + подсказка правее поля.
            row_mtp = ttk.Frame(group)
            row_mtp.grid(row=4, column=0, columnspan=3, sticky="w", padx=8, pady=(6, 8))
            ttk.Label(row_mtp, text=tr("Предлагать MTP токенов:")).pack(side="left")
            ttk.Entry(row_mtp, textvariable=mtp_var, width=6).pack(side="left", padx=(6, 18))
            ttk.Label(row_mtp, text=hint).pack(side="left")
        return group

    # ------------------------------------------------------------------
    # Мастер установки (setup_wizard.py)
    # ------------------------------------------------------------------
    def _open_wizard(self, auto=False):
        w = getattr(self, "_wizard", None)
        try:
            if w is not None and w.winfo_exists():
                w.lift()
                w.focus_force()
                return
        except Exception:
            pass
        self._wizard = setup_wizard.SetupWizard(
            self, self.script_dir, self.settings, on_apply=self._wizard_apply,
            log=None, auto=auto,
        )

    def _wizard_busy(self):
        w = getattr(self, "_wizard", None)
        try:
            return bool(w is not None and w.winfo_exists() and w.busy)
        except Exception:
            return False

    def _wizard_apply(self, updates):
        """Мастер сообщает установленные пути и настройки. Параметры запуска
        llama.cpp мастер не подставляет: их поля остаются пустыми, пока
        пользователь сам не введёт значения."""
        if updates.get("llama_folder"):
            self.gemma_llama_folder_var.set(updates["llama_folder"])
            self.settings["gemma_llama_folder"] = updates["llama_folder"]
        if updates.get("tg_model"):
            self.gemma_model_path_var.set(updates["tg_model"])
            self.settings["gemma_model_path"] = updates["tg_model"]
        if updates.get("g4_model"):
            self.gemma4_model_path_var.set(updates["g4_model"])
            self.settings["gemma4_model_path"] = updates["g4_model"]
        for model, mtp_name in (updates.get("mtp_choices") or {}).items():
            self.settings.setdefault("mtp_choices", {})[model] = mtp_name
        if updates.get("engine"):
            self.engine_var.set(engine_display(updates["engine"]))
            self._on_engine_changed()
        self.settings["wizard_done"] = True
        self._save_settings()
        if updates.get("sdk_installed"):
            self._update_renpy_info()

    def _choose_folder(self):
        path = filedialog.askdirectory(title=tr("Выберите папку игры"))
        if not path:
            return
        self.project_path.set(path)
        self._refresh_project_dirs(show_warnings=True)
        self._save_settings()

    def _choose_gemma_llama_folder(self):
        path = filedialog.askdirectory(
            title=tr("Выберите папку llama.cpp (там, где лежит llama-server.exe)")
        )
        if path:
            self.gemma_llama_folder_var.set(path)
            self.settings["gemma_llama_folder"] = path
            project.save_settings(self.settings_path, self.settings)

    def _choose_gemma_model_file(self):
        path = filedialog.askopenfilename(
            title=tr("Выберите файл модели Translate Gemma"),
            filetypes=[(tr("GGUF модели"), "*.gguf"), (tr("Все файлы"), "*.*")],
        )
        if path:
            self.gemma_model_path_var.set(path)
            self.settings["gemma_model_path"] = path
            project.save_settings(self.settings_path, self.settings)

    def _choose_gemma4_model_file(self):
        path = filedialog.askopenfilename(
            title=tr("Выберите файл модели Gemma 4"),
            filetypes=[(tr("GGUF модели"), "*.gguf"), (tr("Все файлы"), "*.*")],
        )
        if path:
            self.gemma4_model_path_var.set(path)
            self.settings["gemma4_model_path"] = path
            project.save_settings(self.settings_path, self.settings)

    def _int_or_default(self, raw, default, field_label):
        """Разбирает содержимое числового поля GUI: пустая строка →
        значение по умолчанию, иначе — целое число. Бросает ValueError с
        понятным текстом (имя поля) при нечисловом вводе — вызывающий
        код сам решает, как показать ошибку (messagebox или журнал)."""
        raw = (raw or "").strip()
        if not raw:
            return default
        try:
            return int(raw)
        except ValueError:
            raise ValueError(tr("«{0}» должно быть целым числом.").format(field_label))

    # ------------------------------------------------------------------
    # Чек-бокс «Применить локализованные имена» — подменяет/возвращает имена персонажей
    # (и, где задан свой шрифт, шрифт для имени) прямо в исходниках игры.
    # Срабатывает сразу по клику, а не при "Начать перевод" — см.
    # обсуждение в handoff-документе.
    # ------------------------------------------------------------------
    def _refresh_fonts(self, reset_to_default=False):
        """Обновляет список шрифтов под язык перевода (и подхватывает новые файлы)."""
        combo = getattr(self, "font_combo", None)
        if combo is None or not combo.winfo_exists():
            return
        lang = self.lang_code_var.get().strip()
        families = user_fonts.choices(os.path.join(self.fonts_bundle_dir, "fonts"), lang)
        combo.configure(values=list(families))
        if reset_to_default or self.game_font_var.get() not in families:
            self.game_font_var.set(user_fonts.default_name(families, lang))

    def _selected_user_font(self):
        """Файлы выбранного шрифта: {начертание: (путь, номер в ttc)} или None."""
        families = user_fonts.choices(
            os.path.join(self.fonts_bundle_dir, "fonts"), self.lang_code_var.get().strip())
        return families.get(self.game_font_var.get())

    def _on_translate_names_toggled(self):
        use_translated = self.translate_names_var.get()
        if not self.game_dir:
            messagebox.showerror(tr("Ошибка"), tr("Сначала выберите папку игры."))
            self.translate_names_var.set(not use_translated)
            return
        lang_dir = self._lang_dir_or_warn()
        if not lang_dir:
            self.translate_names_var.set(not use_translated)
            return
        character_names.migrate_legacy_names_file(lang_dir, log=self._log)
        names_path = os.path.join(lang_dir, character_names.NAMES_FILENAME)
        self.translate_names_check.configure(state="disabled")
        threading.Thread(
            target=self._apply_names_worker, args=(names_path, use_translated), daemon=True,
        ).start()

    def _apply_names_worker(self, names_path, use_translated):
        try:
            # Старые _character_names.txt не содержали what_font. Сохраняем
            # оригинальные значения из исходников до первой подмены, чтобы
            # их можно было корректно восстановить при отключении галочки.
            try:
                character_names.update_character_font_metadata(
                    self.game_dir, names_path, log=self._log
                )
            except Exception as e:
                self._log(
                    tr("Не удалось обновить метаданные what_font: {0}").format(e)
                )

            entries = character_names.parse_names_file(names_path)
            if not entries:
                self._log(
                    tr("Файл имён персонажей не найден или пуст ({0}). Сначала "
                    "нажмите «Сгенерировать файлы перевода» (он соберёт "
                    "имена), переведите файл {1} тем же способом, что и "
                    "остальные строки, и только потом включайте эту "
                    "галочку.").format(names_path, character_names.NAMES_FILENAME)
                )
                return

            light_font = None
            regular_font = None
            user_font = self._selected_user_font()
            if use_translated and user_font:
                light_face = user_font.get("light") or user_font.get("regular") or user_font.get("bold")
                regular_face = user_font.get("regular") or user_font.get("bold") or user_font.get("light")
                light_font = user_fonts.game_name(light_face)
                regular_font = user_fonts.game_name(regular_face)
            elif use_translated and os.path.isdir(self.fonts_bundle_dir):
                try:
                    light_font = game_patcher.find_light_font(self.fonts_bundle_dir)
                except game_patcher.FontsNotFoundError as e:
                    self._log(tr("ОШИБКА: {0}").format(e))
                try:
                    regular_font, _bold_font = game_patcher.find_font_files(self.fonts_bundle_dir)
                except game_patcher.FontsNotFoundError as e:
                    self._log(tr("ОШИБКА поиска Regular: {0}").format(e))

            if light_font and not os.path.isfile(
                    os.path.join(self.game_dir, *light_font.split("@")[-1].split("/"))):
                self._log(
                    tr("Запасной шрифт {0} не найден в папке игры — нажмите «Обновить "
                    "шрифты, включить язык», затем включите галочку заново. Шрифты имён "
                    "персонажей со своим who_font пока не меняются.").format(light_font)
                )
                light_font = None

            if regular_font and not os.path.isfile(
                    os.path.join(self.game_dir, *regular_font.split("@")[-1].split("/"))):
                self._log(
                    tr("Шрифт Regular {0} не найден в папке игры — нажмите «Обновить "
                    "шрифты, включить язык», затем включите галочку заново.").format(regular_font)
                )
                regular_font = None

            self._log(
                tr("{0} имена персонажей ({1} записей в файле)...")
                .format(
                    tr("Применяю переведённые") if use_translated else tr("Возвращаю оригинальные"),
                    len(entries),
                )
            )
            apply_kwargs = {"light_font_rel": light_font, "log": self._log}
            try:
                apply_parameters = inspect.signature(
                    character_names.apply_character_names
                ).parameters
            except (TypeError, ValueError):
                apply_parameters = {}

            if "regular_font_rel" in apply_parameters:
                apply_kwargs["regular_font_rel"] = regular_font
            elif use_translated:
                self._log(
                    tr("Замена индивидуального what_font пока недоступна: "
                       "текущий character_names.py ещё не поддерживает regular_font_rel.")
                )

            stats = character_names.apply_character_names(
                self.game_dir, entries, use_translated, **apply_kwargs
            )
            self._log(
                tr("Готово: применено — {0} из {1}{2}.").format(
                    stats["changed"], len(entries),
                    tr(", не переведено (пропущено): {0}").format(stats["untranslated"])
                    if stats["untranslated"] else "",
                )
            )
        except Exception as e:
            self._log(tr("Неожиданная ошибка при работе с именами персонажей: {0}").format(e))
        finally:
            self.log_queue.put(("__ENABLE_WIDGET__", "translate_names_check"))

    def _refresh_project_dirs(self, show_warnings):
        """Обновляет self.game_dir/self.tl_dir и связанные элементы UI
        по текущему self.project_path. Общая логика для выбора папки
        игры и для обновления после автогенерации файлов перевода через
        Ren'Py SDK (тогда предупреждения не нужны — мы только что сами
        создали эти файлы)."""
        path = self.project_path.get()
        self.game_dir = project.find_game_dir(path)
        self._update_renpy_info()
        self.prepare_btn.configure(state="normal" if self.game_dir else "disabled")
        self.generate_tl_btn.configure(state="normal" if self.game_dir else "disabled")
        self.generate_tl_experimental_btn.configure(state="normal" if self.game_dir else "disabled")
        self.update_fonts_btn.configure(state="normal" if self.game_dir else "disabled")
        self.delete_rpa_btn.configure(state="normal" if self.game_dir else "disabled")
        self.save_editor_btn.configure(state="normal" if self.game_dir else "disabled")
        if hasattr(self, "simple_save_editor_btn"):
            self.simple_save_editor_btn.configure(state="normal" if self.game_dir else "disabled")

        # Папка game/tl создаётся самим Ren'Py SDK («Сгенерировать файлы
        # перевода») — при первом выборе папки игры её вполне ожидаемо ещё
        # нет, поэтому предупреждений здесь не нужно. Какая именно языковая
        # папка внутри неё используется, определяет «Код перевода».
        self.tl_dir = project.find_tl_dir(path)
        if self.game_dir:
            self._restore_quarantine_leftovers(game_patcher.project_root_of(self.game_dir))

    def _lang_dir_or_warn(self):
        """Папка перевода game/tl/<Код перевода> или None (с сообщением
        пользователю), если её нет."""
        self.tl_dir = project.find_tl_dir(self.project_path.get())
        if not self.tl_dir:
            messagebox.showerror(
                tr("Ошибка"),
                tr("В папке игры нет game/tl. Выберите папку игры и нажмите "
                "«Сгенерировать файлы перевода»."),
            )
            return None
        code = self.lang_code_var.get().strip()
        lang_dir = os.path.join(self.tl_dir, code)
        if not os.path.isdir(lang_dir):
            found = project.list_language_folders(self.tl_dir)
            messagebox.showerror(
                tr("Нет папки перевода"),
                tr("Папка game/tl/{0} не найдена. Нажмите «Сгенерировать файлы "
                "перевода» (Код перевода: {0}).{1}").format(
                    code,
                    tr("\n\nВ game/tl сейчас есть папки: {0}.").format(", ".join(found)) if found else "",
                ),
            )
            return None
        return lang_dir

    def _save_log(self):
        content = self.log_text.get("1.0", "end-1c")
        if not content.strip():
            messagebox.showinfo(tr("Журнал пуст"), tr("Пока нечего сохранять."))
            return
        logs_dir = os.path.join(self.script_dir, "logs")
        try:
            os.makedirs(logs_dir, exist_ok=True)
        except Exception as e:
            messagebox.showerror(tr("Ошибка"), tr("Не удалось создать папку logs: {0}").format(e))
            return
        raw_name = os.path.basename(os.path.normpath(self.project_path.get())) \
            if self.project_path.get() else ""
        game_name = raw_name or "game"
        timestamp = time.strftime("%Y-%m-%d_%H-%M-%S")
        filename = "{0}_{1}.txt".format(timestamp, game_name)
        path = os.path.join(logs_dir, filename)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
        except Exception as e:
            messagebox.showerror(tr("Ошибка"), tr("Не удалось сохранить журнал: {0}").format(e))
            return
        messagebox.showinfo(tr("Готово"), tr("Журнал сохранён:\n{0}").format(path))

    def _install_layout_independent_shortcuts(self):
        """Ctrl+C / Ctrl+V / Ctrl+X / Ctrl+A на любой раскладке (в том числе русской).
        Tk привязывает копирование к keysym «c», а при русской раскладке keysym другой
        (Cyrillic_es), поэтому стандартная привязка не срабатывает. Зато символ, который
        Windows присылает для Ctrl+буква, от раскладки не зависит: \x03 / \x16 / \x18 / \x01.
        Обработчик общий для всех окон программы (журнал, поля ввода, редактор, мастер)."""
        def on_ctrl_key(event):
            if event.keysym.lower() in ("c", "v", "x", "a", "insert"):
                return None                      # латинская раскладка — работают стандартные привязки Tk
            w = event.widget
            ch = event.char
            if ch == "\x03":
                w.event_generate("<<Copy>>")
            elif ch == "\x16":
                w.event_generate("<<Paste>>")
            elif ch == "\x18":
                w.event_generate("<<Cut>>")
            elif ch == "\x01":
                try:
                    if isinstance(w, tk.Text):
                        w.tag_add("sel", "1.0", "end-1c")
                    else:
                        w.select_range(0, "end")
                        w.icursor("end")
                except tk.TclError:
                    pass
            else:
                return None
            return "break"

        for cls in ("Text", "Entry", "TEntry", "TCombobox"):
            self.bind_class(cls, "<Control-KeyPress>", on_ctrl_key)

    def _log_text_keypress(self, event):
        """Журнал должен оставаться доступным только для чтения, но при
        этом свободно выделяться и копироваться (Ctrl+C, Ctrl+A). Text
        в состоянии 'disabled' в Tkinter иногда блокирует и копирование
        тоже — поэтому держим виджет 'normal' и просто игнорируем любой
        ввод, кроме навигации и копирования/выделения.

        На русской (и любой не-английской) раскладке клавиатуры Windows
        event.keysym для Ctrl+C возвращает не "c", а что-то вроде
        "Cyrillic_es" — раскладка подменяет опознанную клавишу, поэтому
        старая проверка по keysym попросту не срабатывала. Зато
        event.char для Ctrl+<буква> Windows отдаёт управляющий символ
        (Ctrl+C -> chr(3), Ctrl+A -> chr(1)) одинаково при любой
        раскладке — на него и опираемся в первую очередь."""
        ctrl = bool(event.state & 0x4)
        if ctrl and (event.char in ("\x03", "\x01") or event.keysym.lower() in ("c", "a", "insert")):
            return None
        if event.keysym in (
            "Up", "Down", "Left", "Right", "Prior", "Next", "Home", "End",
            "Shift_L", "Shift_R", "Control_L", "Control_R",
        ):
            return None
        return "break"

    def _current_engine_key(self):
        engine = self.engine_var.get()
        for key, name in ENGINE_CHOICES:
            if engine in (name, tr(name)):
                return key
        if engine.startswith("DeepL"):
            return "deepl"
        if engine.startswith("LibreTranslate"):
            return "libretranslate"
        if engine.startswith("Translate Gemma"):
            return "gemma"
        if engine.startswith("Gemma 4"):
            return "gemma4"
        return "google"

    def _on_engine_changed(self, _event=None):
        key = self._current_engine_key()
        # Поле ключа API: у Google (необязательный, без него — бесплатный
        # эндпоинт) и DeepL; для офлайн-движков скрыто.
        if key in ("google", "deepl"):
            self.api_key_label.configure(
                text=tr("Ключ Google API:") if key == "google" else tr("Ключ DeepL API:")
            )
            self.deepl_key_entry.configure(
                textvariable=self.google_key_var if key == "google" else self.deepl_key_var,
                state="normal",
            )
            self.api_key_label.grid()
            self.deepl_key_entry.grid()
        else:
            self.api_key_label.grid_remove()
            self.deepl_key_entry.grid_remove()

        online = key in ("google", "deepl")
        if online:
            # «Проверка» остаётся в колонке 3, «Запомнить ключ» — в колонке 4 (на месте запуска).
            self.remember_keys_check.grid(row=1, column=4, padx=8, pady=(2, 0))
        else:
            self.remember_keys_check.grid_remove()

        show_libre = key == "libretranslate"
        for w in (self.libre_url_label, self.libre_url_entry, self.launch_libre_cell):
            w.grid() if show_libre else w.grid_remove()

        show_gemma = key == "gemma"
        for w in (self.gemma_url_label, self.gemma_url_entry, self.launch_gemma_cell):
            w.grid() if show_gemma else w.grid_remove()

        show_gemma4 = key == "gemma4"
        for w in (self.gemma4_url_label, self.gemma4_url_entry, self.launch_gemma4_cell):
            w.grid() if show_gemma4 else w.grid_remove()

        expert_mode = bool(self.expert_mode_var.get())
        if show_gemma and expert_mode:
            self.group_gemma.pack(fill="x", padx=8, pady=6, before=self.frame_groups)
        else:
            self.group_gemma.pack_forget()
        if show_gemma4 and expert_mode:
            self.group_gemma4.pack(fill="x", padx=8, pady=6, before=self.frame_groups)
        else:
            self.group_gemma4.pack_forget()

        # Выбор промпта показывается только для нейросетевых движков. У
        # Translate Gemma он подменяет промпт для строк меню/интерфейса
        # (old/new), диалоги идут с контекстным промптом; у Gemma 4 —
        # промпт для всех строк.
        self._update_gender_widgets()
        show_prompt = show_gemma or show_gemma4
        for w in (self.prompt_label, self.prompt_combo, self.mode_label, self.mode_combo):
            w.grid() if show_prompt else w.grid_remove()

        # У Translate Gemma нет пакетного перевода (каждая строка зависит
        # от предыдущей) — поля "Строк в пачке"/"Задержка запросов" ей не
        # нужны и только загромождают интерфейс.
        show_batch_fields = not (show_gemma or show_gemma4)
        for w in (self.batch_items_label, self.batch_items_entry,
                  self.batch_delay_label, self.batch_delay_entry):
            w.grid() if show_batch_fields else w.grid_remove()

        # Подсказка про пустые поля относится к «Строк в пачке»/«Задержке»;
        # у нейросетевых движков этих полей нет — скрываем и подсказку.
        if show_gemma or show_gemma4:
            self.batch_note_label.grid_remove()
        else:
            self.batch_note_label.grid()

        if show_gemma or show_gemma4:
            self.batch_defaults_label.configure(text="")
        else:
            self._refresh_defaults_hint()
        if hasattr(self, "simple_frame") and not self.expert_mode_var.get():
            self.group_gemma.pack_forget()
            self.group_gemma4.pack_forget()

    def _refresh_defaults_hint(self):
        """Подсказка «по умолчанию» под полями пачки/задержки. У Google она
        зависит от того, введён ли ключ API (с ключом — свои значения)."""
        try:
            key = self._current_engine_key()
            if key not in ENGINE_DEFAULTS and key != "google":
                return
            if key == "google" and self.google_key_var.get().strip():
                key = "google_api"
            d = ENGINE_DEFAULTS[key]
            self.batch_defaults_label.configure(
                text=tr("по умолчанию:   {0} строк / {1} симв.   {2} с")
                .format(d["batch_items"], d["batch_chars"], d["delay"])
            )
        except (tk.TclError, AttributeError):
            pass

    def _update_lang_code(self):
        """Подставляет в «Код перевода» код выбранного «Языка перевода»."""
        dest = lang_code(self.dest_lang_var.get(), "ru")
        self.lang_code_var.set(renpy_lang_code(dest))

    def _on_dest_lang_changed(self, _event=None):
        self._update_lang_code()
        self._update_gender_widgets()

    def _log(self, msg):
        self.log_queue.put(msg)

    def _log_gap(self):
        """Пустая строка между блоками разных операций (если журнал не пуст и последняя
        строка ещё не пустая). Внутри одного блока такие строки не ставятся."""
        self.log_queue.put("__GAP__")

    def _insert_gap(self):
        if self.log_text.index("end-1c") == "1.0":
            return
        if self.log_text.get("end-3c", "end-1c").endswith("\n\n"):
            return
        self.log_text.insert("end", "\n")
        self.log_text.see("end")

    def _announce_long_operation(self):
        """Одно сообщение в начале долгой операции (распаковка, unrpyc, SDK): журнал может
        долго молчать, и пользователь должен знать, что это нормально."""
        self._log_gap()
        self._log(tr("Журнал может долго не обновляться (зависит напрямую от размера игры), "
                     "программа всё равно работает, даже если продолжительно нет никаких "
                     "обновлений. По окончанию работы ниже обязательно будет сообщение."))
        self._log_gap()

    def _poll_queue(self):
        try:
            while True:
                msg = self.log_queue.get_nowait()
                if isinstance(msg, tuple) and msg[0] == "__CALL__":
                    _tag, fn, done, holder = msg
                    try:
                        holder["v"] = fn()
                    except Exception as e:
                        holder["e"] = e
                    finally:
                        done.set()
                    continue
                if msg == "__GAP__":
                    self._insert_gap()
                    continue
                if msg == "__DONE__":
                    self._on_finished()
                    pending = getattr(self, "_pending_translation_report", None)
                    self._pending_translation_report = None
                    if self._easy_pipeline is not None:
                        if pending:
                            self._easy_pipeline["last_report"] = pending[0]
                            previous = self._easy_pipeline.get("stats") or {}
                            self._easy_pipeline["stats"] = {
                                key: previous.get(key, 0) + pending[1].get(key, 0)
                                for key in set(previous) | set(pending[1])
                            }
                        if self.stop_requested:
                            self._easy_pause()
                        elif self._easy_pipeline.get("pass") == 0:
                            self._easy_start_translation_pass(1)
                        else:
                            combined = (self._easy_pipeline.get("last_report"),
                                        self._easy_pipeline.get("stats", {})) if pending else None
                            self._easy_finish_translation(combined)
                    elif pending:
                        report, stats = pending
                        ui_report.TranslationReport(
                            self, report, stats, self._open_editor, self._start_update_fonts)
                    continue
                if msg == "__PREPARE_DONE__":
                    state = self._easy_state_for_current()
                    if state is not None:
                        state["prepared"] = True
                    self.prepare_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.generate_tl_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.generate_tl_experimental_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.update_fonts_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.delete_rpa_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.start_btn.configure(state="normal")
                    self.status_var.set("")
                    if self._easy_pipeline is not None:
                        if self.stop_requested:
                            self._easy_pause()
                        else:
                            self._easy_pipeline["prepared"] = True
                            self._easy_after_prepare()
                    continue
                if msg == "__GENERATE_TL_DONE__":
                    state = self._easy_state_for_current()
                    if state is not None:
                        state["generated"] = True
                    self.prepare_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.generate_tl_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.generate_tl_experimental_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.update_fonts_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.delete_rpa_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.start_btn.configure(state="normal")
                    self.status_var.set("")
                    self._refresh_project_dirs(show_warnings=False)
                    if self._easy_pipeline is not None:
                        if self.stop_requested:
                            self._easy_pause()
                        else:
                            self._easy_pipeline["generated"] = True
                            self._easy_after_generation()
                    continue
                if msg == "__EASY_SERVER_READY__":
                    if self._easy_pipeline is not None and not self.stop_requested:
                        self._easy_start_translation_pass(self._easy_pipeline.get("pass", 0))
                    elif self._easy_pipeline is not None:
                        self._easy_pause()
                    continue
                if isinstance(msg, tuple) and msg[0] == "__EASY_ERROR__":
                    messagebox.showerror(tr("Ошибка"), msg[1])
                    self._easy_pause()
                    continue
                if isinstance(msg, tuple) and msg[0] == "__EASY_FINAL_REPORT__":
                    pending = msg[1]
                    self._easy_finish()
                    if pending:
                        report, stats = pending
                        ui_report.TranslationReport(
                            self, report, stats, self._open_editor, self._start_update_fonts,
                            show_actions=False,
                        )
                    continue
                if msg == "__UPDATE_FONTS_DONE__":
                    self.prepare_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.generate_tl_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.generate_tl_experimental_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.update_fonts_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.delete_rpa_btn.configure(state="normal" if self.game_dir else "disabled")
                    self.start_btn.configure(state="normal")
                    self.status_var.set("")
                    continue
                if isinstance(msg, tuple) and msg[0] == "__TEST_RESULT__":
                    self._show_test_result(msg[1], msg[2])
                    continue
                if isinstance(msg, tuple) and msg[0] == "__ENABLE_WIDGET__":
                    widget = getattr(self, msg[1], None)
                    if widget is not None:
                        widget.configure(state="normal")
                    continue
                if isinstance(msg, tuple) and msg[0] == "__PHASE1_PROGRESS__":
                    _, done, total = msg
                    self.progress.configure(maximum=total, value=done)
                    self.status_var.set(
                        tr("Перевод строк: {0} / {1}").format(done, total)
                    )
                    # Сообщение (0, total) приходит прямо перед началом
                    # перевода — от него и отсчитываем прошедшее время.
                    if done == 0 or self._eta_start is None:
                        self._eta_start = time.monotonic()
                    self._eta_done = done
                    self._eta_total = total
                    continue
                if isinstance(msg, tuple) and msg[0] == "__PHASE2_PROGRESS__":
                    _, idx, total, rel = msg
                    self.progress.configure(maximum=total, value=idx)
                    self.status_var.set(
                        tr("Файл {0} / {1}: {2}").format(idx, total, rel)
                    )
                    # Фаза расстановки готовых переводов по файлам почти
                    # мгновенная — прогнозировать там нечего.
                    self._reset_eta()
                    continue
                self.log_text.insert("end", msg + "\n")
                self.log_text.see("end")
        except queue.Empty:
            pass
        self._refresh_eta()
        self.after(100, self._poll_queue)

    def _reset_eta(self):
        self._eta_start = None
        self._eta_done = 0
        self._eta_total = 0
        self.eta_var.set("")

    def _refresh_eta(self):
        """Обновляет подпись «Времени до завершения» — вызывается на
        каждом обороте опроса очереди (раз в 100 мс), поэтому обратный
        отсчёт идёт плавно, даже когда новых строк долго нет."""
        if self._eta_start is None:
            return
        elapsed = time.monotonic() - self._eta_start
        self.eta_var.set(eta.eta_text(self._eta_done, self._eta_total, elapsed))

    def _ensure_character_names_file(self):
        """Синхронно досоздаёт/обновляет game/tl/<язык>/_character_names.txt
        прямо перед стартом перевода (плюс переносит файл со старого,
        ошибочного имени .rpy, если он остался от прошлой версии
        программы — см. character_names.migrate_legacy_names_file()).
        Нужно на случай, если языковая папка была сгенерирована ДО
        появления в программе этой функции (или сам файл имён по
        какой-то причине не создался при «Сгенерировать файлы
        перевода») — тогда без этого файл так и не появился бы, а
        «Начать перевод» никак бы об этом не предупредил. Дешёвая
        операция (сканирование game/ и сравнение с уже известными
        кодами), поэтому безопасно делать синхронно, до запуска
        фонового потока перевода."""
        if not self.game_dir:
            return
        lang_folder = self.lang_code_var.get().strip()
        if not lang_folder:
            return
        lang_dir = os.path.join(self.game_dir, "tl", lang_folder)
        character_names.migrate_legacy_names_file(lang_dir, log=self._log)
        names_path = os.path.join(lang_dir, character_names.NAMES_FILENAME)
        try:
            character_names.update_character_names_file(self.game_dir, names_path, log=self._log)
        except Exception as e:
            self._log(tr("ОШИБКА при сборе имён персонажей: {0}").format(e))

    def _open_editor(self):
        """Окно «Редактор переводов» (ui_editor.py): ручная правка строк,
        которые не удалось перевести. Правленные вручную строки защищены
        от перезаписи при следующем автопереводе."""
        lang_dir = self._lang_dir_or_warn()
        if not lang_dir:
            return
        lang_folder = self.lang_code_var.get().strip()
        if self.worker_thread is not None and self.worker_thread.is_alive():
            messagebox.showinfo(
                tr("Идёт перевод"),
                tr("Пока идёт перевод, редактор открыть нельзя — программа и вы "
                "правили бы одни и те же файлы. Дождитесь окончания или нажмите «Остановить»."),
            )
            return
        if self._editor_open():
            self._editor.lift()
            self._editor.focus_force()
            return
        self._editor = ui_editor.EditorWindow(
            self, lang_dir, lang_folder, log=self._log,
            dest_code=lang_code(self.dest_lang_var.get(), "ru"),
            export_dir=self.script_dir, prompt_loader=self._export_prompt,
            initial_size=(self.settings.get("editor_width", 1300),
                          self.settings.get("editor_height", 650)),
            on_geometry_save=self._save_editor_geometry)

    def _save_editor_geometry(self, width, height):
        self._save_settings()
        self.settings["editor_width"] = max(900, int(width))
        self.settings["editor_height"] = max(480, int(height))
        project.save_settings(self.settings_path, self.settings)

    def _editor_open(self):
        w = getattr(self, "_editor", None)
        try:
            return bool(w is not None and w.winfo_exists())
        except Exception:
            return False

    def _export_prompt(self):
        """(текст выбранного в главном окне промпта | None, язык оригинала, язык
        перевода) — для файла экспорта строк из «Редактора переводов»."""
        src = lang_code(self.src_lang_var.get(), "en")
        dest = lang_code(self.dest_lang_var.get(), "ru")
        filename = prompts.file_for_label(self.prompt_var.get())
        text = prompts.load_file(filename, log=self._log, src_lang=src, dest_lang=dest) if filename else None
        return text, src, dest

    # ------------------------------------------------------------------
    # «Тип перевода» и перезапуск сервера
    # ------------------------------------------------------------------
    def _mode_code(self):
        """Код типа перевода по тексту из списка (на любом языке интерфейса)."""
        shown = self.mode_var.get()
        for code in gemma_launcher.TRANSLATION_MODES:
            if shown in (gemma_launcher.MODE_LABELS[code], mode_display(code)):
                return code
        return gemma_launcher.DEFAULT_MODE

    def _server_alive(self, base_url):
        """Отвечает ли что-нибудь на адресе llama-server (/health)."""
        try:
            urllib.request.urlopen(base_url.rstrip("/") + "/health", timeout=0.7).close()
            return True
        except urllib.error.HTTPError:
            return True          # сервер есть (например, ещё загружает модель — 503)
        except Exception:
            return False

    def _on_mode_changed(self, _event=None):
        """Смена «Типа перевода». Параметры выборки задаются при запуске llama-server,
        поэтому у уже запущенного сервера тип не изменится без перезапуска: предлагаем
        перезапустить (если сервер запущен этой программой) либо отменить смену."""
        engine = self._current_engine_key()
        if engine not in ("gemma", "gemma4"):
            return
        new_mode = self._mode_code()
        info = self._server_info.get(engine)
        title = "Translate Gemma" if engine == "gemma" else "Gemma 4"
        ours = bool(info) and info["proc"].poll() is None
        if info and not ours:
            self._server_info.pop(engine, None)      # окно сервера закрыли
            info = None
        if ours and new_mode == info["mode"]:
            return
        url_var = self.gemma_url_var if engine == "gemma" else self.gemma4_url_var
        default_url = translate_gemma.DEFAULT_URL if engine == "gemma" else gemma4_translate.DEFAULT_URL
        external = (not ours) and self._server_alive(url_var.get().strip() or default_url)
        if not ours and not external:
            return          # сервер не запущен — тип применится при запуске
        if self.worker_thread is not None and self.worker_thread.is_alive():
            messagebox.showinfo(
                tr("Тип перевода"),
                tr("Пока идёт перевод, сменить тип перевода нельзя: сервер пришлось бы "
                   "перезапускать. Дождитесь окончания или нажмите «Остановить»."))
            self._revert_mode(info)
            return
        if external:
            messagebox.showinfo(
                tr("Тип перевода"),
                tr("Сервер {0} уже запущен (не этой программой). Тип перевода применяется при "
                   "запуске сервера: закройте его окно и запустите заново кнопкой «Запустить …».")
                .format(title))
            return
        if not self._ask_restart_server(title):
            self._revert_mode(info)
            return
        started = self._start_launch_gemma(restart_proc=info["proc"]) if engine == "gemma" \
            else self._start_launch_gemma4(restart_proc=info["proc"])
        if not started:
            self._revert_mode(info)

    def _revert_mode(self, info):
        """Возвращает в списке тип, с которым сервер реально запущен."""
        if info:
            self.mode_var.set(mode_display(info["mode"]))

    def _ask_restart_server(self, title):
        """Окно «Перезапустить / Отменить». True — перезапустить."""
        result = {"ok": False}
        dlg = tk.Toplevel(self)
        dlg.title(tr("Тип перевода"))
        dlg.transient(self)
        dlg.resizable(False, False)
        ttk.Label(
            dlg, justify="left", wraplength=460,
            text=tr("Сервер {0} сейчас запущен. Тип перевода применяется при запуске сервера — "
                    "чтобы использовать новый тип, сервер нужно перезапустить.").format(title),
        ).pack(padx=16, pady=(14, 10), anchor="w")
        row = ttk.Frame(dlg)
        row.pack(fill="x", padx=16, pady=(0, 14))

        def choose(v):
            result["ok"] = v
            dlg.destroy()

        ttk.Button(row, text=tr("Перезапустить"), command=lambda: choose(True)).pack(side="left")
        ttk.Button(row, text=tr("Отменить"), command=lambda: choose(False)).pack(side="left", padx=(8, 0))
        dlg.protocol("WM_DELETE_WINDOW", lambda: choose(False))
        dlg.update_idletasks()
        dlg.grab_set()
        self.wait_window(dlg)
        return result["ok"]

    def _refresh_prompt_list(self):
        """Обновляет выпадающий список «Промпт» по файлам *.txt в папке
        prompts/ (вызывается при каждом открытии списка — новый файл
        появляется без перезапуска программы)."""
        items = prompts.list_prompts()
        labels = [label for label, _f in items]
        self.prompt_combo.configure(values=labels)
        if self.prompt_var.get() not in labels:
            self.prompt_var.set(labels[0] if labels else prompts.default_label())

    def _load_selected_prompt(self, src_code=None, dest_code=None):
        """(имя файла, текст) выбранного промпта, с языками из окна,
        подставленными вместо {SRC_LANG}/{DEST_LANG}. Встроенных промптов в
        программе нет: если в папке prompts пусто или выбранного файла нет /
        он пуст — показывает уведомление и возвращает (None, None)."""
        filename = prompts.file_for_label(self.prompt_var.get())
        if not filename:
            messagebox.showerror(
                tr("Нет промпта"),
                tr("Для перевода нейросетью нужен промпт, а в папке prompts нет "
                "выбранного файла.\n\nДобавьте файл с текстом промпта "
                "(*.txt, например prompt_1.txt) в папку:\n{0}\n\nи выберите его "
                "в списке «Промпт».").format(prompts.PROMPTS_DIR),
            )
            return None, None
        text = prompts.load_file(filename, log=self._log, src_lang=src_code, dest_lang=dest_code)
        if text is None:
            messagebox.showerror(
                tr("Пустой промпт"),
                tr("Файл промпта prompts/{0} пуст или не читается. Впишите в него "
                "текст промпта либо выберите другой промпт в списке.").format(filename),
            )
            return None, None
        return filename, text

    def _apply_marker_setting(self):
        """Читает поле «Разделитель» и включает нужный режим в core:
        «Без разделителя» либо маркер по шаблону. False — шаблон неверен
        (ошибка уже показана). Вызывать до старта рабочего потока."""
        marker_raw = self.marker_var.get().strip()
        if not marker_raw or marker_raw in (tr(core.NO_MARKER_LABEL), core.NO_MARKER_LABEL):
            core.set_no_markers()
            return True
        try:
            marker_open, marker_close = core.parse_marker_template(marker_raw)
        except ValueError as e:
            messagebox.showerror(tr("Неверный разделитель"), str(e))
            return False
        core.set_marker(marker_open, marker_close)
        return True

    def _start(self):
        self._save_settings()
        lang_dir = self._lang_dir_or_warn()
        if not lang_dir:
            return

        src_code = lang_code(self.src_lang_var.get(), "en")
        dest_code = lang_code(self.dest_lang_var.get(), "ru")
        if src_code == dest_code:
            if not messagebox.askyesno(
                tr("Одинаковый язык"),
                tr("Язык оригинала и язык перевода совпадают. Продолжить всё равно?"),
            ):
                return

        self._ensure_character_names_file()

        files = project.find_rpy_files(lang_dir)
        # Файл имён персонажей намеренно НЕ .rpy (иначе Ren'Py парсит его
        # как часть сценария игры и падает — см. character_names.py), так
        # что поиск по *.rpy выше его не находит. Для самого перевода
        # расширение не важно (core.py работает по содержимому строк, а не
        # по имени файла), поэтому просто добавляем его в список явно.
        names_path = os.path.join(lang_dir, character_names.NAMES_FILENAME)
        if os.path.isfile(names_path) and names_path not in files:
            files.append(names_path)
        if not files:
            messagebox.showinfo(tr("Нет файлов"), tr("В выбранной языковой папке нет .rpy файлов."))
            return

        engine = self._current_engine_key()

        if not self._apply_marker_setting():
            return

        # «Жёсткое согласование по полу»: Translate Gemma работает построчно, как Gemma 4.
        hard_gemma = (engine == "gemma" and self._gender_applicable()
                      and bool(self.gemma_hard_var.get()))

        if engine == "gemma" and not hard_gemma:
            try:
                gemma_np = self._int_or_default(
                    self.gemma_np_var.get(), translate_gemma.DEFAULT_NP, tr("Число потоков")
                )
                gemma_n_predict = self._int_or_default(
                    self.gemma_ntokens_var.get(), translate_gemma.DEFAULT_N_PREDICT,
                    tr("Токенов в ответе (max)"),
                )
            except ValueError as e:
                messagebox.showerror(tr("Неверное значение"), str(e))
                return
            gemma_url = self.gemma_url_var.get().strip() or translate_gemma.DEFAULT_URL

            ctx_prompt = prompts.load_context(log=self._log, src_lang=src_code, dest_lang=dest_code)
            if ctx_prompt is None:
                messagebox.showerror(
                    tr("Нет промпта для диалогов"),
                    tr("Translate Gemma переводит диалоги с контекстом, и для этого "
                    "нужен файл prompt_context.txt в папке:\n{0}\n\nДобавьте его "
                    "(с текстом промпта) и запустите перевод снова.").format(prompts.PROMPTS_DIR),
                )
                return
            _no_ctx_file, no_ctx_prompt = self._load_selected_prompt(src_code, dest_code)
            if no_ctx_prompt is None:
                return

            self.stop_requested = False
            runner = self._make_translation_runner(src_code, dest_code)
            self._translation_runner = runner
            self.start_btn.configure(state="disabled")
            self.stop_btn.configure(state="normal")
            self.progress.configure(maximum=len(files), value=0)
            if self._easy_pipeline is None:
                self.log_text.delete("1.0", "end")

            overwrite = self.overwrite_var.get()

            self.worker_thread = threading.Thread(
                target=runner.run_translate_gemma,
                args=(lang_dir, files, overwrite, gemma_url, gemma_np, gemma_n_predict,
                      ctx_prompt, no_ctx_prompt),
                daemon=True,
            )
            self.worker_thread.start()
            return

        gemma4_cfg = None
        gender_cfg = None
        if engine == "gemma4" or hard_gemma:
            try:
                if hard_gemma:
                    g4_np = self._int_or_default(
                        self.gemma_np_var.get(), translate_gemma.DEFAULT_NP, tr("Число потоков"))
                    g4_n = self._int_or_default(
                        self.gemma_ntokens_var.get(), translate_gemma.DEFAULT_N_PREDICT,
                        tr("Токенов в ответе (max)"))
                else:
                    g4_np = self._int_or_default(
                        self.gemma4_np_var.get(), gemma4_translate.DEFAULT_NP, tr("Число потоков"))
                    g4_n = self._int_or_default(
                        self.gemma4_ntokens_var.get(), gemma4_translate.DEFAULT_N_PREDICT,
                        tr("Токенов в ответе (max)"))
            except ValueError as e:
                messagebox.showerror(tr("Неверное значение"), str(e))
                return
            gender_mode = hard_gemma or (self._gender_applicable() and bool(self.gender_var.get()))
            player_female = gender_mode and bool(self.player_female_var.get())
            prompt_file, prompt_text = self._load_selected_prompt(src_code, dest_code)
            if prompt_text is None:
                return
            if gender_mode:
                self._log(
                    tr("Режим «Учитывать пол говорящего»: строки уходят как «Имя: текст» "
                    "(имя нужно модели для определения пола говорящего). Игрок: {0}.")
                    .format(tr("женский (Player (female))") if player_female
                            else tr("мужской (Player (male))"))
                )
            if hard_gemma:
                url = self.gemma_url_var.get().strip() or translate_gemma.DEFAULT_URL
            else:
                url = self.gemma4_url_var.get().strip() or gemma4_translate.DEFAULT_URL
            gemma4_cfg = {
                "url": url,
                "np": max(1, g4_np),
                "gender": gender_mode,
                "player_gender": "female" if player_female else "male",
                "n_predict": g4_n,
                "prompt": prompt_text,
                # Кэш — один на движок, без привязки к выбранному промпту.
                "cache_file": project.CACHE_FILENAME_TRANSLATEGEMMA if hard_gemma else None,
                "title": "Translate Gemma" if hard_gemma else "Gemma 4",
            }
        elif engine in ("google", "deepl", "libretranslate") and self._gender_applicable() \
                and bool(self.gender_var.get()):
            # «Учитывать пол говорящего» у онлайн-переводчиков: реплики одного говорящего
            # идут вместе, имя ставится один раз (Google — в начале объединённого текста,
            # DeepL — параметром context, Libre — в начале каждой строки).
            player_female = bool(self.player_female_var.get())
            gender_cfg = {"player_gender": "female" if player_female else "male", "engine": engine}
            where = {
                "google": (tr("в начале объединённого текста реплик")
                           if self.settings.get("google_speaker_join") == "inline"
                           else tr("в начале каждой строки")),
                "deepl": tr("через параметр context (без расхода символов)"),
                "libretranslate": tr("в начале каждой строки"),
            }[engine]
            self._log(
                tr("Режим «Учитывать пол говорящего»: реплики группируются по говорящему, имя "
                "передаётся переводчику {0}. Игрок: {1}.").format(
                    where,
                    tr("женский") if player_female else tr("мужской"))
            )

        deepl_key = self.deepl_key_var.get().strip()
        google_key = self.google_key_var.get().strip()
        if engine == "deepl" and not deepl_key:
            messagebox.showerror(
                tr("Нужен ключ DeepL"),
                tr("Для DeepL нужно вставить ключ API. Бесплатно получить его можно "
                "на странице https://www.deepl.com/pro-api (без привязки карты, "
                "тариф 'DeepL API Free')."),
            )
            return

        if engine == "deepl":
            for code in (src_code, dest_code):
                if not deepl_translate.is_language_supported(code):
                    messagebox.showerror(
                        tr("Язык не поддерживается"),
                        tr("DeepL не поддерживает язык «{0}» ({1}). Выберите другой "
                        "язык или другой переводчик (список поддерживаемых языков "
                        "— в инструкции).").format(lang_display(code), code),
                    )
                    return

        libre_url = self.libre_url_var.get().strip() or libretranslate_translate.DEFAULT_URL
        libre_key = self.libre_key_var.get().strip()
        if engine == "libretranslate":
            _ls, _ld = _libre_codes(src_code, dest_code)
            ok, why = libretranslate_translate.pair_status(libre_url, _ls, _ld)
            if ok is False:
                need = ",".join(libretranslate_launcher.languages_for_pair(src_code, dest_code))
                messagebox.showerror(
                    tr("LibreTranslate: нужны другие языки"),
                    tr("Запущенный LibreTranslate не может перевести {0} → {1}: {2}.\n\n"
                    "Закройте окно LibreTranslate и нажмите «Запустить LibreTranslate» "
                    "заново — программа загрузит нужные языки ({3}).").format(
                        src_code, dest_code, why, need),
                )
                return

        batch_items_raw = self.batch_items_var.get().strip()
        batch_delay_raw = self.batch_delay_var.get().strip()
        if engine in ("gemma", "gemma4"):
            # У Translate Gemma и Gemma 4 этих полей в интерфейсе нет (скрыты,
            # пачек и задержки у них нет) — не проверяем.
            batch_items_raw = batch_delay_raw = ""
        batch_items = None
        batch_delay = None
        try:
            if batch_items_raw:
                batch_items = int(batch_items_raw)
                if batch_items < 1:
                    raise ValueError
        except ValueError:
            messagebox.showerror(
                tr("Неверное значение"),
                tr("«Строк в пачке» должно быть целым числом больше нуля "
                "(или пустым — тогда используется значение по умолчанию)."),
            )
            return
        try:
            if batch_delay_raw:
                batch_delay = float(batch_delay_raw.replace(",", "."))
                if batch_delay < 0:
                    raise ValueError
        except ValueError:
            messagebox.showerror(
                tr("Неверное значение"),
                tr("«Задержка запросов» должна быть числом не меньше нуля "
                "(или пустым — тогда используется значение по "
                "умолчанию)."),
            )
            return

        self.stop_requested = False
        runner = self._make_translation_runner(src_code, dest_code)
        self._translation_runner = runner
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.progress.configure(maximum=len(files), value=0)
        if self._easy_pipeline is None:
            self.log_text.delete("1.0", "end")

        overwrite = self.overwrite_var.get()
        use_cache = self.use_cache_var.get()

        self.worker_thread = threading.Thread(
            target=runner.run_standard,
            args=(lang_dir, files, src_code, dest_code, overwrite, use_cache,
                  "gemma4" if hard_gemma else engine,
                  google_key if engine == "google" else deepl_key,
                  libre_url, libre_key, batch_items, batch_delay, gemma4_cfg, gender_cfg),
            daemon=True,
        )
        self.worker_thread.start()

    def _make_translation_runner(self, source_code=None, dest_code=None):
        return translation_runner.TranslationRunner(
            game_dir=self.game_dir,
            settings=self.settings,
            log_queue=self.log_queue,
            log=self._log,
            log_gap=self._log_gap,
            fix_tl_ids=self._fix_tl_ids,
            prepare_report=self._prepare_translation_report,
            source_code=source_code,
            dest_code=dest_code,
        )

    def _stop(self):
        self.stop_requested = True
        if self._translation_runner is not None:
            self._translation_runner.request_stop()
        self._log(tr("Останавливаю..."))

    def _on_finished(self):
        self._translation_runner = None
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self._reset_eta()

    def _prepare_translation_report(self, lang_dir, stats):
        """Build the final report off the UI thread after a complete run."""
        if self.stop_requested or not self.game_dir:
            return
        self._log(tr("Запускаю итоговые проверки перевода и Ren’Py Lint..."))
        try:
            report = translation_report.build_report(
                os.path.dirname(os.path.normpath(self.game_dir)), self.game_dir, lang_dir,
                self.script_dir, log=self._log)
            self._pending_translation_report = (report, stats)
            self._log(tr("Итоговые проверки завершены."))
        except Exception as exc:
            self._log(tr("Не удалось подготовить итоговый отчёт: {0}").format(exc))

    def _start_prepare(self):
        if not self.game_dir:
            messagebox.showerror(tr("Ошибка"), tr("Сначала выберите папку игры."))
            return

        need_unrpyc = not unrpyc_manager.is_installed(self.tools_dir)
        if need_unrpyc:
            ok = messagebox.askyesno(
                tr("Скачать unrpyc?"),
                tr("Для раскомпиляции .rpyc в читаемый .rpy нужен открытый "
                "инструмент unrpyc (github.com/CensoredUsername/unrpyc, "
                "лицензия MIT). Он не входит в эту программу и будет "
                "скачан один раз ({0}). Продолжить?").format(
                    unrpyc_manager.REPO_ZIP_URL.format(branch=unrpyc_manager.DEFAULT_BRANCH)
                ),
            )
            if not ok:
                if self._easy_pipeline is not None:
                    self._easy_finish()
                return

        self.prepare_btn.configure(state="disabled")
        self.generate_tl_btn.configure(state="disabled")
        self.generate_tl_experimental_btn.configure(state="disabled")
        self.update_fonts_btn.configure(state="disabled")
        self.delete_rpa_btn.configure(state="disabled")
        self.start_btn.configure(state="disabled")
        if self._easy_pipeline is None:
            self.log_text.delete("1.0", "end")
        self.status_var.set(tr("Подготовка игры..."))
        clobber = self.clobber_var.get()
        runner = game_preparation.GamePreparationRunner(
            game_dir=self.game_dir, tools_dir=self.tools_dir, log_queue=self.log_queue,
            log=self._log, log_gap=self._log_gap,
            announce=self._announce_long_operation, save_rpa_list=self._save_rpa_list,
            auto_delete_rpa=self._easy_pipeline is not None,
        )
        threading.Thread(target=runner.run, args=(need_unrpyc, clobber), daemon=True).start()

    def _save_rpa_list(self):
        """Перед распаковкой запоминает, какие .rpa лежат в игре (файл в корне игры) —
        по этому списку потом работает «Удалить запакованные .rpa»."""
        try:
            root = game_patcher.project_root_of(self.game_dir)
            rpa_tools.save_rpa_list(self.game_dir, root, log=self._log)
        except Exception as e:
            self._log(tr("Не удалось сохранить список архивов .rpa: {0}").format(e))

    def _delete_rpa(self):
        """Удаляет исходные запакованные .rpa (уже распакованные файлы остаются).
        Удаляются только архивы из сохранённого списка, у которых ВСЕ файлы найдены
        распакованными в папке игры; частично распакованные — только с отдельного подтверждения."""
        if not self.game_dir:
            messagebox.showerror(tr("Ошибка"), tr("Сначала выберите папку игры."))
            return
        if self.worker_thread is not None and self.worker_thread.is_alive():
            messagebox.showinfo(tr("Идёт перевод"),
                                tr("Пока идёт перевод, архивы удалять нельзя. Дождитесь окончания "
                                   "или нажмите «Остановить»."))
            return
        root = game_patcher.project_root_of(self.game_dir)
        entries = rpa_tools.load_rpa_list(root)
        if entries is None:
            messagebox.showinfo(
                tr("Удалить запакованные .rpa"),
                tr("Список исходных архивов не найден ({0} в корне игры). Он создаётся при нажатии "
                   "«Подготовить игру» — сначала выполните подготовку.").format(rpa_tools.RPA_LIST_FILENAME))
            return
        self.status_var.set(tr("Проверяю архивы .rpa..."))
        self.update_idletasks()
        try:
            plan = rpa_tools.plan_rpa_delete(self.game_dir, root, entries)
        finally:
            self.status_var.set("")
        title = tr("Удалить запакованные .rpa")
        if not plan["ok"] and not plan["partial"]:
            rpa_tools.remove_list_if_done(root, entries)
            messagebox.showinfo(title, tr("Удалять нечего: архивов из списка уже нет на диске."))
            return
        to_delete = list(plan["ok"])
        if plan["ok"]:
            total = sum(sz for _p, sz in plan["ok"])
            if not messagebox.askyesno(
                title,
                tr("Будет удалено архивов .rpa: {0} (освободится около {1}).\n\nУже распакованные "
                   "файлы остаются на месте. Перед удалением убедитесь, что в журнале подготовки "
                   "не было ошибок распаковки. Продолжить?").format(
                       len(plan["ok"]), setup_wizard.sc.format_size(total))):
                return
        if plan["partial"]:
            names = "\n".join("• {0}".format(os.path.basename(p)) for p, _s, _n in plan["partial"][:15])
            if messagebox.askyesno(
                title,
                tr("У архивов ({0}) не все файлы найдены распакованными в папке игры (распаковка "
                   "не удалась, неполная или файлы потом удалили):\n{1}\n\nУдаление такого архива "
                   "может необратимо повредить игру. Удалить и их тоже?").format(
                       len(plan["partial"]), names),
                default="no",
            ):
                to_delete += [(p, s) for p, s, _n in plan["partial"]]
        if not to_delete:
            return
        count, freed = rpa_tools.delete_files(to_delete, log=self._log)
        rpa_tools.remove_list_if_done(root, entries)
        self._log(tr("Удалено архивов .rpa: {0}, освобождено: {1}.").format(
            count, setup_wizard.sc.format_size(freed)))
        if plan["partial"] and len(to_delete) == len(plan["ok"]):
            self._log(tr("Архивы с неполной распаковкой оставлены: {0}.").format(len(plan["partial"])))


    # ------------------------------------------------------------------
    # Сохранение настроек между запусками
    # ------------------------------------------------------------------
    def _settings_vars(self):
        """Переменные окна, которые запоминаются между запусками
        (ключ в файле настроек -> переменная). Не запоминаются: галочка
        «Применить локализованные имена» (по задумке — только руками) и отдельные
        временные состояния. Ключи API — отдельно, по галочке."""
        return {
            "batch_items": self.batch_items_var, "batch_delay": self.batch_delay_var,
            "overwrite": self.overwrite_var, "use_cache": self.use_cache_var,
            "clobber": self.clobber_var,
            "libre_url": self.libre_url_var,
            "gemma_url": self.gemma_url_var, "gemma_ngl": self.gemma_ngl_var,
            "gemma_np": self.gemma_np_var, "gemma_ctx": self.gemma_ctx_var,
            "gemma_ntokens": self.gemma_ntokens_var, "gemma_mtp": self.gemma_mtp_var,
            "gemma_model_path": self.gemma_model_path_var,
            "gemma_llama_folder": self.gemma_llama_folder_var,
            "gemma4_url": self.gemma4_url_var, "gemma4_ngl": self.gemma4_ngl_var,
            "gemma4_np": self.gemma4_np_var, "gemma4_ctx": self.gemma4_ctx_var,
            "gemma4_ntokens": self.gemma4_ntokens_var, "gemma4_mtp": self.gemma4_mtp_var,
            "gemma4_model_path": self.gemma4_model_path_var,
            "gender": self.gender_var, "gemma_hard": self.gemma_hard_var,
            "player_female": self.player_female_var,
            "remember_keys": self.remember_keys_var,
            "expert_mode": self.expert_mode_var,
        }

    _KEY_VARS = (("deepl_key", "deepl_key_var"), ("google_key", "google_key_var"),
                 ("libre_key", "libre_key_var"))

    def _save_settings(self):
        """Записывает настройки окна в _translator_settings.json. Ключи API
        сохраняются, только если включена галочка «Запомнить ключ» (в
        открытом виде); при выключенной — стираются из файла."""
        try:
            for key, var in self._settings_vars().items():
                self.settings[key] = var.get()
            self.settings["project_path"] = self.project_path.get().strip()
            # Сохраняем текущие размеры главного окна.
            width = max(1, self.winfo_width())
            height = max(1, self.winfo_height())
            self.settings["window_width"] = width
            self.settings["window_height"] = height
            suffix = "expert" if self.expert_mode_var.get() else "simple"
            self.settings[f"window_width_{suffix}"] = width
            self.settings[f"window_height_{suffix}"] = height
            # То, что на экране зависит от языка интерфейса, хранится кодами/именами
            # файлов, а не показываемым текстом.
            self.settings["ui_language"] = i18n.get_language()
            self.settings["game_font"] = self.game_font_var.get()
            self.settings["engine_key"] = self._current_engine_key()
            self.settings["src_lang_code"] = lang_code(self.src_lang_var.get(), "en")
            self.settings["dest_lang_code"] = lang_code(self.dest_lang_var.get(), "ru")
            marker = self.marker_var.get().strip()
            self.settings["marker"] = (
                core.NO_MARKER_LABEL if marker in ("", tr(core.NO_MARKER_LABEL), core.NO_MARKER_LABEL)
                else marker)
            self.settings["prompt_file"] = prompts.file_for_label(self.prompt_var.get()) or ""
            self.settings["translation_mode"] = self._mode_code()
            for old in ("engine", "src_lang", "dest_lang", "prompt_label"):
                self.settings.pop(old, None)
            self.settings.pop("lang_folder", None)   # теперь определяется «Кодом перевода»
            self.settings.pop("renpy_lang", None)
            self.settings.pop("sdk_dir", None)   # поле SDK убрано — SDK выбирается сам
            for key, attr in self._KEY_VARS:
                if self.remember_keys_var.get():
                    self.settings[key] = getattr(self, attr).get()
                else:
                    self.settings.pop(key, None)
            project.save_settings(self.settings_path, self.settings)
        except Exception as e:
            self._log(tr("Не удалось сохранить настройки: {0}").format(e))

    def _apply_saved_settings(self):
        """Подставляет в окно сохранённые значения (вызывается один раз,
        после построения окна)."""
        st = self.settings
        for key, var in self._settings_vars().items():
            if key not in st:
                continue
            value = st[key]
            var.set(value if isinstance(value, bool) else str(value))
        self._restore_display_settings(st)
        self._update_lang_code()
        if st.get("remember_keys"):
            for key, attr in self._KEY_VARS:
                if key in st:
                    getattr(self, attr).set(str(st[key]))
        self._refresh_prompt_list()
        path = st.get("project_path", "")
        if path and os.path.isdir(path):
            self.project_path.set(path)
            self._refresh_project_dirs(show_warnings=False)

    def _restore_display_settings(self, st):
        """Подставляет в окно сохранённые настройки, которые на экране
        показываются текстом на языке интерфейса (движок, языки, разделитель,
        промпт). Понимает и новый формат (ключи/коды), и старый (текст)."""
        engine_key = st.get("engine_key")
        if not engine_key and st.get("engine"):
            old = str(st["engine"])
            for key, name in ENGINE_CHOICES:
                if old in (name, tr(name)):
                    engine_key = key
        self.engine_var.set(engine_display(engine_key or "google"))
        src = st.get("src_lang_code") or LANG_NAME_TO_CODE.get(str(st.get("src_lang", "")), "en")
        dest = st.get("dest_lang_code") or LANG_NAME_TO_CODE.get(str(st.get("dest_lang", "")), "ru")
        self.src_lang_var.set(lang_display(src if src in LANG_CODE_TO_NAME else "en"))
        self.dest_lang_var.set(lang_display(dest if dest in LANG_CODE_TO_NAME else "ru"))
        marker = st.get("marker")
        if marker is not None:
            marker = str(marker)
            self.marker_var.set(
                tr(core.NO_MARKER_LABEL) if marker in ("", core.NO_MARKER_LABEL) else marker)
        self.mode_var.set(mode_display(st.get("translation_mode", gemma_launcher.DEFAULT_MODE)))
        self._refresh_prompt_list()
        prompt_file = st.get("prompt_file")
        if prompt_file:
            for label, name in prompts.list_prompts():
                if name == prompt_file:
                    self.prompt_var.set(label)

    # ------------------------------------------------------------------
    # Язык интерфейса
    # ------------------------------------------------------------------
    @staticmethod
    def _ui_lang_name(code):
        for name, c in i18n.UI_LANGUAGES:
            if c == code:
                return name
        return i18n.UI_LANGUAGES[0][0]

    def _on_ui_language_selected(self, _event=None):
        code = next((c for name, c in i18n.UI_LANGUAGES if name == self.ui_lang_var.get()),
                    i18n.get_language())
        if code == i18n.get_language():
            return
        if self.worker_thread is not None and self.worker_thread.is_alive():
            messagebox.showinfo(
                tr("Идёт перевод"),
                tr("Язык интерфейса нельзя сменить во время перевода. Дождитесь окончания "
                   "или нажмите «Остановить»."))
            self.ui_lang_var.set(self._ui_lang_name(i18n.get_language()))
            return
        # Состояние снимаем ДО смены языка: значения полей ещё показаны на старом
        # языке, и только так их можно правильно превратить в коды.
        if self._wizard_busy():
            messagebox.showinfo(
                tr("Мастер установки"),
                tr("Язык интерфейса нельзя сменить во время установки в мастере. Дождитесь "
                   "окончания или отмените установку."))
            self.ui_lang_var.set(self._ui_lang_name(i18n.get_language()))
            return
        if self._editor_open():
            messagebox.showinfo(
                tr("Редактор переводов"),
                tr("Язык интерфейса нельзя сменить, пока открыт «Редактор переводов» — "
                   "несохранённые правки пропали бы. Закройте редактор (при закрытии "
                   "он предложит применить правки) и повторите."))
            self.ui_lang_var.set(self._ui_lang_name(i18n.get_language()))
            return
        # Мастер установки (не занятый установкой) закрываем явно: окно перестраивается,
        # а мастер остался бы на старом языке. Окно результата проверки переводчика
        # не трогаем (см. _rebuild_ui).
        w = getattr(self, "_wizard", None)
        try:
            if w is not None and w.winfo_exists():
                w._on_close()
        except Exception:
            pass
        state = self._capture_ui_state()
        i18n.set_language(code)
        self._rebuild_ui(state)
        self._save_settings()

    def _capture_ui_state(self):
        """Значения полей, которые на экране показаны текстом на языке
        интерфейса, в виде кодов/ключей (плюс журнал) — перед сменой языка."""
        state = {
            "engine": self._current_engine_key(),
            "src": lang_code(self.src_lang_var.get(), "en"),
            "dest": lang_code(self.dest_lang_var.get(), "ru"),
            "marker": self.marker_var.get().strip(),
            "prompt_file": prompts.file_for_label(self.prompt_var.get()),
            "mode": self._mode_code(),
            "batch_items": self.batch_items_var.get(),
            "batch_delay": self.batch_delay_var.get(),
            "log": self.log_text.get("1.0", "end-1c"),
        }
        state["marker_default"] = state["marker"] in ("", core.NO_MARKER_LABEL) or any(
            state["marker"] == name for name in self._no_marker_names())
        return state

    def _rebuild_ui(self, state=None):
        """Перестраивает окно на выбранном языке интерфейса: значения полей и
        журнал сохраняются (state — результат _capture_ui_state())."""
        if state is None:
            state = self._capture_ui_state()
        for child in list(self.winfo_children()):
            if isinstance(child, tk.Toplevel):
                continue      # отдельные окна (результат проверки и т.п.) не уничтожаем
            child.destroy()
        self.ui_lang_var.set(self._ui_lang_name(i18n.get_language()))
        self._build_ui()
        self.engine_var.set(engine_display(state["engine"]))
        self.src_lang_var.set(lang_display(state["src"]))
        self.dest_lang_var.set(lang_display(state["dest"]))
        self.marker_var.set(tr(core.NO_MARKER_LABEL) if state["marker_default"] else state["marker"])
        self.batch_items_var.set(state["batch_items"])
        self.batch_delay_var.set(state["batch_delay"])
        self.mode_var.set(mode_display(state["mode"]))
        self._refresh_prompt_list()
        if state["prompt_file"]:
            for label, name in prompts.list_prompts():
                if name == state["prompt_file"]:
                    self.prompt_var.set(label)
        self._update_lang_code()
        self._on_engine_changed()
        if self.project_path.get().strip():
            self._refresh_project_dirs(show_warnings=False)
        if state["log"]:
            self.log_text.insert("end", state["log"] + "\n")
            self.log_text.see("end")

    @staticmethod
    def _no_marker_names():
        """Названия режима «Без разделителя» на всех языках интерфейса."""
        names = {core.NO_MARKER_LABEL}
        current = i18n.get_language()
        for _n, code in i18n.UI_LANGUAGES:
            i18n.set_language(code)
            names.add(tr(core.NO_MARKER_LABEL))
        i18n.set_language(current)
        return names

    def _on_close(self):
        self._save_settings()
        self.destroy()

    # ------------------------------------------------------------------
    # Кнопка «Проверить переводчик»
    # ------------------------------------------------------------------
    def _start_test_translator(self):
        """Отправляет тестовую строку в УЖЕ работающий переводчик и показывает
        ответ, время и (для нейросетей) скорость. Ничего не запускает и не
        меняет; у нейросетевых движков используется промпт, выбранный в
        списке «Промпт»."""
        engine = self._current_engine_key()
        src_code = lang_code(self.src_lang_var.get(), "en")
        dest_code = lang_code(self.dest_lang_var.get(), "ru")
        cfg = {"engine": engine, "src": src_code, "dest": dest_code}

        if engine == "deepl":
            cfg["key"] = self.deepl_key_var.get().strip()
            if not cfg["key"]:
                messagebox.showerror(tr("Нужен ключ DeepL"), tr("Вставьте ключ DeepL API в поле выше."))
                return
            for code in (src_code, dest_code):
                if not deepl_translate.is_language_supported(code):
                    messagebox.showerror(
                        tr("Язык не поддерживается"),
                        tr("DeepL не поддерживает язык «{0}» ({1}).").format(
                            lang_display(code), code))
                    return
        elif engine == "google":
            cfg["key"] = self.google_key_var.get().strip()
        elif engine == "libretranslate":
            cfg["url"] = self.libre_url_var.get().strip() or libretranslate_translate.DEFAULT_URL
            cfg["key"] = self.libre_key_var.get().strip()
        else:
            try:
                if engine == "gemma":
                    cfg["n_predict"] = self._int_or_default(
                        self.gemma_ntokens_var.get(), translate_gemma.DEFAULT_N_PREDICT,
                        tr("Токенов в ответе (max)"))
                    cfg["url"] = self.gemma_url_var.get().strip() or translate_gemma.DEFAULT_URL
                else:
                    cfg["n_predict"] = self._int_or_default(
                        self.gemma4_ntokens_var.get(), gemma4_translate.DEFAULT_N_PREDICT,
                        tr("Токенов в ответе (max)"))
                    cfg["url"] = self.gemma4_url_var.get().strip() or gemma4_translate.DEFAULT_URL
            except ValueError as e:
                messagebox.showerror(tr("Неверное значение"), str(e))
                return
            _file, prompt_text = self._load_selected_prompt(src_code, dest_code)
            if prompt_text is None:
                return
            cfg["prompt"] = prompt_text

        cfg["engine_title"] = self.engine_var.get()     # Tk-переменные — только в главном потоке
        self._test_seq += 1
        seq = self._test_seq
        dlg = tk.Toplevel(self)
        dlg.title(tr("Проверка переводчика"))
        dlg.geometry("720x520")
        box = tk.Text(dlg, wrap="word")
        box.pack(fill="both", expand=True, padx=8, pady=8)
        box.insert("end", tr("Отправляю тестовую строку в «{0}»... Ожидаю ответа.\n").format(
            self.engine_var.get()))
        self._test_dialog = (seq, dlg, box)
        self.test_btn.configure(state="disabled")
        threading.Thread(target=self._test_worker, args=(cfg, seq), daemon=True).start()

    def _test_worker(self, cfg, seq):
        engine, src, dest = cfg["engine"], cfg["src"], cfg["dest"]
        answer, info, error = None, {}, None
        t0 = time.monotonic()
        try:
            if engine == "google":
                if cfg.get("key"):
                    answer = google_api_translate.raw_translate_batch(
                        [TEST_TEXT], cfg["key"], src, dest, timeout=60)[0]
                else:
                    answer = gtranslate.raw_translate(TEST_TEXT, src, dest, timeout=60)
            elif engine == "deepl":
                answer = deepl_translate.raw_translate_batch(
                    [TEST_TEXT], cfg["key"], src, dest, timeout=60)[0]
            elif engine == "libretranslate":
                answer = libretranslate_translate.raw_translate_batch(
                    [TEST_TEXT], cfg["url"], *_libre_codes(src, dest),
                    cfg.get("key") or None, timeout=120)[0]
            elif engine == "gemma":
                answer, info = translate_gemma.raw_translate(
                    cfg["url"], "", "", TEST_TEXT, rules_name=None,
                    system_prompt=cfg["prompt"], max_tokens=cfg["n_predict"],
                    timeout=300, return_info=True)
            else:
                answer, info = gemma4_translate.raw_translate(
                    cfg["url"], cfg["prompt"], TEST_TEXT, cfg["n_predict"],
                    timeout=300, return_info=True)
        except Exception as e:
            error = "{0}: {1}".format(type(e).__name__, e)
        elapsed = time.monotonic() - t0

        lines = [
            tr("Переводчик: {0}").format(cfg["engine_title"]),
            tr("Языки: {0} → {1}").format(src, dest),
            tr("Время обработки: {0:.2f} с").format(elapsed),
        ]
        if engine in ("gemma", "gemma4") and not error:
            tokens = info.get("completion_tokens")
            speed = info.get("predicted_per_second")
            if speed:
                lines.append(tr("Скорость: {0:.1f} токенов/с{1}").format(
                    speed, tr(" ({0} токенов в ответе)").format(tokens) if tokens else ""))
            elif tokens:
                lines.append(tr("Скорость: ≈{0:.1f} токенов/с (по общему времени, {1} токенов "
                             "в ответе)").format(tokens / elapsed if elapsed else 0, tokens))
            if info.get("finish_reason") == "length":
                lines.append(
                    tr("ВНИМАНИЕ: ответ оборван по лимиту токенов. Увеличьте «Токенов в "
                    "ответе (max)» (-n) и проверьте «Контекстное окно» (-c) — оно "
                    "делится между потоками (-np)."))
        lines.append("")
        lines.append(tr("--- Отправлено ---"))
        lines.append(TEST_TEXT)
        lines.append("")
        if error:
            lines.append(tr("--- ОШИБКА ---"))
            lines.append(error)
            hint = self._test_error_hint(error)
            if hint:
                lines.append("")
                lines.append(tr("Подсказка: ") + hint)
        else:
            lines.append(tr("--- Ответ переводчика ---"))
            lines.append(answer if answer else tr("(пустой ответ)"))
        # Общий вывод показываем всегда — и при успехе, и при ошибке, чтобы
        # было понятно, что делать дальше.
        lines.append("")
        self.log_queue.put(("__TEST_RESULT__", seq, "\n".join(lines)))

    @staticmethod
    def _test_error_hint(error):
        """Что делать при типичных ошибках проверки (None — нет подсказки)."""
        low = error.lower()
        if "context" in low or "exceed" in low or "n_ctx" in low:
            return (tr("не хватает контекстного окна. Увеличьте «Контекстное окно» "
                    "(-c) и перезапустите сервер (кнопка «Запустить …»). Помните: "
                    "оно делится между потоками (-np), на каждый поток остаётся "
                    "примерно -c / -np токенов."))
        if ("подключиться" in low or "connection" in low or "refused" in low
                or "timed out" in low or "unreachable" in low or "could not connect" in low
                or "urlopen error" in low):
            return (tr("сервер не отвечает. Проверьте, что он запущен (кнопка «Запустить "
                    "…»), дождитесь в его окне сообщения о готовности и убедитесь, "
                    "что адрес указан верно."))
        if "401" in low or "403" in low or "api key" in low or "отклонил ключ" in low:
            return tr("проверьте ключ API: он должен быть скопирован полностью и без пробелов.")
        if "429" in low or "too many" in low or "слишком много" in low:
            return tr("слишком много запросов — подождите немного и повторите.")
        return None

    def _show_test_result(self, seq, report):
        self.test_btn.configure(state="normal")
        dialog = self._test_dialog
        if not dialog or dialog[0] != seq:
            return
        try:
            box = dialog[2]
            box.delete("1.0", "end")
            box.insert("end", report)
        except Exception:
            pass   # окно уже закрыто

    def _gender_applicable(self):
        """Учёт пола говорящего имеет смысл для Gemma 4, Translate
        Gemma («жёсткое»), Google, DeepL и LibreTranslate — и только для языков
        перевода, где слова меняются по роду (см. NO_GENDER_AGREEMENT_LANGS)."""
        if self._current_engine_key() not in ("gemma4", "gemma", "google", "deepl", "libretranslate"):
            return False
        dest = lang_code(self.dest_lang_var.get(), "ru").lower()
        return dest not in NO_GENDER_AGREEMENT_LANGS

    def _active_gender_var(self):
        return self.gemma_hard_var if self._current_engine_key() == "gemma" else self.gender_var

    def _update_gender_widgets(self):
        """Галочка согласования по роду («Учитывать пол говорящего»; у Translate
        Gemma — «Жёсткое согласование по полу») и «Игрок — женский персонаж»
        показываются только для подходящих движков и языков перевода; в остальных
        случаях скрыты и на перевод не влияют. «Игрок — женский персонаж»
        доступна только при включённом согласовании."""
        if self._gender_applicable():
            var = self._active_gender_var()
            hard = self._current_engine_key() == "gemma"
            self.gender_check.configure(
                variable=var, state="normal",
                text=tr("Жёсткое согласование по полу") if hard else tr("Учитывать пол говорящего"))
            self.gender_check.grid()
            self.player_female_check.grid()
            self.player_female_check.configure(state="normal" if var.get() else "disabled")
        else:
            self.gender_check.grid_remove()
            self.player_female_check.grid_remove()

    # ------------------------------------------------------------------
    # Очистка кэша выбранного переводчика
    # ------------------------------------------------------------------
    def _clear_cache(self):
        lang_dir = self._lang_dir_or_warn()
        if not lang_dir:
            return
        if self.worker_thread is not None and self.worker_thread.is_alive():
            messagebox.showinfo(
                tr("Идёт перевод"),
                tr("Пока идёт перевод, кэш очистить нельзя. Дождитесь окончания или нажмите «Остановить»."))
            return
        engine = self._current_engine_key()
        files = project.cache_files_of(lang_dir, engine)
        title = engine_display(engine)
        if not files:
            messagebox.showinfo(
                tr("Очистить кэш переводчика"),
                tr("У переводчика «{0}» в этой игре нет файлов кэша.").format(title))
            return
        listing = "\n".join("• " + os.path.basename(f) for f in files)
        if not messagebox.askyesno(
            tr("Очистить кэш переводчика"),
            tr("Будут удалены файлы кэша переводчика «{0}» для этой игры:\n\n{1}\n\nПереведённые "
               "строки в файлах игры не изменятся, но при следующем запуске переводчику придётся "
               "переводить их заново. Продолжить?").format(title, listing),
        ):
            return
        removed = 0
        for f in files:
            try:
                os.remove(f)
                removed += 1
            except Exception as e:
                self._log(tr("Не удалось удалить {0}: {1}").format(os.path.basename(f), e))
        self._log(tr("Кэш переводчика «{0}» очищен: удалено файлов — {1}.").format(title, removed))

    # ------------------------------------------------------------------
    # Версия Ren'Py игры и выбор SDK
    # ------------------------------------------------------------------
    def _update_renpy_info(self):
        """Строка под выбором папки игры: версия Ren'Py и какой SDK будет
        использован."""
        path = self.project_path.get().strip()
        if not path:
            self.renpy_info_var.set("")
            return
        version, _source = renpy_sdk.detect_game_version(path)
        if self.use_latest_sdk_var.get():
            installed = renpy_sdk.installed_sdks(self.script_dir)
            if installed:
                head = (tr("Версия Ren'Py игры: {0}").format(".".join(str(n) for n in version))
                        if version else tr("Версия Ren'Py игры: не определена"))
                self.renpy_info_var.set(
                    head + tr("  →  SDK: {0} (последний установленный)").format(installed[-1]["name"]))
                return
        if not version:
            self.renpy_info_var.set(
                tr("Версия Ren'Py игры: не определена (при генерации файлов "
                "перевода SDK нужно будет выбрать вручную).")
            )
            return
        installed = renpy_sdk.installed_sdks(self.script_dir)
        sdk = renpy_sdk.pick_sdk(installed, version[0])
        text = tr("Версия Ren'Py игры: {0}").format(".".join(str(n) for n in version))
        if sdk:
            text += "  →  SDK: {0}".format(sdk["name"])
        else:
            text += tr("  →  подходящего SDK нет в папке «{0}»").format(renpy_sdk.SDK_BASE_RELATIVE)
        self.renpy_info_var.set(text)

    def _resolve_sdk_dir(self):
        """Выбирает SDK для генерации файлов перевода: по версии игры
        (script_version.txt), а если определить версию или найти подходящий
        SDK не удалось — предупреждает и даёт выбрать вручную. Возвращает
        (папка_SDK, строка_для_журнала) либо (None, None) — тогда
        генерацию нужно отменить (сообщение пользователю уже показано)."""
        base = renpy_sdk.sdk_base_dir(self.script_dir)
        installed = renpy_sdk.installed_sdks(self.script_dir)
        if not installed:
            messagebox.showerror(
                tr("Не найден Ren'Py SDK"),
                tr("В папке\n{0}\nне найдено ни одного Ren'Py SDK. Положите туда "
                "распакованные SDK, например:\n{0}\\renpy-8.5.3-sdk\n"
                "{0}\\renpy-7.8.7-sdk").format(base),
            )
            return None, None

        if self.use_latest_sdk_var.get():
            latest = installed[-1]          # installed_sdks() отсортирован по возрастанию версии
            return latest["path"], tr(
                "Включено «Использовать последний SDK» — использую самый новый из установленных: {0}."
            ).format(latest["name"])

        version, source = renpy_sdk.detect_game_version(self.project_path.get())
        if version:
            ver_text = ".".join(str(n) for n in version)
            sdk = renpy_sdk.pick_sdk(installed, version[0])
            if sdk:
                return sdk["path"], (
                    tr("Версия Ren'Py игры: {0} (по файлу {1}) — использую SDK {2}.")
                    .format(ver_text, source, sdk["name"])
                )
            reason = (
                tr("Игра сделана на Ren'Py {0}, но в папке «{1}» нет подходящего "
                "SDK (нужен SDK версии {2}).").format(
                    ver_text, renpy_sdk.SDK_BASE_RELATIVE,
                    str(version[0]))
            )
        else:
            reason = tr("Не удалось автоматически определить версию Ren'Py этой игры.")

        chosen = self._ask_sdk_manually(installed, reason)
        if not chosen:
            return None, None
        return chosen["path"], tr("SDK выбран вручную: {0}.").format(chosen["name"])

    def _ask_sdk_manually(self, installed, reason):
        """Модальное окно ручного выбора SDK (по одной кнопке на каждую
        установленную мажорную версию). Возвращает выбранный SDK
        (dict из renpy_sdk.list_installed_sdks) или None при отмене."""
        result = {"sdk": None}
        dlg = tk.Toplevel(self)
        dlg.title(tr("Выбор версии Ren'Py SDK"))
        dlg.transient(self)
        dlg.resizable(False, False)
        ttk.Label(
            dlg, justify="left", wraplength=440,
            text=reason + tr("\n\nВыберите, каким SDK сгенерировать файлы перевода:"),
        ).pack(padx=16, pady=(14, 8), anchor="w")

        def choose(sdk):
            result["sdk"] = sdk
            dlg.destroy()

        for sdk in renpy_sdk.best_per_major(installed):
            ttk.Button(
                dlg, text="Ren'Py {0}  ({1})".format(sdk["version"][0], sdk["name"]),
                command=lambda s=sdk: choose(s),
            ).pack(fill="x", padx=16, pady=3)
        ttk.Button(dlg, text=tr("Отмена"), command=dlg.destroy).pack(fill="x", padx=16, pady=(8, 14))
        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        dlg.update_idletasks()
        dlg.grab_set()
        self.wait_window(dlg)
        return result["sdk"]

    def _generate_tl_files_experimental(self):
        """Создаёт НОВУЮ языковую папку встроенным генератором (без Ren'Py SDK). Строже, чем
        кнопка SDK: существующую папку перевода не трогает и не дополняет — генератор
        экспериментальный, а сохранность уже переведённых файлов важнее."""
        if not self.game_dir:
            messagebox.showerror(tr("Ошибка"), tr("Сначала выберите папку игры."))
            return
        renpy_lang = self.lang_code_var.get().strip()
        if not renpy_lang:
            messagebox.showerror(
                tr("Нужен код перевода"),
                tr("Выберите «Язык перевода» — по нему программа определяет код "
                   "перевода (название папки, которую создаст Ren'Py SDK внутри game/tl/)."),
            )
            return
        target_dir = os.path.join(self.game_dir, "tl", renpy_lang)
        if os.path.lexists(target_dir):
            messagebox.showerror(
                tr("Папка перевода уже существует"),
                tr("Экспериментальный генератор создаёт только новую папку языка, "
                   "чтобы не затронуть существующий перевод. Выберите другой язык "
                   "либо используйте обычную кнопку SDK."),
            )
            return
        self.prepare_btn.configure(state="disabled")
        self.generate_tl_btn.configure(state="disabled")
        self.generate_tl_experimental_btn.configure(state="disabled")
        self.update_fonts_btn.configure(state="disabled")
        self.delete_rpa_btn.configure(state="disabled")
        self.start_btn.configure(state="disabled")
        self.log_text.delete("1.0", "end")
        self.status_var.set(tr("Экспериментально создаю файлы перевода без SDK..."))
        runner = self._make_translation_generation_runner()
        threading.Thread(
            target=runner.run_experimental,
            args=(self.game_dir, renpy_lang, target_dir,
                  game_patcher.project_root_of(self.game_dir)), daemon=True,
        ).start()



    # ------------------------------------------------------------------
    # SDK ничего не создал (игра с проверкой клиента магазина): два запасных способа
    # ------------------------------------------------------------------
    def _make_translation_generation_runner(self):
        return translation_generation.TranslationGenerationRunner(
            log_queue=self.log_queue, log=self._log, log_gap=self._log_gap,
            announce=self._announce_long_operation,
            run_generate_once=self._run_generate_translations_once,
            handle_silent_failure=self._handle_silent_sdk_failure,
            extract_names=self._extract_character_names_step,
            fix_tl_ids=self._fix_tl_ids,
        )

    def _experimental_generate_core(self, game_dir, renpy_lang, target_dir, project_dir):
        return translation_generation._generate_experimental_core(
            game_dir, renpy_lang, target_dir, project_dir,
            log=self._log, extract_names=self._extract_character_names_step,
        )

    def _restore_quarantine_leftovers(self, project_dir):
        return translation_generation.restore_quarantine_leftovers(project_dir, self._log)

    def _handle_silent_sdk_failure(self, project_dir, renpy_lang):
        self._log("")
        self._log(tr("Возможно, у игры есть защита: она завершает работу, если запущена не из клиента "
                     "магазина, и SDK не доходит до создания перевода."))
        choice = self._call_in_main(self._ask_protected_game_choice)
        game_dir = project.find_game_dir(project_dir)
        if choice == "experimental" and game_dir:
            self._log_gap()
            self._experimental_generate_core(
                game_dir, renpy_lang, os.path.join(game_dir, "tl", renpy_lang), project_dir)
        elif choice == "engine" and game_dir:
            self._log_gap()
            self._generate_via_game_engine(project_dir, renpy_lang)
        else:
            self._log(tr("Создание файлов перевода отменено."))

    def _ask_protected_game_choice(self):
        """Окно выбора (главный поток). Возвращает "experimental", "engine" или None."""
        result = {"v": None}
        dlg = tk.Toplevel(self)
        dlg.title(tr("Файлы перевода не созданы"))
        dlg.transient(self)
        dlg.resizable(False, False)
        ttk.Label(
            dlg, justify="left", wraplength=540,
            text=tr("Ren'Py SDK завершился без ошибок, но файлы перевода не создал. Скорее всего, у игры "
                    "есть защита: она завершает работу, если запущена не из клиента магазина (Steam и "
                    "т. п.), поэтому SDK не доходит до создания перевода. Бывают и другие причины "
                    "(например, SDK 7 без WMIC на новых Windows).\n\nВыберите способ создать файлы перевода:"),
        ).pack(padx=16, pady=(14, 10), anchor="w")

        def pick(v):
            result["v"] = v
            dlg.destroy()

        ttk.Button(dlg, text=tr("Экспериментальный генератор"),
                   command=lambda: pick("experimental")).pack(fill="x", padx=16, pady=(4, 0))
        ttk.Label(dlg, justify="left", wraplength=540, foreground="#555555",
                  text=tr("Читает .rpy и игру не запускает. Результат проверен меньше, чем у SDK.")
                  ).pack(padx=16, pady=(2, 8), anchor="w")
        ttk.Button(dlg, text=tr("Через движок игры (программа запустит игру) - Рекомендуется"),
                   command=lambda: pick("engine")).pack(fill="x", padx=16, pady=(4, 0))
        ttk.Label(dlg, justify="left", wraplength=540, foreground="#555555",
                  text=tr("Программа временно добавит скрипт в папку игры и запустит игру (для Steam — через "
                          "клиент Steam, он должен быть запущен). Игра сама создаст файлы перевода и закроется, "
                          "окно игры может не появиться. Временные файлы программа удалит.")
                  ).pack(padx=16, pady=(2, 8), anchor="w")
        ttk.Button(dlg, text=tr("Отмена"), command=dlg.destroy).pack(fill="x", padx=16, pady=(4, 14))
        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        dlg.update_idletasks()
        dlg.grab_set()
        self.wait_window(dlg)
        return result["v"]

    def _open_wait_window(self, text):
        """Окно ожидания (главный поток). Возвращает (окно, событие «Отмена»)."""
        cancel = threading.Event()
        dlg = tk.Toplevel(self)
        dlg.title(tr("Создание файлов перевода через игру"))
        dlg.transient(self)
        dlg.resizable(False, False)
        ttk.Label(dlg, justify="left", wraplength=520, text=text).pack(padx=16, pady=(14, 10), anchor="w")
        ttk.Button(dlg, text=tr("Отмена"), command=cancel.set).pack(padx=16, pady=(0, 14))
        dlg.protocol("WM_DELETE_WINDOW", cancel.set)
        return dlg, cancel

    def _close_window(self, dlg):
        try:
            dlg.destroy()
        except Exception:
            pass

    def _launch_game_for_generation(self, project_dir):
        """Пытается запустить игру. Возвращает (процесс | None, сообщение | None); сообщение None —
        автоматически запустить не удалось, игру нужно запустить вручную."""
        appid = engine_tl.find_steam_appid(project_dir)
        if appid and hasattr(os, "startfile"):
            try:
                os.startfile("steam://rungameid/{0}".format(appid))
                return None, tr("Запускаю игру через Steam (AppID {0}).").format(appid)
            except OSError as e:
                self._log(tr("Не удалось запустить игру через Steam: {0}").format(e))
        exe = engine_tl.find_game_exe(project_dir)
        if exe:
            try:
                proc = subprocess.Popen([exe], cwd=os.path.dirname(exe))
                return proc, tr("Запускаю игру: {0}.").format(os.path.basename(exe))
            except OSError as e:
                self._log(tr("Не удалось запустить {0}: {1}").format(os.path.basename(exe), e))
        return None, None

    def _generate_via_game_engine(self, project_dir, renpy_lang):
        """Файлы перевода создаёт движок самой игры (см. engine_tl.py): временный скрипт, запуск игры,
        ожидание файла-отметки, удаление временных файлов."""
        game_dir = project.find_game_dir(project_dir)
        tl_dir = os.path.join(game_dir, "tl", renpy_lang)
        self._log(tr("Запускаю создание файлов перевода через движок игры (язык: {0})...").format(renpy_lang))
        try:
            engine_tl.write_script(game_dir, renpy_lang)
        except (OSError, ValueError) as e:
            self._log(tr("Не удалось записать временный скрипт: {0}").format(e))
            return
        self._log(tr("В папку игры добавлен временный скрипт {0}; после работы он будет удалён.")
                  .format(engine_tl.NAME + ".rpy"))
        try:
            proc, launch_msg = self._launch_game_for_generation(project_dir)
            if launch_msg:
                self._log(launch_msg)
            else:
                self._log(tr("Автоматически запустить игру не удалось — запустите её вручную из клиента "
                             "магазина (Steam, Epic Games, GOG и т. д.). Игра закроется сама."))
            window_text = (
                tr("Идёт создание файлов перевода движком игры.") + "\n\n"
                + (launch_msg or tr("Запустите игру вручную из клиента магазина (Steam, Epic Games, GOG и т. д.)."))
                + "\n\n"
                + tr("Окно игры может не появиться: игра закроется сама, как только файлы будут созданы "
                     "(обычно от нескольких секунд до пары минут, у больших игр дольше). Если игра не "
                     "запустилась, запустите её вручную. Временные файлы программа удалит сама."))
            dlg, cancel = self._call_in_main(lambda: self._open_wait_window(window_text))
            outcome = None
            exited_at = None
            deadline = time.monotonic() + engine_tl.TIMEOUT_SECONDS
            done_path = engine_tl.paths(game_dir)[".done"]
            try:
                while True:
                    if os.path.isfile(done_path):
                        outcome = "done"
                        break
                    if cancel.is_set():
                        outcome = "cancel"
                        break
                    if time.monotonic() > deadline:
                        outcome = "timeout"
                        break
                    if proc is not None and proc.poll() is not None:
                        # Запущенный файл мог лишь стартовать игру и завершиться — даём ещё 2 минуты.
                        if exited_at is None:
                            exited_at = time.monotonic()
                        elif time.monotonic() - exited_at > 120:
                            outcome = "exited"
                            break
                    time.sleep(1)
            finally:
                self._call_in_main(lambda: self._close_window(dlg))

            status = engine_tl.read_text(done_path).strip()
            game_log = engine_tl.read_text(engine_tl.paths(game_dir)[".log"]).strip()
        finally:
            engine_tl.cleanup(game_dir)
        self._log(tr("Временные файлы удалены."))

        self._log("")
        files = project.find_rpy_files(tl_dir) if os.path.isdir(tl_dir) else []
        if outcome == "done" and status == "ok" and files:
            self._log(tr("Готово. Файлы перевода созданы движком игры (файлов: {0}).").format(len(files)))
            self._extract_character_names_step(project_dir, renpy_lang)
            return
        if outcome == "cancel":
            self._log(tr("Ожидание отменено, временные файлы удалены."))
        elif outcome == "timeout":
            self._log(tr("Результата не дождался за {0} мин — временные файлы удалены.")
                      .format(engine_tl.TIMEOUT_SECONDS // 60))
        elif outcome == "exited":
            self._log(tr("Игра завершилась, а файлы перевода не появились. Возможно, игра не запускается "
                         "без клиента магазина (он должен быть запущен) или у неё есть другая защита."))
        else:
            self._log(tr("Игра отработала, но файлы перевода не созданы (результат: {0}).").format(status or "?"))
        if game_log:
            self._log(tr("Сообщения скрипта в игре:"))
            for line in game_log.splitlines()[-25:]:
                self._log("  " + line)
        self._log(tr("Можно попробовать экспериментальный генератор: нажмите «Сгенерировать файлы перевода» ещё раз "
                     "и выберите его."))

    def _generate_tl_files(self):
        if not self.game_dir:
            messagebox.showerror(tr("Ошибка"), tr("Сначала выберите папку игры."))
            return
        renpy_lang = self.lang_code_var.get().strip()
        if not renpy_lang:
            messagebox.showerror(
                tr("Нужен код перевода"),
                tr("Выберите «Язык перевода» — по нему программа определяет код "
                "перевода (название папки, которую создаст Ren'Py SDK внутри game/tl/)."),
            )
            return

        # SDK выбирается по версии игры (при неудаче — вручную, в окне).
        sdk_dir, sdk_info = self._resolve_sdk_dir()
        if not sdk_dir:
            return

        self.prepare_btn.configure(state="disabled")
        self.generate_tl_btn.configure(state="disabled")
        self.generate_tl_experimental_btn.configure(state="disabled")
        self.update_fonts_btn.configure(state="disabled")
        self.delete_rpa_btn.configure(state="disabled")
        self.start_btn.configure(state="disabled")
        self.log_text.delete("1.0", "end")
        self.status_var.set(tr("Генерирую файлы перевода через Ren'Py SDK..."))
        self._log(sdk_info)
        # SDK ждёт папку, СОДЕРЖАЩУЮ game. Если пользователь выбрал саму game,
        # берём её родителя (иначе SDK не найдёт игру, а пути ошибок вида
        # "game/x.rpy" в автоисправлении склеились бы с уже имеющимся "game").
        project_dir = game_patcher.project_root_of(self.game_dir)
        runner = self._make_translation_generation_runner()
        threading.Thread(
            target=runner.run_sdk, args=(sdk_dir, renpy_lang, project_dir), daemon=True,
        ).start()




    def _fix_tl_ids(self, lang):
        """Приводит идентификаторы в game/tl/<язык> к версии Ren'Py игры (tl_ids.py)."""
        game_dir = self.game_dir
        if not game_dir:
            return
        try:
            tl_ids.fix_ids(os.path.dirname(os.path.normpath(game_dir)), game_dir, lang, log=self._log)
        except Exception as e:
            self._log(tr("Не удалось проверить идентификаторы строк: {0}").format(e))

    def _extract_character_names_step(self, project_dir, renpy_lang):
        """Собирает определения персонажей (define ... = Character(...))
        в game/tl/<язык>/_character_names.txt сразу после успешной
        генерации файлов перевода. Файл намеренно НЕ .rpy — Ren'Py
        парсит любой .rpy внутри game/ как часть сценария и падает на
        служебной строке who_font=... (см. character_names.py). При
        «Начать перевод» этот файл добавляется в список на перевод
        явно, по имени (см. _start()), а не через поиск по *.rpy."""
        game_dir = project.find_game_dir(project_dir)
        if not game_dir:
            self._log(
                tr("Не удалось определить папку game — сбор имён персонажей "
                "пропущен.")
            )
            return
        lang_dir = os.path.join(game_dir, "tl", renpy_lang)
        character_names.migrate_legacy_names_file(lang_dir, log=self._log)
        names_path = os.path.join(lang_dir, character_names.NAMES_FILENAME)
        self._log(tr("Собираю имена персонажей (define ... = Character(...))..."))
        try:
            character_names.update_character_names_file(game_dir, names_path, log=self._log)
        except Exception as e:
            self._log(tr("  ОШИБКА при сборе имён персонажей: {0}").format(e))

    # ------------------------------------------------------------------
    # Запуск SDK
    # ------------------------------------------------------------------
    def _wmic_compat_dir(self):
        """Встроенный read-only адаптер WMIC для дочернего процесса Ren'Py SDK."""
        d = os.path.join(self.script_dir, "tools", "wmic-compat")
        return d if os.path.isfile(os.path.join(d, "wmic.cmd")) else None

    def _open_save_editor(self):
        if not self.game_dir:
            messagebox.showerror(tr("Ошибка"), tr("Сначала выберите папку игры."), parent=self)
            return
        renpy_save_gui.open_save_picker(self, self.game_dir)

    def _call_in_main(self, fn):
        """Выполняет fn() в главном потоке (окна Tkinter из рабочего потока открывать нельзя)
        и возвращает результат."""
        done = threading.Event()
        holder = {}
        self.log_queue.put(("__CALL__", fn, done, holder))
        done.wait()
        if "e" in holder:
            raise holder["e"]
        return holder.get("v")

    def _run_sdk_raw(self, project_dir, sdk_dir, renpy_lang):
        extra = self._wmic_compat_dir()
        if extra and not getattr(self, "_wmic_compat_logged", False):
            self._wmic_compat_logged = True
            self._log(tr("Адаптер совместимости WMIC добавлен в PATH процесса Ren'Py SDK: {0}.")
                      .format(extra))
        self._log_gap()
        try:
            renpy_sdk.generate_translations(project_dir, sdk_dir, renpy_lang, log=self._log,
                                            extra_path=extra)
        except renpy_sdk.RenpySdkError as e:
            self._log(tr("ОШИБКА: {0}").format(e))
            return _GenerateResult(False, e.output_lines)
        # SDK мог завершиться без ошибки, но ничего не создать — проверяем сами.
        game_dir = project.find_game_dir(project_dir) or os.path.join(project_dir, "game")
        tl_dir = os.path.join(game_dir, "tl", renpy_lang)
        if not os.path.isdir(tl_dir):
            self._log(tr("Ren'Py SDK завершился без ошибки, но папка перевода не создана: {0}")
                      .format(tl_dir))
            return _GenerateResult(False, [], silent=True)
        if not project.find_rpy_files(tl_dir):
            self._log(tr("Ren'Py SDK завершился без ошибки, но в папке перевода нет файлов .rpy: {0}")
                      .format(tl_dir))
            return _GenerateResult(False, [], silent=True)
        return _GenerateResult(True, [])

    def _run_generate_translations_once(self, project_dir, sdk_dir, renpy_lang):
        """Один запуск Ren'Py SDK. Не бросает исключение наружу — возвращает объект
        с .ok/.output_lines, чтобы вызывающий код (_generate_tl_worker) мог организовать
        повторные попытки. Сообщение об ошибке (если есть) всегда попадает в журнал здесь же."""
        return self._run_sdk_raw(project_dir, sdk_dir, renpy_lang)





    # ------------------------------------------------------------------
    # Запуск локального сервера LibreTranslate
    # ------------------------------------------------------------------
    def _start_launch_libretranslate(self):
        self.launch_libre_btn.configure(state="disabled")
        threading.Thread(
            target=self._launch_libretranslate_worker,
            args=(lang_code(self.src_lang_var.get(), "en"),
                  lang_code(self.dest_lang_var.get(), "ru")),
            daemon=True,
        ).start()

    def _launch_libretranslate_worker(self, src, dest):
        try:
            # 1. Модели нужной пары должны лежать в папке пакетов Argos; если
            #    их нет — скачиваем (каждая около 100 МБ, нужен интернет).
            try:
                argos_packages.ensure_pair(
                    *libretranslate_launcher.libre_codes(src, dest), log=self._log)
            except argos_packages.ArgosError as e:
                self._log(tr("ОШИБКА: {0}").format(e))
                self._log(tr("Языковые пакеты не готовы — LibreTranslate не запущен."))
                return
            # 2. Загружаем только то, что нужно для выбранной пары языков:
            #    исходный, целевой и (если ни один не английский) английский —
            #    LibreTranslate переводит между неанглийскими языками «через
            #    английский».
            languages = libretranslate_launcher.languages_for_pair(src, dest)
            self._log(
                tr("LibreTranslate: загружаю языки {0} (--load-only {0}).{1}").format(
                    ",".join(languages),
                    tr(" Перевод между двумя неанглийскими языками идёт через английский.")
                    if "en" in languages and len(languages) == 3 else ""))
            proc = libretranslate_launcher.launch(languages=languages, log=self._log)
            self._server_info["libretranslate"] = {"proc": proc, "mode": None}
            self._log(
                tr("LibreTranslate запущен в отдельном окне консоли. Дождитесь "
                "в нём строки о готовности сервера (обычно "
                "'Running on http://127.0.0.1:5000'), прежде чем начинать "
                "перевод — при первом запуске сервер ещё и скачивает "
                "языковые модели, это может занять время.")
            )
        except libretranslate_launcher.LibreTranslateLauncherError as e:
            self._log(tr("ОШИБКА: {0}").format(e))
        except Exception as e:
            self._log(tr("Неожиданная ошибка при запуске LibreTranslate: {0}").format(e))
        finally:
            self.log_queue.put(("__ENABLE_WIDGET__", "launch_libre_btn"))

    # ------------------------------------------------------------------
    # Запуск локального сервера Translate Gemma
    # ------------------------------------------------------------------
    def _prepare_mtp(self, mtp_var, model_var, default):
        """Проверяет поле «Предлагать MTP токенов» и находит файл MTP рядом с
        моделью: сначала запомненный выбор, затем единственный файл с тем же
        размером модели (12B, 31B, E4B...) в имени, иначе спрашивает
        пользователя. Возвращает (токены, путь_к_файлу_MTP) или None — тогда
        запуск нужно отменить (сообщение уже показано)."""
        try:
            mtp = self._int_or_default(mtp_var.get(), default, tr("Предлагать MTP токенов"))
        except ValueError as e:
            messagebox.showerror(tr("Неверное значение"), str(e))
            return None
        if not 0 <= mtp <= gemma_launcher.MTP_MAX_TOKENS:
            messagebox.showerror(
                tr("Неверное значение"),
                tr("«Предлагать MTP токенов» — число от 0 до {0} (0 — без MTP).").format(
                    gemma_launcher.MTP_MAX_TOKENS),
            )
            return None
        if mtp == 0:
            return 0, None
        model = model_var.get().strip()
        saved = (self.settings.get("mtp_choices") or {}).get(model)
        path, options, reason = gemma_launcher.choose_mtp(model, saved)
        if reason == "none":
            messagebox.showwarning(
                tr("Модуль MTP не найден"),
                tr("Задано «Предлагать MTP токенов: {0}», но в папке модели не найден ни один "
                   "файл MTP (*.gguf с «mtp» в названии):\n{1}\n\nПоложите файл MTP в папку с "
                   "моделью либо поставьте число токенов MTP на 0.").format(
                    mtp, os.path.dirname(model) or model),
            )
            return None
        if reason == "ask":
            name = self._ask_mtp_file(model, options)
            if not name:
                return None
            path = os.path.join(os.path.dirname(model), name)
            self.settings.setdefault("mtp_choices", {})[model] = name
        return mtp, path

    def _ask_mtp_file(self, model, options):
        """Окно выбора файла MTP, когда программа не смогла определить его
        сама. Возвращает имя файла или None (отмена)."""
        result = {"name": None}
        dlg = tk.Toplevel(self)
        dlg.title(tr("Выбор файла MTP"))
        dlg.transient(self)
        dlg.resizable(False, False)
        ttk.Label(
            dlg, justify="left", wraplength=520,
            text=tr("Не удалось определить, какой файл MTP относится к модели\n{0}\n\nВыберите "
                    "подходящий файл из папки модели (выбор запомнится для этой модели):").format(
                        os.path.basename(model)),
        ).pack(padx=16, pady=(14, 8), anchor="w")

        def choose(name):
            result["name"] = name
            dlg.destroy()

        for name in options:
            ttk.Button(dlg, text=name, command=lambda n=name: choose(n)).pack(
                fill="x", padx=16, pady=3)
        ttk.Button(dlg, text=tr("Отмена"), command=dlg.destroy).pack(fill="x", padx=16, pady=(8, 14))
        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        dlg.update_idletasks()
        dlg.grab_set()
        self.wait_window(dlg)
        return result["name"]

    def _collect_llama_params(self, model_var, ngl_var, np_var, ctx_var, n_var, url_var, defaults):
        """Читает поля запуска llama-server В ГЛАВНОМ ПОТОКЕ (переменные Tk из
        фоновых потоков читать небезопасно) и проверяет их. None — ошибка (сообщение
        уже показано). defaults — модуль со значениями по умолчанию."""
        folder = self.gemma_llama_folder_var.get().strip()
        if not folder:
            messagebox.showerror(
                tr("Ошибка"), tr("Укажите папку llama.cpp (там, где лежит llama-server.exe)."))
            return None
        try:
            return {
                "folder": folder,
                "model_path": model_var.get().strip(),
                "ngl": self._int_or_default(ngl_var.get(), defaults.DEFAULT_NGL, tr("Загрузка GPU")),
                "np": self._int_or_default(np_var.get(), defaults.DEFAULT_NP, tr("Число потоков")),
                "ctx": self._int_or_default(ctx_var.get(), defaults.DEFAULT_CTX, tr("Контекстное окно")),
                "n_predict": self._int_or_default(
                    n_var.get(), defaults.DEFAULT_N_PREDICT, tr("Токенов в ответе (max)")),
                "base_url": url_var.get().strip() or defaults.DEFAULT_URL,
            }
        except ValueError as e:
            messagebox.showerror(tr("Неверное значение"), str(e))
            return None

    def _start_launch_gemma(self, restart_proc=None):
        """Запуск Translate Gemma. restart_proc — прежний процесс сервера (его сначала
        останавливаем: перезапуск при смене «Типа перевода»). Возвращает True, если запуск
        начался (параметры прошли проверку)."""
        prep = self._prepare_mtp(self.gemma_mtp_var, self.gemma_model_path_var,
                                 translate_gemma.DEFAULT_MTP)
        if prep is None:
            return False
        mtp, mtp_path = prep
        params = self._collect_llama_params(
            self.gemma_model_path_var, self.gemma_ngl_var, self.gemma_np_var,
            self.gemma_ctx_var, self.gemma_ntokens_var, self.gemma_url_var, translate_gemma)
        if params is None:
            return False
        mode = self._mode_code()          # Tk-переменные — только в главном потоке
        self.launch_gemma_btn.configure(state="disabled")
        threading.Thread(
            target=self._launch_gemma_worker, args=(params, mtp, mtp_path, mode, restart_proc),
            daemon=True,
        ).start()
        return True

    def _stop_old_server(self, proc, title, mode):
        if proc is None:
            return
        self._log(tr("Перезапускаю {0}: тип перевода «{1}».").format(
            title, mode_display(mode)))
        if not gemma_launcher.stop_process(proc):
            self._log(tr("Не удалось остановить прежний сервер {0} — закройте его окно вручную.")
                      .format(title))

    def _launch_gemma_worker(self, params, mtp=0, mtp_path=None, mode=None, restart_proc=None):
        mode = mode or gemma_launcher.DEFAULT_MODE
        try:
            self._stop_old_server(restart_proc, "Translate Gemma", mode)
            _cmd, proc = gemma_launcher.launch(
                params["folder"], params["model_path"], params["ngl"], params["np"],
                params["ctx"], params["n_predict"], params["base_url"], log=self._log,
                extra_args=gemma_launcher.sampling_args("gemma", mode),
                mtp_tokens=mtp, mtp_path=mtp_path,
            )
            self._server_info["gemma"] = {"proc": proc, "mode": mode}
            self._log(tr("Тип перевода: «{0}» (параметры выборки: {1}).").format(
                mode_display(mode), " ".join(gemma_launcher.sampling_args("gemma", mode))))
            if mtp:
                self._log(tr("MTP: использую файл {0}{1}.").format(
                    os.path.basename(mtp_path), tr(", MTP: {0} токенов").format(mtp)))
            self._log(
                tr("Translate Gemma запущена в отдельном окне консоли. Дождитесь "
                "в нём сообщения о готовности сервера, прежде чем начинать "
                "перевод — загрузка модели в память может занять время.")
            )
        except gemma_launcher.GemmaLauncherError as e:
            self._log(tr("ОШИБКА: {0}").format(e))
        except Exception as e:
            self._log(tr("Неожиданная ошибка при запуске Translate Gemma: {0}").format(e))
        finally:
            self.log_queue.put(("__ENABLE_WIDGET__", "launch_gemma_btn"))

    # ------------------------------------------------------------------
    # Запуск локального сервера Gemma 4
    # ------------------------------------------------------------------
    def _start_launch_gemma4(self, restart_proc=None):
        # MTP проверяем здесь (в главном потоке), чтобы показать предупреждения/выбор.
        prep = self._prepare_mtp(self.gemma4_mtp_var, self.gemma4_model_path_var,
                                 gemma4_translate.DEFAULT_MTP)
        if prep is None:
            return False
        mtp, mtp_path = prep
        params = self._collect_llama_params(
            self.gemma4_model_path_var, self.gemma4_ngl_var, self.gemma4_np_var,
            self.gemma4_ctx_var, self.gemma4_ntokens_var, self.gemma4_url_var, gemma4_translate)
        if params is None:
            return False
        mode = self._mode_code()
        self.launch_gemma4_btn.configure(state="disabled")
        threading.Thread(
            target=self._launch_gemma4_worker, args=(params, mtp, mtp_path, mode, restart_proc),
            daemon=True,
        ).start()
        return True

    def _launch_gemma4_worker(self, params, mtp=0, mtp_path=None, mode=None, restart_proc=None):
        mode = mode or gemma_launcher.DEFAULT_MODE
        try:
            self._stop_old_server(restart_proc, "Gemma 4", mode)
            _cmd, proc = gemma_launcher.launch(
                params["folder"], params["model_path"], params["ngl"], params["np"],
                params["ctx"], params["n_predict"], params["base_url"], log=self._log,
                extra_args=gemma4_translate.EXTRA_SERVER_ARGS + gemma_launcher.sampling_args("gemma4", mode),
                mtp_tokens=mtp, mtp_path=mtp_path,
            )
            self._server_info["gemma4"] = {"proc": proc, "mode": mode}
            self._log(tr("Тип перевода: «{0}» (параметры выборки: {1}).").format(
                mode_display(mode), " ".join(gemma_launcher.sampling_args("gemma4", mode))))
            if mtp:
                self._log(tr("MTP: использую файл {0}{1}.").format(
                    os.path.basename(mtp_path), tr(", MTP: {0} токенов").format(mtp)))
            self._log(
                tr("Gemma 4 запущена в отдельном окне консоли (с --jinja и "
                "--reasoning off{0}). Дождитесь в нём сообщения о готовности "
                "сервера, прежде чем начинать перевод. Translate Gemma и "
                "Gemma 4 одновременно запускать не нужно — они используют "
                "один порт по умолчанию.").format(
                    tr(", MTP: {0} токенов").format(mtp) if mtp else "")
            )
        except gemma_launcher.GemmaLauncherError as e:
            self._log(tr("ОШИБКА: {0}").format(e))
        except Exception as e:
            self._log(tr("Неожиданная ошибка при запуске Gemma 4: {0}").format(e))
        finally:
            self.log_queue.put(("__ENABLE_WIDGET__", "launch_gemma4_btn"))

    # ------------------------------------------------------------------
    # Обновить шрифты, включить язык
    # ------------------------------------------------------------------
    def _start_update_fonts(self):
        if not self.game_dir:
            messagebox.showerror(tr("Ошибка"), tr("Сначала выберите папку игры."))
            return
        if not os.path.isdir(self.fonts_bundle_dir):
            messagebox.showerror(
                tr("Папка game не найдена"),
                tr("Рядом с программой должна лежать папка game (со "
                "шрифтами внутри game\\fonts) — та, что идёт в комплекте. "
                "Ожидаемый путь:\n{0}").format(self.fonts_bundle_dir),
            )
            return
        lang = self.lang_code_var.get().strip()
        if lang not in game_patcher.LANGUAGE_NAMES:
            messagebox.showerror(
                tr("Неизвестный язык"),
                tr("Для кода перевода «{0}» программа не умеет подключать шрифты — "
                "поддерживаются только: {1}.")
                .format(lang, ", ".join(game_patcher.LANGUAGE_NAMES)),
            )
            return

        if not messagebox.askyesno(
            tr("Изменить файлы игры?"),
            tr("Сейчас будут скопированы файлы шрифтов в папку игры, шрифты "
            "настройки будут записаны в отдельный файл в папке game, а "
            "кнопка языка «{0}» будет добавлена в найденный файл экрана настроек. "
            "gui.rpy изменяться не будет. "
            "Продолжить?").format(lang),
        ):
            return

        self.prepare_btn.configure(state="disabled")
        self.generate_tl_btn.configure(state="disabled")
        self.generate_tl_experimental_btn.configure(state="disabled")
        self.update_fonts_btn.configure(state="disabled")
        self.delete_rpa_btn.configure(state="disabled")
        self.start_btn.configure(state="disabled")
        self.log_text.delete("1.0", "end")
        self.status_var.set(tr("Обновляю шрифты и меню языка..."))
        threading.Thread(
            target=self._update_fonts_worker, args=(lang, self._selected_user_font()),
            daemon=True,
        ).start()

    def _update_fonts_worker(self, lang, user_font):
        try:
            result = game_patcher.apply_all(
                self.fonts_bundle_dir, self.game_dir, lang, log=self._log,
                user_font=user_font,
            )
            game_patcher.write_default_language(self.game_dir, lang, self._log)
            self._fix_tl_ids(lang)
            self._log("")
            if result.get("fonts") == "done" and "error" not in result.values():
                self._log(
                    tr("Готово. Не забудьте протестировать игру — если шрифт "
                    "не отображается, проверьте, что файл шрифта в "
                    "созданном файле настроек совпадает с реальным файлом в "
                    "game/fonts.")
                )
            else:
                self._log(
                    tr("Завершено с замечаниями — см. сообщения выше.")
                )
        except Exception as e:
            self._log(tr("Неожиданная ошибка при обновлении шрифтов: {0}").format(e))
        finally:
            self.log_queue.put("__UPDATE_FONTS_DONE__")

    # ------------------------------------------------------------------
    # Фоновый поток перевода
    # ------------------------------------------------------------------


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
