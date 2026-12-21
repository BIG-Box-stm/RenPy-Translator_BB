# -*- coding: utf-8 -*-
"""
Определение отображаемых имён персонажей по их коду (тому же, что стоит
перед репликой в .rpy, например "sm") — используется в двух местах:

1. Движком Translate Gemma — чтобы передавать модели настоящее имя
   персонажа (для контекста/пола говорящего) вместо короткого
   внутреннего кода, который разработчик игры мог придумать как угодно
   (см. scan_character_names()/resolve_speaker_name()).

2. Галочкой «Применить локализованные имена» в GUI — имена персонажей (и, где
   переопределён свой шрифт для имени, шрифт тоже) можно временно
   подменить в самих исходниках игры на переведённые и вернуть обратно
   в любой момент (см. update_character_names_file()/
   parse_names_file()/apply_character_names()).

Ren'Py обычно объявляет персонажей строкой вида:
    define sm = Character("Summer", color="#FFCC1F")
но НЕ всегда в одном и том же файле (часто game/script.rpy, но единого
стандарта нет). Поэтому вместо того чтобы полагаться на конкретное имя
файла, программа сканирует ВЕСЬ game/ (кроме game/tl — там уже переводы,
не объявления).

Что распознаётся: define/default/"$ x = ..." и простое присваивание в
init python; Character, ADVCharacter, NVLCharacter; имя в виде "Имя",
'Имя' и _("Имя") (с переводом через _()); вызов на нескольких строках и с
комментарием после закрывающей скобки.

Особые случаи при извлечении имени:
- "Character(None)" — имени нет (рассказчик/системный голос) — такой
  код никуда не попадает, переводить нечего.
- имя со вставкой переменной вида "[player_name]" — раскрыть в реальное
  значение нельзя (оно вычисляется во время игры). Для RULES движка
  Translate Gemma такое имя заменяется на литеральное "Player" (почти
  всегда это протагонист с именем, которое задаёт сам игрок); для файла
  переводимых имён (пункт 2 выше) такой персонаж пропускается целиком —
  подставлять в игру фиксированный текст вместо динамического имени
  нельзя.
- реплика без говорящего вообще (пустой "who", описания/литературные
  отступления) — для RULES получает "Narrator".
"""

from i18n import tr
import os
import re

# Начало определения персонажа. Сам вызов (до закрывающей скобки) разбирается
# отдельно (_find_call_end): он может занимать несколько строк и иметь
# комментарий после себя.
_RE_CHARACTER_START = re.compile(
    r'^[ \t]*(?:(?:define|default)[ \t]+(?:-?\d+[ \t]+)?|\$[ \t]*)?'
    r'(?P<ns>character\.)?(?P<code>\w+)[ \t]*=[ \t]*(?P<func>\w+)[ \t]*\(',
    re.MULTILINE,
)
# Первый позиционный аргумент: "Имя", 'Имя' либо _("Имя").
_RE_ARG_NAME = re.compile(
    r'^\s*(?P<wrap>_\(\s*)?(?P<q>["\'])(?P<name>(?:\\.|(?!(?P=q)).)*)(?P=q)(?(wrap)\s*\)|)'
)
# dynamic=True: «имя» — не текст, а ВЫРАЖЕНИЕ (обычно имя переменной, например
# Character('yourName', dynamic=True)), которое Ren'Py вычисляет при каждой
# реплике. Подставлять в него перевод нельзя (игра упадёт с ошибкой), а как
# метка говорящего оно — имя игрока, а не слово «yourName».
_RE_DYNAMIC = re.compile(r'\bdynamic\s*=\s*True\b')
_RE_WHO_FONT = re.compile(r'\bwho_font\s*=\s*(?P<q>["\'])(?P<font>(?:\\.|(?!(?P=q)).)*)(?P=q)')
_RE_WHAT_FONT = re.compile(r'\bwhat_font\s*=\s*(?P<q>["\'])(?P<font>(?:\\.|(?!(?P=q)).)*)(?P=q)')


def _skip_string(text, i):
    """text[i] — открывающая кавычка строки. Возвращает индекс сразу после
    закрывающей кавычки или None, если строка не закрыта."""
    q = text[i]
    n = len(text)
    if text.startswith(q * 3, i):
        j = i + 3
        while j < n:
            if text[j] == "\\":
                j += 2
                continue
            if text.startswith(q * 3, j):
                return j + 3
            j += 1
        return None
    j = i + 1
    while j < n:
        c = text[j]
        if c == "\\":
            j += 2
            continue
        if c == q:
            return j + 1
        if c == "\n":
            return None
        j += 1
    return None


