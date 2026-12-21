# -*- coding: utf-8 -*-
"""
Подключение шрифтов и выбора языка в самой игре Ren'Py — то, что
раньше приходилось делать руками (кнопка «Обновить шрифты, включить
язык» в окне программы):

1) папка game рядом с программой (в ней game/fonts/...) копируется в
   папку игры с сохранением структуры;
2) в конец game/gui.rpy добавляется блок «translate <язык> python:», в
   котором для этого языка переопределяются шрифты интерфейса. Если gui.rpy
   нет (или их несколько) — тот же блок пишется в отдельный game/fonts.rpy;
3) в screen preferences() добавляется выбор языка. Файл с этим экраном
   ищется динамически: сначала screens.rpy где угодно в game/, а если его
   нет — по строке «screen preferences(» внутри всех остальных .rpy.

Правки текста вынесены в отдельные функции, которые работают только со
строками и не трогают диск, — так их можно проверять отдельно. Обе
правки безопасно повторять: если нужное уже есть в файле, шаг
пропускается, а не дублируется.

Переносы строк (CRLF/LF) и кодировка файлов игры сохраняются как были.
"""

from i18n import tr
import os
import re
import shutil
import time
import zipfile

import user_fonts

# Раньше шрифты были зашиты жёстко (4_LXGWWenKaiTC-Regular/-Bold) — теперь
# программа сама находит нужную пару файлов по универсальному суффиксу
# имени "-Regular.ttf/.otf" и "-Bold.ttf/.otf" где угодно внутри папки
# bundle_dir (обычно это game/fonts/...). Это позволяет подставить в игру
# любой другой шрифт — достаточно положить в game/fonts ровно два файла
# с такими суффиксами, остальное (сопутствующие файлы шрифтов для других
# языков и т.п.) не трогается и не мешает поиску.
_RE_REGULAR_FONT = re.compile(r'-Regular\.(ttf|otf)$', re.IGNORECASE)
_RE_BOLD_FONT = re.compile(r'-Bold\.(ttf|otf)$', re.IGNORECASE)
# "Light" — третий, НЕОБЯЗАТЕЛЬНЫЙ шрифт из того же комплекта. Нужен не
# для общего текста игры (для этого хватает Regular/Bold), а для замены
# ИНДИВИДУАЛЬНЫХ шрифтов конкретных персонажей (who_font=... в
# Character(...)) — такие шрифты часто декоративные/стилизованные и почти
# никогда не поддерживают кириллицу, значит, при переводе имени персонажа
# на русский текст в его собственном шрифте превратится в кракозябры,
# если не подменить и этот шрифт тоже. См. character_names.py.
_RE_LIGHT_FONT = re.compile(r'-Light\.(ttf|otf)$', re.IGNORECASE)


class FontsNotFoundError(Exception):
    """Не удалось однозначно найти пару файлов шрифта (Regular/Bold) в
    папке bundle_dir — либо ни одного подходящего файла, либо больше
    одного кандидата (тогда программа не может сама угадать, какой из
    них нужен)."""


def _find_one_font(bundle_dir, pattern, suffix_label):
    matches = []
    for root, _dirs, files in os.walk(bundle_dir):
        for name in files:
            if pattern.search(name):
                rel = os.path.relpath(os.path.join(root, name), bundle_dir)
                matches.append(rel.replace(os.sep, "/"))
    if not matches:
        raise FontsNotFoundError(
            tr("В папке {0} не найден файл шрифта с именем вида "
            "\"*-{1}.ttf\" или \"*-{1}.otf\". Положите туда файл шрифта "
            "с таким суффиксом в имени (например, \"MyFont-{1}.ttf\").")
            .format(bundle_dir, suffix_label)
        )
    if len(matches) > 1:
        raise FontsNotFoundError(
            tr("В папке {0} найдено сразу несколько файлов с суффиксом "
            "\"-{1}\": {2}. Оставьте там только один такой файл — "
            "программа не может сама угадать, какой из них нужен "
            "использовать.").format(bundle_dir, suffix_label, ", ".join(matches))
        )
    return matches[0]


def find_light_font(bundle_dir):
    """Ищет необязательный запасной шрифт с суффиксом "-Light" (та же
    логика, что у _find_one_font, но без исключения при полном
    отсутствии файла — не у каждой игры есть персонажи со своим
    who_font, так что этот шрифт может быть не нужен вовсе). Бросает
    FontsNotFoundError только при НЕОДНОЗНАЧНОСТИ (несколько
    кандидатов) — как и для Regular/Bold, программа не угадывает,
    какой из них нужен. Возвращает относительный путь (с "/") или None,
    если такого файла в bundle_dir просто нет."""
    matches = []
    for root, _dirs, files in os.walk(bundle_dir):
        for name in files:
            if _RE_LIGHT_FONT.search(name):
                rel = os.path.relpath(os.path.join(root, name), bundle_dir)
                matches.append(rel.replace(os.sep, "/"))
    if not matches:
        return None
    if len(matches) > 1:
        raise FontsNotFoundError(
            tr("В папке {0} найдено сразу несколько файлов с суффиксом "
            "\"-Light\": {1}. Оставьте там только один такой файл.")
            .format(bundle_dir, ", ".join(matches))
        )
    return matches[0]


