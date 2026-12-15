# -*- coding: utf-8 -*-
"""
Распаковка архивов Ren'Py (.rpa). Формат полностью открытый и простой
(это не байт-код, а обычный индекс со смещениями в файле), поэтому
написано с нуля, без сторонних библиотек.

Поддерживаются:
- RPA-1.0 — на деле это просто ZIP-файл с расширением .rpa;
- RPA-2.0 — заголовок "RPA-2.0 <hex-смещение>\\n";
- RPA-3.0 / RPA-3.2 — заголовок "RPA-3.0 <hex-смещение> <hex-ключ...>\\n",
  где смещения и длины в индексе зашифрованы через XOR этим ключом
  (в 3.2 может быть несколько частей ключа — они просто XOR'ятся вместе).

Индекс — это pickle (обычно сжатый zlib), со словарём
{имя_файла: [(смещение, длина[, префикс]), ...]}.
"""

from i18n import tr
import json
import os
import pickle
import time
import zlib


class RpaError(Exception):
    pass


def _read_index(f, offset, key=0):
    f.seek(offset)
    comp = f.read()
    try:
        raw = zlib.decompress(comp)
    except zlib.error:
        raw = comp  # на всякий случай, если индекс не сжат
    index = pickle.loads(raw, encoding="bytes")
    normalized = {}
    for name, entries in index.items():
        if isinstance(name, bytes):
            name = name.decode("utf-8")
        entry = entries[0]
        if len(entry) == 2:
            off, length = entry
            prefix = b""
        else:
            off, length, prefix = entry
            if isinstance(prefix, str):
                prefix = prefix.encode("latin1")
        off ^= key
        length ^= key
        normalized[name] = (off, length, prefix)
    return normalized


def _extract_zip(path, out_dir):
    import zipfile
    count = 0
    with zipfile.ZipFile(path) as zf:
        zf.extractall(out_dir)
        count = len(zf.namelist())
    return count


def extract_rpa(path, out_dir, log=None):
    """Распаковывает один .rpa файл в out_dir (с сохранением внутренней
    структуры папок). Возвращает количество распакованных файлов."""
    log = log or (lambda msg: None)
    with open(path, "rb") as f:
        header = f.readline()
        if not header.startswith(b"RPA-"):
            # RPA-1.0 — просто ZIP с другим расширением.
            return _extract_zip(path, out_dir)

        parts = header.split()
        version = parts[0].decode("ascii", errors="replace")
        offset = int(parts[1], 16)
        key = 0
        for part in parts[2:]:
            key ^= int(part, 16)

        index = _read_index(f, offset, key)
        count = 0
        for name, (off, length, prefix) in index.items():
            out_path = os.path.join(out_dir, name.replace("/", os.sep))
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            f.seek(off)
            data = prefix + f.read(length - len(prefix))
            with open(out_path, "wb") as out:
                out.write(data)
            count += 1
        log(tr("  {0}: {1}, файлов внутри — {2}").format(os.path.basename(path), version, count))
        return count


def find_rpa_files(game_dir):
    result = []
    for root, _dirs, files in os.walk(game_dir):
        for f in files:
            if f.lower().endswith(".rpa"):
                result.append(os.path.join(root, f))
    return sorted(result)


def extract_all(game_dir, log=None):
    """Распаковывает все .rpa файлы, найденные в папке игры, прямо в неё
    же (рядом с самими .rpa, с сохранением структуры папок внутри
    архива — то есть файлы лягут в свои обычные game/... пути).
    Возвращает (число архивов, общее число распакованных файлов)."""
    log = log or (lambda msg: None)
    archives = find_rpa_files(game_dir)
    if not archives:
        log(tr("Архивов .rpa не найдено — возможно, игра уже распакована."))
        return 0, 0
    total_files = 0
    for path in archives:
        try:
            total_files += extract_rpa(path, game_dir, log=log)
        except Exception as e:
            log(tr("  ОШИБКА распаковки {0}: {1}").format(os.path.basename(path), e))
    return len(archives), total_files


# ---------------------------------------------------------------------------
# Список исходных архивов и их удаление после распаковки
# ---------------------------------------------------------------------------