def _find_call_end(text, open_idx):
    """text[open_idx] == "(". Индекс парной ")" с учётом вложенных скобок,
    строк и комментариев "#" — либо None, если вызов не закрыт."""
    depth = 0
    i = open_idx
    n = len(text)
    while i < n:
        c = text[i]
        if c in "\"'":
            i = _skip_string(text, i)
            if i is None:
                return None
            continue
        if c == "#":
            nl = text.find("\n", i)
            if nl == -1:
                return None
            i = nl
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                return i
            if depth < 0:
                return None
        i += 1
    return None


_CHARACTER_FUNCS = {"Character", "ADVCharacter", "NVLCharacter"}
# Свои «обёртки» игры вокруг Character: Speaker = Character, partial(...), class, def.
# Все выражения применяются к ОДНОЙ строке: многострочный шаблон здесь уже приводил
# к зависанию на больших играх (катастрофический перебор вариантов).
_RE_ALIAS = re.compile(
    r'^[ \t]*(?:(?:define[ \t]+|\$[ \t]*)?(?P<a>\w+)[ \t]*=[ \t]*'
    r'(?:(?:renpy\.partial|renpy\.curry|(?:functools\.)?partial)[ \t]*\([ \t]*(?:ADV|NVL)?Character\b'
    r'|(?:ADV|NVL)?Character[ \t]*(?:#.*)?$)'
    r'|class[ \t]+(?P<c>\w+)[ \t]*\([^)]*Character\b)')
_RE_DEF = re.compile(r'^([ \t]*)def[ \t]+(\w+)[ \t]*\(')
_RE_RETURN_CHARACTER = re.compile(r'^[ \t]+return[ \t]+(?:ADV|NVL)?Character[ \t]*\(')


def _aliases_in(text):
    names = set()
    func = None   # (отступ, имя) функции, внутри которой идём
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if func and len(line) - len(line.lstrip()) <= func[0]:
            func = None
        d = _RE_DEF.match(line)
        if d:
            func = (len(d.group(1)), d.group(2))
        elif func and _RE_RETURN_CHARACTER.match(line):
            names.add(func[1])
        else:
            m = _RE_ALIAS.match(line)
            if m:
                names.add(m.group("a") or m.group("c"))
    return names


def find_aliases(game_dir):
    names = set()
    for path in _iter_source_rpy_files(game_dir):
        try:
            with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
                names |= _aliases_in(f.read())
        except Exception:
            continue
    return names


def _parse_character_defs(text, aliases=()):
    """Все определения персонажей с ЗАДАННЫМ строкой именем в тексте файла.
    Элемент: code, name (как в файле, внутри кавычек), quote (какими кавычками
    записано имя), wrapped (имя обёрнуто в _()), name_span (начало, конец имени
    в text), who_font (внутри кавычек или None), font_span, line (номер строки,
    с 1). Character(None), имя не строкой (переменная, kind=...) и пустое имя
    пропускаются."""
    result = []
    for m in _RE_CHARACTER_START.finditer(text):
        # Всё, что объявлено в пространстве имён character., — персонаж.
        if not (m.group("ns") or m.group("func") in _CHARACTER_FUNCS or m.group("func") in aliases):
            continue
        open_idx = m.end() - 1
        close_idx = _find_call_end(text, open_idx)
        if close_idx is None:
            continue
        base = open_idx + 1
        args = text[base:close_idx]
        nm = _RE_ARG_NAME.match(args)
        if not nm or not nm.group("name"):
            continue
        rest = args[nm.end():].lstrip()
        if rest and rest[0] not in ",#":
            continue                      # например "A" + "B" — не просто строка
        fm = _RE_WHO_FONT.search(args, nm.end())
        wfm = _RE_WHAT_FONT.search(args, nm.end())
        result.append({
            "dynamic": bool(_RE_DYNAMIC.search(args, nm.end())),
            "code": m.group("code"),
            "name": nm.group("name"),
            "quote": nm.group("q"),
            "wrapped": bool(nm.group("wrap")),
            "name_span": (base + nm.start("name"), base + nm.end("name")),
            "who_font": fm.group("font") if fm else None,
            "font_span": (base + fm.start("font"), base + fm.end("font")) if fm else None,
            "what_font": wfm.group("font") if wfm else None,
            "what_font_span": (base + wfm.start("font"), base + wfm.end("font")) if wfm else None,
            "line": text.count("\n", 0, m.start()) + 1,
        })
    return result