def find_font_files(bundle_dir):
    """Ищет в bundle_dir пару файлов шрифта по суффиксам "-Regular" и
    "-Bold" (расширение .ttf или .otf, регистр не важен). Возвращает
    (regular_rel, bold_rel) — пути относительно bundle_dir с "/" вместо
    os.sep (как их ожидает Ren'Py в gui.rpy). Бросает FontsNotFoundError
    с понятным текстом, если файл не найден или найдено больше одного
    кандидата на роль."""
    regular = _find_one_font(bundle_dir, _RE_REGULAR_FONT, "Regular")
    bold = _find_one_font(bundle_dir, _RE_BOLD_FONT, "Bold")
    return regular, bold

# Коды языков, с которыми работает программа, и их английские названия
# для подписи кнопки в меню игры (так же называет их сам Ren'Py).
LANGUAGE_NAMES = {
    "ru": "Russian",
    "fr": "French",
    "es": "Spanish",
    "zh": "Chinese",
    "en": "English",
    "ar": "Arabic",
    "hi": "Hindi",
    "id": "Indonesian",
    "vi": "Vietnamese",
    "uk": "Ukrainian",
    "de": "German",
    "it": "Italian",
    "pl": "Polish",
    "pt": "Portuguese",
    "ja": "Japanese",
    "ko": "Korean",
    "tr": "Turkish",
}

# Результаты правки текста файла.
DONE = "done"                  # текст изменён, его нужно записать
DONE_APPENDED = "done_appended"  # текст изменён: наш язык добавлен в уже существующий список
ALREADY = "already"            # нужное уже есть — ничего не менять
NO_SCREEN = "no_screen"        # в файле нет screen preferences()
NO_ANCHOR = "no_anchor"        # в этом экране нет вообще ни одного vbox:


def detect_newline(text):
    """Какой перенос строки использует файл (по первому найденному)."""
    idx = text.find("\n")
    if idx > 0 and text[idx - 1] == "\r":
        return "\r\n"
    return "\n"


def _indent_len(line):
    return len(line) - len(line.lstrip(" \t"))


def _leading_ws(line):
    return line[:_indent_len(line)]


# ---------------------------------------------------------------------------
# gui.rpy — шрифты для выбранного языка
# ---------------------------------------------------------------------------

def font_block_lines(lang, regular_font, bold_font):
    """Возвращает translate-python блок со шрифтами всех стандартных
    текстовых типов нового GUI Ren'Py, а также со старыми именами
    переменных для совместимости с устаревшими GUI.

    Regular используется для основного текста и второстепенного интерфейса;
    Bold — для имён персонажей, заголовков и основных кнопок действий.
    DejaVuSans остаётся для glyph_font: Ren'Py включает его в игру, а он
    предназначен для служебных символов вроде стрелок индикатора пропуска.
    """
    return [
        "translate {0} python:".format(lang),
        "",
        # Основные виды текста.
        '    gui.text_font = "{0}"'.format(regular_font),
        '    gui.dialogue_text_font = "{0}"'.format(regular_font),
        '    gui.name_text_font = "{0}"'.format(bold_font),
        '    gui.interface_text_font = "{0}"'.format(regular_font),
        '    gui.system_font = "{0}"'.format(regular_font),
        '    gui.glyph_font = "DejaVuSans.ttf"',
        "",
        # Стандартные типы кнопок Ren'Py.
        '    gui.button_text_font = "{0}"'.format(bold_font),
        '    gui.choice_button_text_font = "{0}"'.format(bold_font),
        '    gui.quick_button_text_font = "{0}"'.format(regular_font),
        '    gui.navigation_button_text_font = "{0}"'.format(bold_font),
        '    gui.page_button_text_font = "{0}"'.format(regular_font),
        '    gui.slot_button_text_font = "{0}"'.format(regular_font),
        '    gui.radio_button_text_font = "{0}"'.format(regular_font),
        '    gui.check_button_text_font = "{0}"'.format(regular_font),
        '    gui.test_button_text_font = "{0}"'.format(regular_font),
        '    gui.help_button_text_font = "{0}"'.format(regular_font),
        '    gui.confirm_button_text_font = "{0}"'.format(bold_font),
        '    gui.nvl_button_text_font = "{0}"'.format(bold_font),
        "",
        # Остальные стандартные типы текста.
        '    gui.input_text_font = "{0}"'.format(regular_font),
        '    gui.input_prompt_text_font = "{0}"'.format(regular_font),
        '    gui.label_text_font = "{0}"'.format(bold_font),
        '    gui.prompt_text_font = "{0}"'.format(regular_font),
        '    gui.notify_text_font = "{0}"'.format(regular_font),
        "",
        # Старые названия и дополнительные переменные старых GUI.
        '    gui.default_font = "{0}"'.format(regular_font),
        '    gui.name_font = "{0}"'.format(bold_font),
        '    gui.credit_font = "{0}"'.format(regular_font),
        '    gui.main_menu_button_text_font = "{0}"'.format(regular_font),
        '    gui.interface_font = "{0}"'.format(regular_font),
    ]


