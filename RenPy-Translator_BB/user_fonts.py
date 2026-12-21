# -*- coding: utf-8 -*-
"""Список шрифтов для выбора: из папки game/fonts программы и установленные в Windows.

Значение списка: {начертание: (путь, номер_начертания_в_ttc_или_None)}.
"""
import os
import re
import struct

DEFAULT_NAME = "4_LXGWWenKaiTC"
_EXT = (".ttf", ".otf", ".ttc")
_RE_STYLE = re.compile(r'^(.*?)[-_ ](regular|bold|light)$', re.IGNORECASE)
# Символы, без которых шрифт комплекта для языка не предлагается.
_SAMPLES = {"ru": "Ая", "uk": "Їє", "ja": "あア日", "zh": "的这们", "ko": "한글",
            "hi": "हिन", "ar": "عرب"}
_PREFERRED = {"ko": ("Korean-NotoSans", "Malgun Gothic"),
              "hi": ("Hindi-NotoSans", "Nirmala UI", "Mangal"),
              "ar": ("Arabic-NotoSans", "Segoe UI", "Arial", "Tahoma")}
_cache = {}


def system_dirs():
    local = os.environ.get("LOCALAPPDATA", "")
    windir = os.environ.get("WINDIR", "")
    return ([os.path.join(local, "Microsoft", "Windows", "Fonts")] if local else []) + \
           ([os.path.join(windir, "Fonts")] if windir else [])


def _tables(f, offset):
    f.seek(offset)
    count = struct.unpack(">4xH6x", f.read(12))[0]
    result = {}
    for _ in range(count):
        tag, _sum, start, size = struct.unpack(">4sIII", f.read(16))
        result[tag] = (start, size)
    return result


def _faces(f):
    if f.read(4) != b"ttcf":
        return [(None, 0)]
    count = struct.unpack(">4xI", f.read(8))[0]
    return list(enumerate(struct.unpack(">%dI" % count, f.read(4 * count))))


def _names(f, offset):
    """(семейство, начертание) из таблицы name, по возможности английские."""
    start, size = _tables(f, offset)[b"name"]
    f.seek(start)
    data = f.read(size)
    count, strings = struct.unpack(">2xHH", data[:6])
    best = {}
    for i in range(count):
        pid, _enc, lang, nid, length, pos = struct.unpack(">6H", data[6 + 12 * i:18 + 12 * i])
        if nid not in (1, 2) or pid not in (1, 3):
            continue
        raw = data[strings + pos:strings + pos + length]
        rank = 2 if (pid, lang) == (3, 0x409) else 1 if pid == 3 else 0
        if rank >= best.get(nid, (-1, ""))[0]:
            best[nid] = (rank, raw.decode("utf-16-be" if pid == 3 else "mac_roman", "replace"))
    return best[1][1], best.get(2, (0, "Regular"))[1]


def _read_faces(path):
    try:
        key = (path, os.path.getmtime(path))
        if key not in _cache:
            found = []
            with open(path, "rb") as f:
                for index, offset in _faces(f):
                    try:
                        found.append((index,) + _names(f, offset))
                    except (KeyError, struct.error):
                        continue
            _cache[key] = found
        return _cache[key]
    except (OSError, struct.error):
        return []


def has_chars(face, text):
    """Есть ли в шрифте все символы text (таблица cmap, форматы 4 и 12)."""
    path, index = face
    try:
        with open(path, "rb") as f:
            offset = dict(_faces(f))[index]
            start, size = _tables(f, offset)[b"cmap"]
            f.seek(start)
            data = f.read(size)
        ranges = []
        for i in range(struct.unpack(">2xH", data[:4])[0]):
            sub = struct.unpack(">4xI", data[4 + 8 * i:12 + 8 * i])[0]
            fmt = struct.unpack(">H", data[sub:sub + 2])[0]
            if fmt == 4:
                n = struct.unpack(">H", data[sub + 6:sub + 8])[0] // 2
                ends = struct.unpack(">%dH" % n, data[sub + 14:sub + 14 + 2 * n])
                starts = struct.unpack(">%dH" % n, data[sub + 16 + 2 * n:sub + 16 + 4 * n])
                ranges.extend(zip(starts, ends))
            elif fmt == 12:
                n = struct.unpack(">I", data[sub + 12:sub + 16])[0]
                for k in range(n):
                    ranges.append(struct.unpack(">II", data[sub + 16 + 12 * k:sub + 24 + 12 * k]))
        return all(any(a <= ord(c) <= b for a, b in ranges) for c in text)
    except (OSError, KeyError, struct.error):
        return True


def _files(folder, recursive=False):
    if not folder or not os.path.isdir(folder):
        return []
    if recursive:
        found = [os.path.join(r, n) for r, _d, names in os.walk(folder) for n in names]
    else:
        found = [os.path.join(folder, n) for n in os.listdir(folder)]
    return sorted((p for p in found if p.lower().endswith(_EXT)),
                  key=lambda p: os.path.basename(p).lower())


def bundle_families(folder):
    """Шрифты программы: группируются по имени файла (-Regular / -Bold / -Light)."""
    result = {}
    for path in _files(folder, recursive=True):
        stem = os.path.splitext(os.path.basename(path))[0]
        m = _RE_STYLE.match(stem)
        family, style = (m.group(1), m.group(2).lower()) if m else (stem, "regular")
        result.setdefault(family, {})[style] = (path, None)
    # Свои шрифты пользователя — выше шрифта из комплекта.
    return dict(sorted(result.items(), key=lambda i: (i[0] == DEFAULT_NAME, i[0].lower())))


def system_families(folders=None):
    """Установленные шрифты: семейство и начертание берутся из самого файла."""
    result = {}
    for folder in system_dirs() if folders is None else folders:
        for path in _files(folder):
            for index, family, style in _read_faces(path):
                style = style.lower()
                style = "regular" if style in ("book", "normal", "roman") else style
                if style in ("regular", "bold"):
                    result.setdefault(family, {}).setdefault(style, (path, index))
    return dict(sorted(result.items(), key=lambda i: i[0].lower()))


def choices(bundle_dir, lang):
    sample = _SAMPLES.get(lang, "")
    result = {name: files for name, files in bundle_families(bundle_dir).items()
              if not sample or has_chars(next(iter(files.values())), sample)}
    for name, files in system_families().items():
        result.setdefault(name, files)
    return result


def default_name(families, lang):
    for name in (DEFAULT_NAME,) + _PREFERRED.get(lang, ()):
        if name in families:
            return name
    return next(iter(families), "")


def game_name(face):
    """Путь, под которым шрифт будет прописан в игре (для .ttc — «номер@файл»)."""
    path, index = face
    prefix = "" if index is None else "{0}@".format(index)
    return prefix + "fonts/" + os.path.basename(path)