def _plain_name(name):
    """Имя как обычный текст: снимает экранирование кавычек (D\\'Arcy -> D'Arcy)."""
    return re.sub(r'\\(["\'])', r'\1', name)


def _convert_quote(inner, from_q, to_q):
    """Переписывает содержимое строки, записанной кавычками from_q, под кавычки
    to_q (экранирует/снимает экранирование кавычек)."""
    if from_q == to_q:
        return inner
    plain = inner.replace("\\" + from_q, from_q)
    return re.sub(r'(?<!\\)' + re.escape(to_q), lambda m: "\\" + to_q, plain)


PLAYER_PLACEHOLDER = "Player"
# Имена-заглушки, которыми разработчики часто подписывают реплики главного героя
# (его настоящее имя вводит игрок): такой персонаж — «игрок», как и имя со
# вставкой "[...]". Переводчику вместо заглушки уходит нейтральная метка с
# полом игрока, иначе заглушка ("Your name", "Name") переводилась бы и попадала
# в перевод вместо метки пола.
PLAYER_LIKE_NAMES = {
    "you", "your name", "name", "player", "protagonist", "main character",
    "mc", "me", "yourself", "hero", "heroine", "pov",
}
NARRATOR_PLACEHOLDER = "Narrator"


def _iter_source_rpy_files(game_dir):
    for root, dirs, files in os.walk(game_dir):
        # game/tl — это уже переводы, не объявления персонажей.
        dirs[:] = [d for d in dirs if d.lower() != "tl"]
        for name in files:
            if name.lower().endswith(".rpy"):
                yield os.path.join(root, name)


def scan_character_names(game_dir):
    """Сканирует все *.rpy в game_dir (кроме game/tl) на определения
    персонажей вида 'define код = Character("Имя", ...)' (в том числе
    _("Имя"), NVLCharacter, вызов на нескольких строках). Возвращает
    dict {код: имя}. Первое найденное определение кода побеждает (если
    он почему-то объявлен в нескольких местах)."""
    result = {}
    aliases = find_aliases(game_dir)
    for path in _iter_source_rpy_files(game_dir):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except Exception:
            continue
        for d in _parse_character_defs(text, aliases):
            name = _plain_name(d["name"])
            if d["dynamic"] or "[" in name:
                name = PLAYER_PLACEHOLDER
            result.setdefault(d["code"], name)
    return result


def resolve_speaker_name(who, names):
    """who — как его возвращает core.find_translatable() (пустая строка,
    один код, несколько токенов через пробел — код плюс атрибуты спрайта
    вида "k happy -glasses", либо целая строка в кавычках для
    динамического имени). names — словарь из scan_character_names().
    Возвращает имя для поля RULES запроса к Translate Gemma."""
    who = (who or "").strip()
    if not who:
        return NARRATOR_PLACEHOLDER
    if who[0] in "\"'":
        # Динамическое имя — это уже сама строка-говорящий, буквально;
        # снимаем внешние кавычки и возвращаем как есть.
        literal = who[1:-1] if len(who) >= 2 and who[-1] == who[0] else who
        return PLAYER_PLACEHOLDER if literal.strip().lower() in PLAYER_LIKE_NAMES else literal
    code = who.split()[0]
    if code not in names:
        return code
    name = names[code]
    # Герой, подписанный заглушкой («You», «Your name»...), — это игрок, как и в
    # speaker_label_for_gender(): иначе Translate Gemma получила бы «You» вместо
    # «Player» и выбирала бы род по слову «You».
    return PLAYER_PLACEHOLDER if name.strip().lower() in PLAYER_LIKE_NAMES else name


# ---------------------------------------------------------------------------
# Часть 2: файл переводимых имён персонажей + подмена имени/шрифта в самих
# исходниках игры (чек-бокс «Переводить имена» в GUI).
# ---------------------------------------------------------------------------