def patch_gui_text(text, lang, regular_font, bold_font):
    """Добавляет в конец текста gui.rpy блок шрифтов для языка lang.
    Возвращает (статус, новый_текст). ALREADY — блок для этого языка
    уже есть (свой, добавленный ранее или вручную)."""
    if re.search(r'(?m)^translate\s+{0}\s+python\s*:'.format(re.escape(lang)), text):
        return _replace_own_font_block(text, lang, regular_font, bold_font)
    nl = detect_newline(text)
    if text and not text.endswith(("\n", "\r")):
        text += nl
    # Ровно одна пустая строка между старым содержимым и новым блоком.
    if text and not re.search(r'(?:\r?\n)[ \t]*\r?\n\Z', text):
        text += nl
    return DONE, text + nl.join(font_block_lines(lang, regular_font, bold_font)) + nl


def _replace_own_font_block(text, lang, regular_font, bold_font):
    """Меняет шрифты в блоке, добавленном программой раньше. Блок, где есть что-то
    кроме присваивания шрифтов (написан вручную или самой игрой), не трогается."""
    pattern = (r'(?m)^translate[ \t]+{0}[ \t]+python[ \t]*:[ \t]*\r?\n'
               r'(?:(?:[ \t]+gui\.\w*font[ \t]*=[ \t]*"[^"\r\n]*")?[ \t]*(?:\r?\n|\Z))+'
               ).format(re.escape(lang))
    m = re.search(pattern, text)
    if not m or re.match(r'[ \t]+\S', text[m.end():]):
        return ALREADY, text
    nl = detect_newline(text)
    old = m.group(0)
    tail = old[len(old.rstrip()):]
    new = nl.join(font_block_lines(lang, regular_font, bold_font)) + tail
    if new == old:
        return ALREADY, text
    return DONE, text[:m.start()] + new + text[m.end():]


def copy_user_font(files, game_dir):
    """Копирует выбранный шрифт в game/fonts. files: {начертание: (путь, номер в ttc)}.
    Возвращает (regular, bold, light) — пути для gui.rpy."""
    target = os.path.join(game_dir, "fonts")
    os.makedirs(target, exist_ok=True)
    rel = {}
    for style, face in files.items():
        shutil.copy2(face[0], os.path.join(target, os.path.basename(face[0])))
        font_dir = os.path.dirname(face[0])
        for fname in os.listdir(font_dir):
            if fname.lower().startswith("ofl") and fname.lower().endswith(".txt"):
                shutil.copy2(os.path.join(font_dir, fname), target)
        rel[style] = user_fonts.game_name(face)
    regular = rel.get("regular") or rel.get("bold") or rel.get("light")
    return regular, rel.get("bold") or regular, rel.get("light") or regular


# Переносы строк для японского и корейского, направление письма для арабского.
_LANGUAGE_SETTINGS = {
    "ja": ["translate ja style default:", '    language "japanese-strict"'],
    "ko": ["translate ko style default:", '    language "korean-with-spaces"'],
    "ar": [
        "init 999 python:",
        "    _tbb_rtl_default = config.rtl",
        "",
        "    def _tbb_rtl():",
        '        is_ar = (_preferences.language == "ar")',
        "        config.rtl = True if is_ar else _tbb_rtl_default",
        "",
        "    config.change_language_callbacks.append(_tbb_rtl)",
        "    _tbb_rtl()",
        "",
        "translate ar style say_dialogue:",
        "    text_align 1.0",
        "    xanchor 1.0",
        "    xpos (config.screen_width - gui.name_xpos)",
        "    xfill True",
        "",
        "translate ar style say_thought:",
        "    text_align 1.0",
        "    xanchor 1.0",
        "    xpos (config.screen_width - gui.name_xpos)",
        "    xfill True",
        "",
        "translate ar style namebox:",
        "    xanchor 1.0",
        "    xpos (config.screen_width - gui.name_xpos)",
        "",
        "translate ar style say_label:",
        "    xalign 1.0",
    ],
}


def write_language_settings(game_dir, lang, log):
    """Создаёт отдельный файл настроек языка (файлы самой игры не меняются)."""
    lines = _LANGUAGE_SETTINGS.get(lang)
    if not lines:
        return
    path = os.path.join(game_dir, "zz_translator_{0}.rpy".format(lang))
    write_text(path, "\n".join(lines) + "\n")
    log(tr("  Добавлены настройки языка: {0}.").format(path))


# ---------------------------------------------------------------------------
# screens.rpy — выбор языка в настройках
# ---------------------------------------------------------------------------

def language_selector_lines(lang, name, base_indent, child_indent):
    return [
        base_indent + "vbox:",
        child_indent + 'style_prefix "radio"',
        child_indent + 'label _("Language")',
        child_indent + 'textbutton _("English") action Language(None)',
        child_indent + 'textbutton _("{0}") action Language("{1}")'.format(name, lang),
    ]


