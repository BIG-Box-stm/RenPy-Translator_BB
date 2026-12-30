# -*- coding: utf-8 -*-
"""Apply prepared whole-string system translations to Ren'Py old/new entries."""

import ast
import json
import os
import re

from i18n import tr
import core
import editor_store
import project


CATALOG_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "data", "system_strings_en_ru.json",
)

# Only recognize a Ren'Py text tag that starts at the beginning of the whole
# string and has its matching closing tag at the very end. Format placeholders
# such as {} and [name] are deliberately not treated as tags.
_OUTER_TAG = re.compile(
    r"\A(?P<open>\{(?P<name>[A-Za-z_][A-Za-z0-9_-]*)(?:=[^{}]*)?\})"
    r"(?P<body>.*)(?P<close>\{/(?P=name)\})\Z",
    re.DOTALL,
)
_LEADING_COMMENT_TAG = re.compile(r"\A(?P<tag>\{#[^{}]*\})(?P<body>.+)\Z", re.DOTALL)


def _read_catalog(path=CATALOG_PATH):
    with open(path, "r", encoding="utf-8-sig") as stream:
        data = json.load(stream)
    if data.get("source") != "en" or data.get("target") != "ru":
        raise ValueError("unexpected source/target language")
    translations = data.get("translations")
    if not isinstance(translations, dict) or not all(
        isinstance(old, str) and isinstance(new, str)
        for old, new in translations.items()
    ):
        raise ValueError("invalid translations table")
    return translations


def _decode_quoted(quoted):
    try:
        value = ast.literal_eval(quoted)
        return value if isinstance(value, str) else quoted[1:-1]
    except (SyntaxError, ValueError):
        return quoted[1:-1]


def _unwrap_outer_tags(text):
    wrappers = []
    while True:
        comment_tag = _LEADING_COMMENT_TAG.match(text)
        if comment_tag:
            wrappers.append((comment_tag.group("tag"), ""))
            text = comment_tag.group("body")
            continue
        match = _OUTER_TAG.match(text)
        if not match:
            break
        wrappers.append((match.group("open"), match.group("close")))
        text = match.group("body")
    return text, wrappers


def _rewrap(text, wrappers):
    for opening, closing in reversed(wrappers):
        text = opening + text + closing
    return text


def apply_catalog(lang_dir, files, source_code, dest_code, *, overwrite=False, log=None):
    """Fill matching complete old/new strings from the prepared EN→RU catalog.

    Dialogue entries are never considered. Matching uses the whole original
    string; only balanced tags that wrap the entire string may be ignored.
    """
    if (str(source_code).lower(), str(dest_code).lower()) != ("en", "ru"):
        return {}

    try:
        translations = _read_catalog()
    except Exception as exc:
        if log:
            log(tr("Не удалось загрузить справочник системных переводов: {0}").format(exc))
        return {}

    protected_by_file = editor_store.load_protected(lang_dir)
    applied = {}
    for path in files:
        rel = editor_store.rel_of(lang_dir, path)
        try:
            lines = project.read_lines(path)
        except Exception:
            continue
        changed = False
        file_keys = set()
        protected = protected_by_file.get(rel, set())
        for entry in core.find_translatable(lines):
            if entry["type"] != "old_new":
                continue
            if not core._is_untranslated(entry, overwrite, protected):
                continue

            original = _decode_quoted(entry["orig_quoted"])
            visible, wrappers = _unwrap_outer_tags(original)
            translated = translations.get(visible)
            if translated is None:
                continue

            index = entry["new_line_idx"]
            if index < 0 or index >= len(lines):
                continue
            line = lines[index]
            body = core._strip_eol(line)
            ending = core.get_line_ending(line)
            match = core.RE_NEW.match(body)
            if not match:
                continue
            replacement = json.dumps(_rewrap(translated, wrappers), ensure_ascii=False)
            lines[index] = body[:match.start("str")] + replacement + body[match.end("str"):] + ending
            file_keys.add(entry["key"])
            changed = True

        if changed:
            try:
                project.write_lines(path, lines)
                applied[rel] = file_keys
            except Exception as exc:
                if log:
                    log(tr("Не удалось записать готовый системный перевод в {0}: {1}")
                        .format(rel, exc))

    count = sum(len(keys) for keys in applied.values())
    if count and log:
        log(tr("Готовые системные переводы применены: {0}.").format(count))
    return applied