NAMES_FILENAME = "_character_names.txt"
# Более ранняя версия программы использовала именно это имя (с .rpy) —
# см. migrate_legacy_names_file() ниже про то, почему это было ошибкой и
# как для уже существующих проектов сохраняются уже накопленные переводы.
LEGACY_NAMES_FILENAME = "_character_names.rpy"


def migrate_legacy_names_file(lang_dir, log=None):
    """Более ранняя версия программы клала файл имён прямо как
    "_character_names.rpy" внутрь game/tl/<язык>/ — но выяснилось, что
    Ren'Py парсит ЛЮБОЙ файл с расширением .rpy внутри game/ как часть
    сценария игры (даже в папке tl), а служебная строка "who_font=..."
    внутри него — не валидный синтаксис Ren'Py, поэтому игра падала с
    "Parsing the script failed.". Расширение поменяли на .txt — такие
    файлы Ren'Py вообще не трогает. У уже существующих проектов старый
    .rpy-файл мог быть частично переведён, поэтому вместо того чтобы
    просто начинать заново, эта функция один раз переносит его
    содержимое на новое имя (и тем самым убирает из game/tl/ — исправляя
    и сам краш игры). Возвращает True, если перенос произошёл."""
    log = log or (lambda msg: None)
    legacy_path = os.path.join(lang_dir, LEGACY_NAMES_FILENAME)
    new_path = os.path.join(lang_dir, NAMES_FILENAME)
    if not os.path.isfile(legacy_path):
        return False
    if os.path.isfile(new_path):
        # Оба файла почему-то есть — не угадываем, какой актуален,
        # просто предупреждаем и ничего не трогаем.
        log(
            tr("  Внимание: найдены оба файла имён — старый {0} и новый "
            "{1}. Оставляю как есть, разберитесь вручную, какой "
            "актуален (скорее всего можно удалить старый {0}).")
            .format(LEGACY_NAMES_FILENAME, NAMES_FILENAME)
        )
        return False
    try:
        os.rename(legacy_path, new_path)
    except Exception as e:
        log(tr("  ОШИБКА переноса {0} -> {1}: {2}").format(LEGACY_NAMES_FILENAME, NAMES_FILENAME, e))
        return False
    log(
        tr("  Старый {0} (Ren'Py пытался парсить его как часть сценария и "
        "падал с ошибкой \"Parsing the script failed.\") перенесён в "
        "{1} — уже переведённые имена сохранены, файла с расширением "
        ".rpy в tl/ больше нет.").format(LEGACY_NAMES_FILENAME, NAMES_FILENAME)
    )
    return True

# Заголовок одной записи в файле имён: "# путь/к/файлу.rpy:18  code=Hippo".
# Номер строки — только подсказка для человека, при подмене программа
# заново ищет определение персонажа по коду (см. _patch_character_line),
# а не доверяет слепо сохранённому номеру строки (файл-источник мог
# измениться между извлечением и применением).
_RE_NAME_ENTRY_HEADER = re.compile(
    r'^#\s*(?P<file>\S+):(?P<line>\d+)\s+code=(?P<code>\w+)\s*$'
)
_RE_NAME_OLD = re.compile(r'^\s*old\s+"((?:\\.|[^"\\])*)"\s*$')
_RE_NAME_NEW = re.compile(r'^\s*new\s+"((?:\\.|[^"\\])*)"\s*$')
_RE_NAME_WHO_FONT_LINE = re.compile(r'^\s*who_font=(.+?)\s*$')
_RE_NAME_WHAT_FONT_LINE = re.compile(r'^\s*what_font=(.+?)\s*$')


def _scan_character_definitions(game_dir):
    """Как scan_character_names(), но для каждого персонажа возвращает
    полную запись: код, оригинальное имя (в виде, пригодном для строки в двойных
    кавычках), свой шрифт имени (who_font, если задан — иначе None), файл,
    номер строки и признак wrapped (имя записано как _("...")). Пропускает
    Character(None) и имена со вставкой переменной ("[...]") — там нечего
    подставлять в игру вместо фиксированного текста."""
    result = []
    aliases = find_aliases(game_dir)
    for path in _iter_source_rpy_files(game_dir):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except Exception:
            continue
        rel = os.path.relpath(path, game_dir).replace(os.sep, "/")
        for d in _parse_character_defs(text, aliases):
            if d["dynamic"] or "[" in d["name"]:
                continue  # динамическое имя — фиксированного текста для подмены нет
            result.append({
                "code": d["code"],
                "name": _convert_quote(d["name"], d["quote"], '"'),
                "who_font": d["who_font"],
                "what_font": d["what_font"],
                "file": rel,
                "line": d["line"],
                "wrapped": d["wrapped"],
            })
    return result