def find_existing_language_button(text, lang, name):
    """Возвращает строку-описание того, что найдено (для журнала), либо
    None, если в файле выбора этого языка ещё нет. Ищем и кнопку с
    подписью языка, и любой другой вызов Language("<код>") — например,
    если у игры уже есть свой выбор языка."""
    if re.search(r'''textbutton\s+_\(\s*(["']){0}\1\s*\)'''.format(re.escape(name)), text):
        return 'textbutton _("{0}")'.format(name)
    if re.search(r'''Language\(\s*(["']){0}\1\s*\)'''.format(re.escape(lang)), text):
        return 'Language("{0}")'.format(lang)
    return None


_RE_VBOX_HEADER = re.compile(r'^[ \t]*vbox\s*:\s*(#.*)?$')
# Название блока языка в разных играх пишут то с обёрткой _(...) для
# перевода, то без неё ("Language" — служебное слово интерфейса, не
# реплика, так что оба варианта встречаются).
_RE_LANGUAGE_LABEL = re.compile(r'''label\s+_?\(?\s*(["'])Language\1\)?''')
_RE_LANGUAGE_ACTION = re.compile(r'Language\s*\(')
_RE_EXISTING_TEXTBUTTON_WRAPPED = re.compile(r'''textbutton\s+_\(\s*["']''')


def _vbox_span(lines, header_idx, end):
    """Для vbox:, начинающегося в header_idx, возвращает
    (last_content_idx, child_indent) — индекс последней содержательной
    строки его тела (туда же вставляется новая строка, если понадобится)
    и отступ, которым пользуются его дочерние строки (сам отступ как
    литеральная строка пробелов/табов — какой встретился в файле, такой
    и повторяем; None, если тело пустое)."""
    header_len = _indent_len(lines[header_idx])
    last_content = header_idx
    child_indent = None
    for k in range(header_idx + 1, end):
        line = lines[k]
        if not line.strip():
            continue
        if _indent_len(line) <= header_len:
            break
        if child_indent is None:
            child_indent = _leading_ws(line)
        last_content = k
    return last_content, child_indent


def patch_screens_text(text, lang, name):
    """Вставляет выбор языка в screen preferences(). Порядок попыток:

    1. Ищет уже существующий vbox с выбором языка — по строке
       label "Language"/_("Language") или по любому действию
       Language(...) внутри него (берётся САМЫЙ ВНУТРЕННИЙ такой vbox) —
       и добавляет туда ОДНУ строку с нашим языком: тот же отступ, что у
       соседних строк, подпись кнопки всегда в _(...).
    2. Если такого блока нет вообще — вставляет свой собственный полный
       блок (см. language_selector_lines) сразу после ПОСЛЕДНЕГО vbox:
       в этом экране, какой бы он ни был. Раньше вместо этого требовался
       конкретно блок с label "Rollback Side" — это было привязкой к
       структуре одной конкретной игры, которая есть далеко не у каждой.

    Возвращает (статус, новый_текст_или_описание):
      DONE_APPENDED — наш язык добавлен в уже существующий список языков;
      DONE          — вставлен новый блок выбора языка целиком;
      ALREADY       — выбор этого языка уже есть, второй элемент — что
                      именно найдено (строка для журнала);
      NO_SCREEN     — в файле нет screen preferences(), файл не менялся;
      NO_ANCHOR     — в этом экране вообще нет ни одного vbox:, не знаем,
                      куда вставлять, файл не менялся.
    """
    found = find_existing_language_button(text, lang, name)
    if found:
        return ALREADY, found

    nl = detect_newline(text)
    lines = text.splitlines(keepends=True)

    start = None
    for i, line in enumerate(lines):
        if re.match(r'screen\s+preferences\s*\(', line):
            start = i
            break
    if start is None:
        return NO_SCREEN, text

    # Экран заканчивается на первой непустой строке без отступа
    # (следующий верхнеуровневый оператор).
    end = len(lines)
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if line.strip() and not line[0] in " \t" and not line.lstrip().startswith("#"):
            end = i
            break

    vbox_headers = [i for i in range(start, end) if _RE_VBOX_HEADER.match(lines[i])]
    if not vbox_headers:
        return NO_ANCHOR, text

    # --- Попытка №1: свой список языков у игры уже есть — дописываем
    # туда, а не заводим второй, дублирующий блок. Перебираем vbox с
    # КОНЦА: внешний vbox (например, весь экран настроек) тоже
    # "содержит" label Language где-то глубоко внутри, и при переборе
    # сверху вниз нашёлся бы он, а не вложенный vbox с самим списком
    # языков — кнопка оказывалась в самом конце экрана. Вложенные блоки
    # всегда идут в файле ПОЗЖЕ внешних, так что первое совпадение с
    # конца — самый внутренний подходящий vbox. -------------------------
    for header_idx in reversed(vbox_headers):
        last_content, child_indent = _vbox_span(lines, header_idx, end)
        body = "".join(lines[header_idx + 1:last_content + 1])
        if not (_RE_LANGUAGE_LABEL.search(body) or _RE_LANGUAGE_ACTION.search(body)):
            continue
        if child_indent is None:
            child_indent = _leading_ws(lines[header_idx]) + "    "
        # Подпись кнопки всегда в _() — даже если у соседней кнопки
        # ("English") обёртки нет: так строку можно переводить.
        new_line = child_indent + 'textbutton _("{0}") action Language("{1}")'.format(name, lang)
        if not lines[last_content].endswith(("\n", "\r")):
            lines[last_content] += nl
        lines[last_content + 1:last_content + 1] = [new_line + nl]
        return DONE_APPENDED, "".join(lines)

    # --- Попытка №2: своего блока с языком нет — вставляем целиком новый,
    # сразу после последнего vbox: в этом экране (было: обязательно после
    # блока с "Rollback Side", что есть не у каждой игры). ----------------
    header_idx = vbox_headers[-1]
    last_content, child_indent = _vbox_span(lines, header_idx, end)
    header_indent = _leading_ws(lines[header_idx])
    if child_indent is None:
        child_indent = header_indent + "    "

    if not lines[last_content].endswith(("\n", "\r")):
        lines[last_content] += nl

    new_block = [nl]  # пустая строка перед новым блоком
    new_block += [
        l + nl for l in language_selector_lines(lang, name, header_indent, child_indent)
    ]
    lines[last_content + 1:last_content + 1] = new_block
    return DONE, "".join(lines)