RPA_LIST_FILENAME = "_translator_rpa_list.json"


def list_archive_names(path):
    """Имена файлов внутри архива (без распаковки — читается только индекс)."""
    with open(path, "rb") as f:
        header = f.readline()
        if not header.startswith(b"RPA-"):
            import zipfile
            with zipfile.ZipFile(path) as zf:
                return [n for n in zf.namelist() if not n.endswith("/")]
        parts = header.split()
        offset = int(parts[1], 16)
        key = 0
        for part in parts[2:]:
            key ^= int(part, 16)
        return list(_read_index(f, offset, key).keys())


def rpa_list_path(root_dir):
    return os.path.join(root_dir, RPA_LIST_FILENAME)


def save_rpa_list(game_dir, root_dir, log=None):
    """Запоминает, какие .rpa лежат в папке игры (до распаковки), в файле в корне игры.
    Если список уже есть (например, второй запуск «Подготовить игру» или часть архивов
    удалена), записи объединяются — уже известные архивы не теряются. Возвращает число
    записей в списке."""
    log = log or (lambda msg: None)
    found = find_rpa_files(game_dir)
    path = rpa_list_path(root_dir)
    entries = {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            for e in json.load(f).get("files", []):
                entries[e["path"]] = e
    except Exception:
        pass
    for full in found:
        rel = os.path.relpath(full, root_dir).replace(os.sep, "/")
        try:
            size = os.path.getsize(full)
        except OSError:
            size = None
        entries[rel] = {"path": rel, "size": size}
    if not entries:
        return 0
    data = {"created": time.strftime("%Y-%m-%d %H:%M:%S"),
            "files": [entries[k] for k in sorted(entries)]}
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except Exception as e:
        log(tr("Не удалось сохранить список архивов .rpa: {0}").format(e))
        return 0
    if found:
        log(tr("Список исходных архивов .rpa ({0}) сохранён: {1}").format(len(found), path))
    return len(entries)


def load_rpa_list(root_dir):
    """Сохранённый список: [{'path', 'size'}] либо None, если файла нет/он не читается."""
    try:
        with open(rpa_list_path(root_dir), "r", encoding="utf-8") as f:
            files = json.load(f).get("files", [])
        return files if isinstance(files, list) else None
    except Exception:
        return None


def plan_rpa_delete(game_dir, root_dir, entries):
    """Что можно удалить. Возвращает dict:
      ok       — [(полный путь, размер)] архивы, у которых все файлы найдены распакованными;
      partial  — [(полный путь, размер, сколько файлов не найдено)] распаковка неполная
                 (или индекс не прочитался: тогда число = -1);
      missing  — сколько записей списка уже нет на диске."""
    plan = {"ok": [], "partial": [], "missing": 0}
    for e in entries:
        full = os.path.join(root_dir, *e["path"].split("/"))
        if not os.path.isfile(full):
            plan["missing"] += 1
            continue
        size = os.path.getsize(full)
        try:
            names = list_archive_names(full)
        except Exception:
            plan["partial"].append((full, size, -1))
            continue
        lacking = sum(1 for n in names if not os.path.isfile(os.path.join(game_dir, *n.split("/"))))
        if lacking:
            plan["partial"].append((full, size, lacking))
        else:
            plan["ok"].append((full, size))
    return plan


def delete_files(paths, log=None):
    """Удаляет файлы, возвращает (удалено, освобождено байт)."""
    log = log or (lambda msg: None)
    count = freed = 0
    for full, size in paths:
        try:
            os.remove(full)
            count += 1
            freed += size or 0
        except Exception as e:
            log(tr("  Не удалось удалить {0}: {1}").format(os.path.basename(full), e))
    return count, freed


def remove_list_if_done(root_dir, entries):
    """Если из списка не осталось существующих файлов — удаляет сам файл списка."""
    for e in entries:
        if os.path.isfile(os.path.join(root_dir, *e["path"].split("/"))):
            return False
    try:
        os.remove(rpa_list_path(root_dir))
    except Exception:
        pass
    return True