def dynamic_codes(game_dir):
    """Коды персонажей с dynamic=True (имя — выражение, а не текст)."""
    codes = set()
    aliases = find_aliases(game_dir)
    for path in _iter_source_rpy_files(game_dir):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except Exception:
            continue
        for d in _parse_character_defs(text, aliases):
            if d["dynamic"]:
                codes.add(d["code"])
    return codes


def _drop_entries(names_path, codes):
    """Удаляет из файла имён записи с указанными кодами. Возвращает список
    удалённых кодов."""
    if not codes or not os.path.isfile(names_path):
        return []
    with open(names_path, "r", encoding="utf-8", newline="") as f:
        lines = f.read().split("\n")
    out, removed, skipping = [], [], False
    for line in lines:
        m = _RE_NAME_ENTRY_HEADER.match(line.rstrip("\r"))
        if m:
            skipping = m.group("code") in codes
            if skipping:
                removed.append(m.group("code"))
        elif skipping and not line.strip():
            skipping = False
            continue                      # пустая строка-разделитель удаляемой записи
        if not skipping:
            out.append(line)
    if removed:
        with open(names_path, "w", encoding="utf-8", newline="") as f:
            f.write("\n".join(out))
    return removed


_RE_STRING_ORIGIN = re.compile(r'^\s*#\s*(?:game/)?(.+?\.rpym?):(\d+)\s*$')


def keep_names_original(game_dir, lang_dir, names_path, log=None):
    """Имя вида _("Aaron") Ren'Py кладёт ещё и в обычные строки old/new — тогда оно
    переводилось бы всегда. Такие строки оставляются равными оригиналу («перевод не
    требуется»), а имя меняется только галочкой. Уже сделанный перевод переносится
    в файл имён."""
    import editor_store   # отложенно: editor_store сам импортирует этот модуль
    log = log or (lambda msg: None)
    wrapped = {(d["file"], d["line"]): d["code"]
               for d in _scan_character_definitions(game_dir) if d["wrapped"]}
    if not wrapped or not os.path.isdir(lang_dir):
        return
    known = editor_store.load_skip(lang_dir)
    items, carried = {}, {}
    for root, _dirs, files in os.walk(lang_dir):
        for filename in files:
            if not filename.lower().endswith(".rpy"):
                continue
            path = os.path.join(root, filename)
            rel = editor_store.rel_of(lang_dir, path)
            with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
                lines = f.read().split("\n")
            code = None
            for i, line in enumerate(lines):
                origin = _RE_STRING_ORIGIN.match(line)
                if origin:
                    code = wrapped.get((origin.group(1), int(origin.group(2))))
                    continue
                old = _RE_NAME_OLD.match(line.rstrip("\r"))
                if old and code and i + 1 < len(lines):
                    new = _RE_NAME_NEW.match(lines[i + 1].rstrip("\r"))
                    key = "s:" + old.group(1)
                    if new and key not in known.get(rel, ()):
                        items.setdefault(rel, set()).add(key)
                        if new.group(1) and new.group(1) != old.group(1):
                            carried[code] = new.group(1)
    if carried and os.path.isfile(names_path):
        with open(names_path, "r", encoding="utf-8", newline="") as f:
            lines = f.read().split("\n")
        code = old = None
        for i, line in enumerate(lines):
            header = _RE_NAME_ENTRY_HEADER.match(line.rstrip("\r"))
            if header:
                code = header.group("code")
            m_old = _RE_NAME_OLD.match(line.rstrip("\r"))
            if m_old:
                old = m_old.group(1)
            m_new = _RE_NAME_NEW.match(line.rstrip("\r"))
            if m_new and code in carried and m_new.group(1) == old:
                lines[i] = 'new "{0}"'.format(carried[code]) + ("\r" if line.endswith("\r") else "")
        with open(names_path, "w", encoding="utf-8", newline="") as f:
            f.write("\n".join(lines))
    if items:
        count = editor_store.mark_skip(lang_dir, items, log=log)
        log(tr("Имена персонажей убраны из обычных строк перевода: {0} (ими управляет галочка).")
            .format(count))