# ---------------------------------------------------------------------------
# Работа с файлами
# ---------------------------------------------------------------------------

def read_text(path):
    """Читает файл как UTF-8 БЕЗ преобразования переносов строк (и с
    сохранением BOM, если он был) — чтобы при записи обратно файл не
    менялся нигде, кроме нашей вставки."""
    with open(path, "rb") as f:
        return f.read().decode("utf-8")


def write_text(path, text):
    with open(path, "wb") as f:
        f.write(text.encode("utf-8"))


def copy_bundle(src_game_dir, dst_game_dir, log=None):
    """Копирует содержимое папки game рядом с программой в папку game
    игры, сохраняя структуру (game/fonts/... -> <игра>/game/fonts/...).
    Уже существующие файлы с теми же именами перезаписываются. Возвращает
    число скопированных файлов."""
    log = log or (lambda msg: None)
    count = 0
    for root, _dirs, files in os.walk(src_game_dir):
        rel = os.path.relpath(root, src_game_dir)
        target_dir = dst_game_dir if rel == "." else os.path.join(dst_game_dir, rel)
        os.makedirs(target_dir, exist_ok=True)
        for name in files:
            shutil.copy2(os.path.join(root, name), os.path.join(target_dir, name))
            count += 1
    return count


def missing_fonts(game_dir, *fonts):
    """Список шрифтов (Regular, Bold и, если он есть в комплекте, Light — пустые
    значения пропускаются), которых после копирования нет в папке игры."""
    result = []
    for rel in fonts:
        if rel and not os.path.isfile(os.path.join(game_dir, *rel.split("/"))):
            result.append(rel)
    return result


class PatchTargetError(Exception):
    """Не удалось однозначно найти файл, который нужно поправить (gui.rpy
    или screens.rpy) — либо его нет нигде в game/, либо найдено больше
    одного кандидата с таким именем в разных подпапках."""


def find_game_file(game_dir, filename):
    """Ищет файл с именем filename (без учёта регистра) где угодно
    внутри game_dir, кроме game/tl (там переводы, не исходники игры).
    Многие игры кладут gui.rpy/screens.rpy не в корень game/, а в свою
    произвольную подпапку (например game/scripts/GUI/) — поэтому вместо
    жёсткого os.path.join(game_dir, filename) ищем по всему дереву.
    Возвращает полный путь, либо None, если файла нигде нет. Бросает
    PatchTargetError, если найдено больше одного совпадения — программа
    не гадает, какой из них настоящий."""
    matches = []
    target = filename.lower()
    for root, dirs, files in os.walk(game_dir):
        dirs[:] = [d for d in dirs if d.lower() != "tl"]
        for name in files:
            if name.lower() == target:
                matches.append(os.path.join(root, name))
    if not matches:
        return None
    if len(matches) > 1:
        raise PatchTargetError(
            tr("Найдено больше одного файла {0}: {1}. Программа не может "
            "сама угадать, какой из них настоящий — уберите лишний или "
            "разберитесь вручную.").format(filename, ", ".join(matches))
        )
    return matches[0]


# Файл со шрифтами, который создаётся, если у игры нет (или не однозначно найден) gui.rpy.
FONTS_FILENAME = "fonts.rpy"

# Заголовок экрана настроек: "screen preferences():" в начале строки (допускаются
# лишние пробелы и параметры/теги после скобки). Закомментированные и вложенные
# строки не подходят — экран всегда объявляется без отступа.
_RE_PREFERENCES_SCREEN_BYTES = re.compile(rb'(?m)^(?:\xef\xbb\xbf)?screen[ \t]+preferences[ \t]*\(')


def _iter_rpy_files(game_dir):
    """Все .rpy внутри game_dir, кроме game/tl (там переводы, а не исходники игры)."""
    for root, dirs, files in os.walk(game_dir):
        dirs[:] = [d for d in dirs if d.lower() != "tl"]
        for name in files:
            if name.lower().endswith(".rpy"):
                yield os.path.join(root, name)


def has_preferences_screen(path):
    """True, если в файле объявлен screen preferences()."""
    try:
        with open(path, "rb") as f:
            return bool(_RE_PREFERENCES_SCREEN_BYTES.search(f.read()))
    except OSError:
        return False


