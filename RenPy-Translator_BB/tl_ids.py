# -*- coding: utf-8 -*-
"""Исправление идентификаторов блоков translate под версию Ren'Py ИГРЫ.

Начиная с Ren'Py 8.5.1 идентификатор считается только по самой реплике, а раньше
(в том числе 7.x) — по всем строкам блока, включая voice / nvl clear. Если файлы
перевода созданы SDK новее игры, такие реплики остаются непереведёнными.
Идентификатор пересчитывается по строкам-комментариям блока; переводить заново
ничего не нужно.
"""
from i18n import tr
import hashlib
import os
import re

import editor_store
import game_patcher
import renpy_sdk

SAY_ONLY_SINCE = (8, 5, 1)
_RE_HEADER = re.compile(r'^translate\s+\S+\s+(?!strings\b|python\b|style\b)([^\s:]+)\s*:\s*$')
_RE_LOCATION = re.compile(r'^#\s*(.+\.rpym?):(\d+)\s*$')
_RE_PREFIX = re.compile(r'^(voice\s|nvl\s+clear\b)')
_RE_ID = re.compile(r'^(?:(.*)_)?([0-9a-f]{8})(?:_\d+)?$')


def digest(statements):
    return hashlib.md5("".join(s + "\r\n" for s in statements).encode("utf-8")).hexdigest()[:8]


def _parse(lines):
    location, i = None, 0
    while i < len(lines):
        text = lines[i].rstrip("\r\n").lstrip("\ufeff")
        m = _RE_LOCATION.match(text)
        if m:
            location = (m.group(1), int(m.group(2)))
        h = _RE_HEADER.match(text)
        if not h:
            i += 1
            continue
        end = i + 1
        while end < len(lines) and (not lines[end].strip() or lines[end][0] in " \t"):
            end += 1
        comments, code = [], []
        for k in range(i + 1, end):
            s = lines[k].strip()
            if not s:
                continue
            if s.startswith("#"):
                if not code:
                    comments.append(s[1:].strip())
            else:
                code.append((k, s))
        yield {"id": h.group(1), "header": i, "end": end, "location": location,
               "comments": comments, "code": code}
        location, i = None, end


def fix_ids(project_dir, game_dir, lang, log=None):
    """Возвращает число исправленных блоков. Повторный запуск ничего не меняет."""
    log = log or (lambda msg: None)
    version, _source = renpy_sdk.detect_game_version(project_dir)
    lang_dir = os.path.join(game_dir, "tl", lang)
    if not os.path.isdir(lang_dir):
        return 0
    if not version:
        log(tr("Версия Ren'Py игры не определена — идентификаторы строк не проверяются."))
        return 0
    say_only = tuple(version) >= SAY_ONLY_SINCE

    files, blocks = {}, []
    for root, _dirs, names in os.walk(lang_dir):
        for name in sorted(names):
            if not name.lower().endswith(".rpy"):
                continue
            path = os.path.join(root, name)
            try:
                lines = game_patcher.read_text(path).splitlines(keepends=True)
            except (OSError, UnicodeDecodeError):
                continue
            files[path] = lines
            for b in _parse(lines):
                b["path"] = path
                blocks.append(b)

    used, auto = set(), []
    for b in blocks:
        c = b["comments"]
        m = _RE_ID.match(b["id"])
        if (m and c and '"' in c[-1] and all(_RE_PREFIX.match(s) for s in c[:-1])
                and m.group(2) in (digest(c), digest(c[-1:]))):
            h = digest(c[-1:] if say_only else c)
            b["base"] = (m.group(1) + "_" if m.group(1) else "") + h
            b["translated"] = [s for _k, s in b["code"]] != c
            auto.append(b)
        else:
            used.add(b["id"])

    # SDK другой версии при повторной генерации дописывает вторую, пустую копию блока.
    auto.sort(key=lambda b: (b["location"] or ("", 0), not b["translated"],
                             not b["id"].startswith(b["base"])))
    seen, keep, drop = set(), [], []
    for b in auto:
        key = (b["location"], tuple(b["comments"]))
        if b["location"] and key in seen and not b["translated"]:
            drop.append(b)
            continue
        seen.add(key)
        keep.append(b)

    for b in keep:
        new, n = b["base"], 0
        while new in used:
            n += 1
            new = "{0}_{1}".format(b["base"], n)
        used.add(new)
        b["new"] = new

    edits = {}
    for b in keep:
        lines = files[b["path"]]
        changes = []
        if b["new"] != b["id"]:
            h = b["header"]
            changes.append((h, h + 1, [lines[h].replace(b["id"] + ":", b["new"] + ":", 1)]))
        # Если строку voice удалили из кода блока вручную, возвращаем её из комментария.
        prefix = b["comments"][:-1]
        if prefix and len(b["code"]) == 1:
            k = b["code"][0][0]
            indent = lines[k][:len(lines[k]) - len(lines[k].lstrip())]
            nl = game_patcher.detect_newline(lines[k])
            changes.append((k, k, [indent + s + nl for s in prefix]))
        if changes:
            edits.setdefault(b["path"], []).extend(changes)
    for b in drop:
        start = b["header"]
        if start and _RE_LOCATION.match(files[b["path"]][start - 1].strip()):
            start -= 1
        edits.setdefault(b["path"], []).append((start, b["end"], []))
    if not edits:
        return 0

    if game_patcher.backup_files(game_patcher.project_root_of(game_dir), list(edits), log=log) is None:
        return 0
    for path, changes in edits.items():
        lines = files[path]
        for start, end, new in sorted(changes, key=lambda c: (c[0], c[1]), reverse=True):
            lines[start:end] = new
        game_patcher.write_text(path, "".join(lines))

    _migrate_editor_keys(lang_dir, [b for b in keep if b["new"] != b["id"]])
    changed = sum(1 for b in keep if b["new"] != b["id"])
    log(tr("Идентификаторы строк приведены к версии Ren'Py игры ({0}): исправлено блоков — {1}, "
           "удалено пустых дублей — {2}.").format(".".join(map(str, version)), changed, len(drop)))
    return changed


def _migrate_editor_keys(lang_dir, renamed):
    """Переносит пометки «Редактора переводов» на новые идентификаторы."""
    if not os.path.isfile(os.path.join(lang_dir, editor_store.MANUAL_FILENAME)):
        return
    mapping = {(editor_store.rel_of(lang_dir, b["path"]), b["id"]): b["new"] for b in renamed}

    def conv(rel, key):
        if key.startswith("d:") and "#" in key:
            block, num = key[2:].rsplit("#", 1)
            if (rel, block) in mapping:
                return "d:{0}#{1}".format(mapping[(rel, block)], num)
        return key

    manual, skip = editor_store._read_raw(lang_dir)
    editor_store._write_raw(lang_dir, *[
        {rel: {conv(rel, k) for k in keys} for rel, keys in section.items()}
        for section in (manual, skip)])