def update_character_names_file(game_dir, names_path, log=None):
    added = _update_names(game_dir, names_path, log=log)
    update_character_font_metadata(game_dir, names_path, log=log)
    keep_names_original(game_dir, os.path.dirname(names_path), names_path, log=log)
    return added


def update_character_font_metadata(game_dir, names_path, log=None):
    """Дополняет старый файл имён исходными what_font для уже существующих
    записей. Переводы old/new и остальные метаданные не меняются. Вызывается
    также перед применением галочки, чтобы старые проекты могли восстановить
    оригинальные шрифты реплик после отключения локализации.

    Возвращает количество добавленных строк what_font=.
    """
    log = log or (lambda msg: None)
    if not os.path.isfile(names_path):
        return 0

    definitions = {}
    for d in _scan_character_definitions(game_dir):
        definitions.setdefault(d["code"], d)
    if not definitions:
        return 0

    with open(names_path, "r", encoding="utf-8", newline="") as f:
        lines = f.read().splitlines(keepends=True)

    newline = "\r\n" if any(line.endswith("\r\n") for line in lines) else "\n"
    out = []
    added = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        header = _RE_NAME_ENTRY_HEADER.match(line.rstrip("\r\n"))
        if not header:
            i += 1
            continue

        code = header.group("code")
        j = i + 1
        block = []
        while j < len(lines) and lines[j].strip():
            block.append(lines[j])
            j += 1

        has_what_font = any(
            _RE_NAME_WHAT_FONT_LINE.match(item.rstrip("\r\n"))
            for item in block
        )
        definition = definitions.get(code)
        if not has_what_font and definition and definition.get("what_font"):
            if block and not block[-1].endswith(("\n", "\r")):
                block[-1] += newline
            block.append("what_font={0}{1}".format(definition["what_font"], newline))
            added += 1

        out.extend(block)
        i = j

    if added:
        with open(names_path, "w", encoding="utf-8", newline="") as f:
            f.write("".join(out))
        log(tr("В файл имён добавлены исходные шрифты реплик (what_font): {0}.").format(added))
    return added


def _update_names(game_dir, names_path, log=None):
    """Сканирует game_dir на определения персонажей и ДОПИСЫВАЕТ в
    names_path только те коды, которых там ещё нет — уже существующие
    записи не трогает вообще, даже если сейчас в исходниках лежит уже
    ПОДМЕНЁННОЕ имя/шрифт (после применения чек-бокса): иначе "old" в
    файле перестал бы быть настоящим оригиналом. Возвращает число
    добавленных новых персонажей."""
    log = log or (lambda msg: None)
    # Записи персонажей с dynamic=True, попавшие в файл прежними версиями
    # программы, удаляются: подмена такого «имени» ломает игру.
    removed = _drop_entries(names_path, dynamic_codes(game_dir))
    if removed:
        log(tr("Из файла имён удалены персонажи с динамическим именем (dynamic=True): {0}.")
            .format(", ".join(removed)))
    existing = parse_names_file(names_path)
    known_codes = {e["code"] for e in existing}

    found = _scan_character_definitions(game_dir)
    # Один код — одна запись (первое определение, как и при подмене).
    new_entries = []
    seen = set(known_codes)
    for d in found:
        if d["code"] in seen:
            continue
        seen.add(d["code"])
        new_entries.append(d)
    if not new_entries:
        log(tr("Новых персонажей не найдено — файл имён не изменился."))
        return 0

    chunk = []
    if existing:
        chunk.append("")
    for d in new_entries:
        chunk.append("# {0}:{1}  code={2}".format(d["file"], d["line"], d["code"]))
        chunk.append('old "{0}"'.format(d["name"]))
        chunk.append('new "{0}"'.format(d["name"]))
        if d["who_font"]:
            chunk.append("who_font={0}".format(d["who_font"]))
        if d["what_font"]:
            chunk.append("what_font={0}".format(d["what_font"]))
        chunk.append("")

    os.makedirs(os.path.dirname(names_path), exist_ok=True)
    mode = "a" if os.path.isfile(names_path) else "w"
    with open(names_path, mode, encoding="utf-8") as f:
        f.write("\n".join(chunk).rstrip("\n") + "\n")

    log(tr("Добавлено новых персонажей в файл имён: {0}.").format(len(new_entries)))
    return len(new_entries)