def find_screens_file(game_dir, log=None):
    """Ищет файл, в котором объявлен screen preferences() (меню настроек игры).

    1. Файл screens.rpy где угодно внутри game_dir (кроме game/tl) — если в нём
       действительно есть screen preferences().
    2. Если такого нет (файл называется иначе, лежит в другой папке или экран
       настроек вынесен отдельно) — поиск по содержимому всех остальных .rpy
       игры: строка «screen preferences(...)» в начале строки.

    Возвращает полный путь либо None (нигде не найдено). Бросает PatchTargetError,
    если подходящих файлов несколько — программа не гадает, какой из них настоящий.
    """
    log = log or (lambda msg: None)
    named = [p for p in _iter_rpy_files(game_dir)
             if os.path.basename(p).lower() == "screens.rpy"]
    named_ok = [p for p in named if has_preferences_screen(p)]
    if len(named_ok) == 1:
        return named_ok[0]
    if len(named_ok) > 1:
        raise PatchTargetError(
            tr("Найдено несколько файлов с экраном preferences: {0}. Программа не может "
               "сама угадать, какой из них настоящий — уберите лишний или добавьте выбор "
               "языка в меню настроек вручную.").format(", ".join(named_ok))
        )
    if named:
        log(tr("  Файл screens.rpy найден, но экрана preferences в нём нет — ищу по содержимому "
               "остальных .rpy файлов игры..."))
    else:
        log(tr("  Файл screens.rpy не найден — ищу экран preferences по содержимому "
               "всех .rpy файлов игры..."))
    found = [p for p in _iter_rpy_files(game_dir)
             if p not in named and has_preferences_screen(p)]
    if not found:
        return None
    if len(found) > 1:
        raise PatchTargetError(
            tr("Найдено несколько файлов с экраном preferences: {0}. Программа не может "
               "сама угадать, какой из них настоящий — уберите лишний или добавьте выбор "
               "языка в меню настроек вручную.").format(", ".join(found))
        )
    return found[0]


def find_font_target(game_dir):
    """Куда прописывать шрифты: (путь, причина).
    'gui'       — найден один gui.rpy, пишем в его конец;
    'missing'   — gui.rpy нет, шрифты пойдут в game/fonts.rpy (создаётся при необходимости);
    'ambiguous' — gui.rpy несколько, тоже используем game/fonts.rpy."""
    fonts_path = os.path.join(game_dir, FONTS_FILENAME)
    try:
        gui_path = find_game_file(game_dir, "gui.rpy")
    except PatchTargetError:
        return fonts_path, "ambiguous"
    if gui_path:
        return gui_path, "gui"
    return fonts_path, "missing"


BACKUP_ZIP_NAME = "_translator_backup_gui_screens.zip"
BACKUP_README_NAME = "_translator_backup_README.txt"


def project_root_of(game_dir):
    """Корень игры — папка, в которой лежит папка game."""
    norm = os.path.normpath(game_dir)
    return os.path.dirname(norm) if os.path.basename(norm).lower() == "game" else norm


def _write_backup_readme(root, arc_names):
    readme = (
        tr("Резервная копия файлов, которые изменила программа Universal RenPy "
           "Translator\n"
           "Обновлена: {when}\n\n"
           "Архив: {zip_name} (лежит в корне игры)\n"
           "Внутри (пути указаны от корня игры; каждый файл попадает в архив один "
           "раз — перед своей первой правкой, поэтому в нём всегда первоначальный "
           "вариант):\n{names}\n\n"
           "Как вернуть файлы, если после правок что-то пошло не так:\n"
           "1. Распакуйте архив {zip_name} ПРЯМО В ЭТУ ПАПКУ с заменой "
           "существующих файлов:\n   {root}\n"
           "   (пути внутри архива уже содержат папку game и вложенные папки, "
           "файлы встанут на свои места).\n"
           "2. Если рядом с этими файлами лежат одноимённые .rpyc "
           "(например gui.rpyc, screens.rpyc) — удалите их: Ren'Py пересоберёт их сам.\n\n"
           "Новые файлы добавляются в архив по мере правок (шрифты и меню языка; "
           "автоисправление ошибок при создании файлов перевода); уже сохранённые "
           "файлы не перезаписываются.\n")
    ).format(
        when=time.strftime("%Y-%m-%d %H:%M:%S"),
        zip_name=BACKUP_ZIP_NAME,
        names="\n".join("   " + n for n in sorted(arc_names)),
        root=root,
    )
    with open(os.path.join(root, BACKUP_README_NAME), "w", encoding="utf-8-sig") as f:
        f.write(readme)