def parse_names_file(names_path):
    """Читает файл переводимых имён (NAMES_FILENAME). Возвращает список
    dict {code, file, line, old, new, who_font (или None)} в порядке
    появления в файле. Пустой список, если файла ещё нет."""
    if not os.path.isfile(names_path):
        return []
    with open(names_path, "r", encoding="utf-8") as f:
        lines = [l.rstrip("\n") for l in f]

    entries = []
    i = 0
    n = len(lines)
    while i < n:
        m = _RE_NAME_ENTRY_HEADER.match(lines[i])
        if not m:
            i += 1
            continue
        code, file_rel, line_no = m.group("code"), m.group("file"), int(m.group("line"))
        old = new = who_font = what_font = None
        j = i + 1
        while j < n and lines[j].strip():
            mo = _RE_NAME_OLD.match(lines[j])
            mn = _RE_NAME_NEW.match(lines[j])
            mf = _RE_NAME_WHO_FONT_LINE.match(lines[j])
            mwf = _RE_NAME_WHAT_FONT_LINE.match(lines[j])
            if mo:
                old = mo.group(1)
            elif mn:
                new = mn.group(1)
            elif mf:
                who_font = mf.group(1)
            elif mwf:
                what_font = mwf.group(1)
            j += 1
        if old is not None:
            entries.append({
                "code": code, "file": file_rel, "line": line_no,
                "old": old, "new": new if new is not None else old,
                "who_font": who_font,
                "what_font": what_font,
            })
        i = j
    return entries


def _patch_character_line(path, code, new_name, new_who_font, new_what_font, log, aliases=()):
    """Заново находит определение персонажа по коду (не по сохранённому номеру
    строки — файл мог измениться) и подменяет в нём имя (первый строковый
    аргумент, в том числе внутри _("...")) и, если new_who_font не None,
    значение who_font=. new_name — в виде строки в двойных кавычках (как в файле
    имён). Вызов может занимать несколько строк. Возвращает True, если файл
    действительно изменился."""
    try:
        with open(path, "r", encoding="utf-8", newline="") as f:
            text = f.read()
    except Exception as e:
        log(tr("  ОШИБКА чтения {0}: {1}").format(path, e))
        return False

    found = None
    for d in _parse_character_defs(text, aliases):
        if d["code"] == code:
            found = d
            break
    if found is None:
        log(tr("  {0}: определение персонажа {1!r} не найдено — пропускаю.").format(path, code))
        return False

    edits = [(found["name_span"][0], found["name_span"][1],
              _convert_quote(new_name, '"', found["quote"]))]
    if new_who_font is not None and found["font_span"]:
        edits.append((found["font_span"][0], found["font_span"][1], new_who_font))
    if new_what_font is not None and found["what_font_span"]:
        edits.append((found["what_font_span"][0], found["what_font_span"][1], new_what_font))

    new_text = text
    for start, end, value in sorted(edits, reverse=True):
        new_text = new_text[:start] + value + new_text[end:]
    if new_text == text:
        return False

    try:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(new_text)
    except Exception as e:
        log(tr("  ОШИБКА записи {0}: {1}").format(path, e))
        return False
    # Рядом с .rpy почти наверняка лежит скомпилированный .rpyc, оставшийся от
    # предыдущего запуска игры (или сохранённый вместе с .rpy при раскомпиляции).
    # Ren'Py обычно сам замечает, что .rpy новее, и перекомпилирует — но на
    # некоторых системах/сборках этого не происходит надёжно, и тогда игра
    # продолжает показывать СТАРЫЙ вариант строки. Удаляем устаревший .rpyc
    # явно, чтобы Ren'Py гарантированно пересобрал его из свежего .rpy.
    rpyc_path = path[:-4] + ".rpyc" if path.lower().endswith(".rpy") else None
    if rpyc_path and os.path.isfile(rpyc_path):
        try:
            os.remove(rpyc_path)
        except Exception as e:
            log(tr("  ОШИБКА удаления устаревшего {0}: {1}").format(rpyc_path, e))
    return True


def apply_character_names(game_dir, entries, use_translated, light_font_rel=None, log=None, regular_font_rel=None):
    """Применяет (use_translated=True) или откатывает (False) подмену
    имён персонажей и, где был задан свой шрифт (who_font), — шрифта
    для этого конкретного имени. entries — результат parse_names_file().

    Имя подменяется, только если оно уже переведено (new != old) — не
    переведённые персонажи получают запись в журнал ("не переведено") и
    остаются с оригинальным именем. ШРИФТ при этом меняется на общий
    запасной (light_font_rel) ВСЕГДА, когда у персонажа задан свой
    who_font и use_translated=True — даже если само имя ещё не
    переведено: иначе часть имён в игре будет уже в новом шрифте, а
    часть — всё ещё в старом декоративном, что выглядит разнобоем.

    Журнал НЕ перечисляет каждого успешно применённого персонажа (при
    полусотне имён это превращалось в стену текста) — только тех, чьё
    имя ещё не переведено, и настоящие ошибки. Итоговую сводку по
    числам вызывающий код может собрать сам из возвращаемого словаря.

    Возвращает {'changed': число персонажей, у которых реально
    изменилась строка в игре, 'untranslated': число персонажей, чьё имя
    ещё не переведено (шрифт у них при этом мог быть заменён)}."""
    log = log or (lambda msg: None)
    stats = {"changed": 0, "untranslated": 0}
    warned_no_light_font = False
    warned_no_regular_font = False
    skip_codes = dynamic_codes(game_dir)
    aliases = find_aliases(game_dir)
    skipped = [e["code"] for e in entries if e["code"] in skip_codes]
    if skipped:
        log(tr("Динамические имена (dynamic=True) не подменяются: {0}.").format(", ".join(skipped)))
        # При откате (use_translated=False) значение возвращается в исходное, чтобы
        # исправить файлы, испорченные прежними версиями программы.

    for e in entries:
        code = e["code"]
        if code in skip_codes and use_translated:
            continue
        is_translated = bool(e["new"]) and e["new"] != e["old"]

        if use_translated:
            target_name = e["new"] if is_translated else e["old"]
        else:
            target_name = e["old"]

        target_who_font = None
        if e["who_font"]:
            if use_translated:
                if light_font_rel:
                    target_who_font = light_font_rel
                elif not warned_no_light_font:
                    log(
                        tr("Запасной шрифт (*-Light.ttf/.otf) не найден в "
                        "папке fonts — шрифты персонажей со своим who_font "
                        "не меняются (текст имени может отображаться "
                        "некорректно).")
                    )
                    warned_no_light_font = True
            else:
                target_who_font = e["who_font"]

        target_what_font = None
        if e.get("what_font"):
            if use_translated:
                if regular_font_rel:
                    target_what_font = regular_font_rel
                elif not warned_no_regular_font:
                    log(
                        tr("Шрифт *-Regular.ttf/.otf не найден в папке fonts — "
                           "индивидуальные шрифты реплик персонажей (what_font) "
                           "не будут заменены.")
                    )
                    warned_no_regular_font = True
            else:
                target_what_font = e["what_font"]

        if use_translated and not is_translated:
            stats["untranslated"] += 1
            log(
                tr("Имя {0!r} не переведено — переведите его в {1} и "
                "включите галочку заново.").format(e["old"], NAMES_FILENAME)
            )

        path = os.path.join(game_dir, *e["file"].split("/"))
        if _patch_character_line(path, code, target_name, target_who_font, target_what_font, log, aliases):
            stats["changed"] += 1

    return stats


def speaker_label_for_gender(who, names, player_gender="male"):
    """Подпись говорящего для режима «Согласование по роду» (Gemma 4):
    настоящее имя персонажа ("Aelira"), "Player (male)" для игрока
    (динамическое имя из [..]) и None — когда имени нет (рассказчик,
    либо код персонажа не найден среди define ... = Character(...)):
    такая реплика уходит без имени, как строки old/new."""
    who = (who or "").strip()
    if not who:
        return None
    if who[0] in "\"'":
        name = who[1:-1] if len(who) >= 2 and who[-1] == who[0] else who
        return name or None
    code = who.split()[0]
    if code not in names:
        return None
    name = names[code]
    if name == PLAYER_PLACEHOLDER or name.strip().lower() in PLAYER_LIKE_NAMES:
        return "{0} ({1})".format(PLAYER_PLACEHOLDER, player_gender)
    return name