def backup_files(root, paths, log=None):
    """Кладёт файлы paths в резервный архив в КОРНЕ игры (root; не в game/ — Ren'Py читает
    любые .rpy внутри game, и копия дала бы двойные определения), с сохранением вложенности
    папок относительно корня. Архив создаётся при первой необходимости и дополняется:
    файл, который уже лежит в архиве, НЕ перезаписывается — в нём всегда самая первая
    (нетронутая) версия. Рядом обновляется текстовая инструкция по откату.
    Возвращает список относительных путей, добавленных в архив сейчас (пустой — всё уже было),
    либо None при ошибке — тогда вызывающий код не должен менять эти файлы."""
    log = log or (lambda msg: None)
    zip_path = os.path.join(root, BACKUP_ZIP_NAME)
    try:
        existing = set()
        if os.path.isfile(zip_path):
            with zipfile.ZipFile(zip_path) as zf:
                existing = set(zf.namelist())
        todo = []
        for path in paths:
            arc = os.path.relpath(path, root).replace(os.sep, "/")
            if arc not in existing and os.path.isfile(path) and arc not in [a for _p, a in todo]:
                todo.append((path, arc))
        if todo:
            with zipfile.ZipFile(zip_path, "a", zipfile.ZIP_DEFLATED) as zf:
                for path, arc in todo:
                    zf.write(path, arc)
        added = [arc for _p, arc in todo]
        if added or (existing and not os.path.isfile(os.path.join(root, BACKUP_README_NAME))):
            _write_backup_readme(root, existing | set(added))
    except Exception as e:
        log(tr("  ОШИБКА создания резервной копии: {0}").format(e))
        return None
    if added:
        if existing:
            log(tr("  В резервную копию добавлено файлов: {0} ({1}).").format(len(added), zip_path))
        else:
            log(tr("  Резервная копия создана: {0} (инструкция по откату: {1}).").format(
                zip_path, BACKUP_README_NAME))
    return added


def restore_from_backup(root, path):
    """Возвращает файл path в первоначальный вид из резервного архива. True — восстановлен,
    False — в архиве его нет (или архива нет)."""
    zip_path = os.path.join(root, BACKUP_ZIP_NAME)
    arc = os.path.relpath(path, root).replace(os.sep, "/")
    try:
        with zipfile.ZipFile(zip_path) as zf:
            data = zf.read(arc)
        with open(path, "wb") as f:
            f.write(data)
        return True
    except Exception:
        return False


def backup_originals(game_dir, log=None):
    """Перед первой правкой кладёт в резервный архив (корень игры) исходные gui.rpy, файл с
    экраном настроек (обычно screens.rpy) и уже существующий fonts.rpy (см. backup_files()).
    Возвращает 'created' / 'exists' / 'nothing' / 'error'."""
    log = log or (lambda msg: None)
    root = project_root_of(game_dir)
    files = []
    gui_path, _why = find_font_target(game_dir)
    if os.path.isfile(gui_path):
        files.append(gui_path)
    try:
        screens_path = find_screens_file(game_dir)
    except PatchTargetError as e:
        log(tr("  Резервная копия: {0}").format(e))
        screens_path = None
    if screens_path and screens_path not in files:
        files.append(screens_path)
    if not files:
        log(tr("  Резервная копия: gui.rpy и screens.rpy не найдены — копировать нечего."))
        return "nothing"
    added = backup_files(root, files, log=log)
    if added is None:
        return "error"
    if not added:
        log(tr("  Резервная копия уже есть ({0}) — не перезаписываю, в ней остаются "
               "первоначальные файлы.").format(os.path.join(root, BACKUP_ZIP_NAME)))
        return "exists"
    return "created"


def apply_all(bundle_dir, game_dir, lang, log=None, user_font=None):
    """Выполняет все три шага. Пишет ход работы в log(msg). Возвращает
    словарь со статусом каждого шага: 'fonts', 'gui', 'screens' — одно
    из 'done' / 'already' / 'skipped' / 'error'."""
    log = log or (lambda msg: None)
    name = LANGUAGE_NAMES[lang]
    result = {"fonts": "error", "gui": "skipped", "screens": "skipped"}

    # --- 0. определяем, какая пара файлов шрифта лежит в bundle_dir ----
    # (ищем по суффиксам "-Regular"/"-Bold" в имени файла — так это
    # работает для любого шрифта, а не только для одного зашитого).
    if not user_font:
        try:
            regular_font, bold_font = find_font_files(bundle_dir)
        except FontsNotFoundError as e:
            log(str(e))
            return result
        log(tr("Найдена пара шрифтов: {0} / {1}.").format(regular_font, bold_font))
        # Light — необязательный запасной шрифт для имён персонажей со своим who_font;
        # проверяется так же, как Regular/Bold (неоднозначность — ошибка, после
        # копирования файл должен быть в игре), но его отсутствие в комплекте не ошибка.
        try:
            light_font = find_light_font(bundle_dir)
        except FontsNotFoundError as e:
            log(str(e))
            return result
        if light_font:
            log(tr("Найден запасной шрифт (Light): {0}.").format(light_font))
        else:
            log(
                tr("Запасной шрифт (*-Light.ttf/.otf) в папке {0} не найден — он "
                "необязателен, но без него шрифты имён персонажей со своим who_font "
                "не будут заменяться галочкой «Применить локализованные имена».")
                .format(bundle_dir)
            )

    # --- 0б. резервная копия gui.rpy / screens.rpy (до любых правок) -----
    log(tr("Резервная копия gui.rpy и screens.rpy..."))
    backup_originals(game_dir, log=log)

    # --- 1. шрифты -----------------------------------------------------
    log(tr("1/3. Копирую шрифты в папку игры..."))
    try:
        if user_font:
            regular_font, bold_font, light_font = copy_user_font(user_font, game_dir)
            count = len({face[0] for face in user_font.values()})
        else:
            count = copy_bundle(bundle_dir, game_dir, log=log)
    except Exception as e:
        log(tr("  ОШИБКА копирования: {0}").format(e))
        return result
    log(tr("  Скопировано файлов: {0} (в {1}).").format(count, game_dir))
    missing = missing_fonts(game_dir, *[f.split("@")[-1] for f in (regular_font, bold_font, light_font) if f])
    if missing:
        log(
            tr("  ОШИБКА: после копирования в игре нет шрифтов, на которые "
            "должен ссылаться gui.rpy: {0}. Дальше не иду, чтобы не "
            "сломать игру ссылкой на несуществующий шрифт.").format(", ".join(missing))
        )
        return result
    result["fonts"] = "done"

    # --- 2. шрифты в gui.rpy (или в отдельный fonts.rpy) ----------------
    log(tr("2/3. Подключаю шрифты (язык: {0})...").format(lang))
    gui_path, why = find_font_target(game_dir)
    if why == "missing":
        log(tr("  gui.rpy не найден в папке game — шрифты будут прописаны в отдельный "
               "файл {0}.").format(FONTS_FILENAME))
    elif why == "ambiguous":
        log(tr("  В папке game найдено несколько файлов gui.rpy — шрифты будут прописаны в "
               "отдельный файл {0}.").format(FONTS_FILENAME))
    gui_name = os.path.basename(gui_path)
    try:
        existed = os.path.isfile(gui_path)
        old_text = read_text(gui_path) if existed else ""
        status, new_text = patch_gui_text(old_text, lang, regular_font, bold_font)
        if status == ALREADY:
            log(
                tr("  В {0} уже есть блок «translate {1} python:» — шаг пропущен, "
                   "файл не менялся.").format(gui_name, lang)
            )
            result["gui"] = "already"
        else:
            write_text(gui_path, new_text)
            if existed:
                log(tr("  В конец {0} добавлен блок «translate {1} python:».").format(gui_name, lang))
            else:
                log(tr("  Создан файл {0} с блоком «translate {1} python:».").format(gui_path, lang))
            result["gui"] = "done"
    except Exception as e:
        log(tr("  ОШИБКА при правке {0}: {1}").format(gui_name, e))
        result["gui"] = "error"

    try:
        write_language_settings(game_dir, lang, log)
    except OSError as e:
        log(tr("  ОШИБКА: {0}").format(e))
        result["gui"] = "error"

    # --- 3. выбор языка в screen preferences() ---------------------------
    log(tr("3/3. Добавляю выбор языка в настройки (screen preferences)..."))
    try:
        screens_path = find_screens_file(game_dir, log=log)
    except PatchTargetError as e:
        log(tr("  ОШИБКА: {0}").format(e))
        screens_path = None
        result["screens"] = "error"
    if screens_path is None and result.get("screens") != "error":
        log(
            tr("  Файл с экраном настроек (screen preferences) не найден нигде в папке game — "
               "шаг пропущен. Если у игры остались только скомпилированные .rpyc, сначала "
               "нажмите «Подготовить игру». Либо добавьте выбор языка в меню настроек вручную.")
        )
    elif screens_path is not None:
        screens_name = os.path.basename(screens_path)
        try:
            rel = os.path.relpath(screens_path, game_dir).replace(os.sep, "/")
        except ValueError:
            rel = screens_path
        log(tr("  Экран настроек найден в файле: {0}").format(rel))
        try:
            status, payload = patch_screens_text(read_text(screens_path), lang, name)
            if status == DONE_APPENDED:
                write_text(screens_path, payload)
                log(
                    tr("  В screen preferences() ({0}) уже был свой список языков — "
                       "в него добавлена кнопка «{1}».").format(screens_name, name)
                )
                result["screens"] = "done"
            elif status == DONE:
                write_text(screens_path, payload)
                log(
                    tr("  В screen preferences() ({0}) добавлен новый блок выбора "
                       "языка (кнопка «{1}»).").format(screens_name, name)
                )
                result["screens"] = "done"
            elif status == ALREADY:
                log(
                    tr("  В {0} уже есть выбор этого языка ({1}) — "
                       "шаг пропущен, файл не менялся.").format(screens_name, payload)
                )
                result["screens"] = "already"
            elif status == NO_SCREEN:
                log(
                    tr("  В {0} не найден screen preferences() — шаг "
                       "пропущен, файл не менялся. Добавьте блок выбора языка "
                       "в меню настроек вручную.").format(screens_name)
                )
            else:  # NO_ANCHOR
                log(
                    tr("  В screen preferences() ({0}) нет вообще ни одного vbox: — "
                       "не знаю, куда вставлять, шаг пропущен, файл не "
                       "менялся. Добавьте блок выбора языка вручную.").format(screens_name)
                )
        except Exception as e:
            log(tr("  ОШИБКА при правке {0}: {1}").format(screens_name, e))
            result["screens"] = "error"

    return result
