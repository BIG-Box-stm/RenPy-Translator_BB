# -*- coding: utf-8 -*-
"""
Последняя мера «Починки» при создании файлов перевода: если в .rpy остаются
ошибки, которые не удалось исправить, файл на время отодвигается из папки игры
в карантин (<корень игры>/_translator_quarantine/...), SDK запускается без него,
а потом файл возвращается на прежнее место. Строки такого файла в перевод не
попадут (останутся на языке оригинала), зато остальная игра переведётся.

Файл возвращается в ПЕРВОНАЧАЛЬНОМ виде: если программа успела его править,
первоначальный вариант берётся из резервного архива (game_patcher.backup_files).
Перед перемещением в корне игры записывается манифест, поэтому если программу
закрыли посреди работы, при следующем выборе игры файлы вернутся на место
(restore_all()). Без Tkinter.
"""

from i18n import tr
import json
import os
import shutil

import game_patcher

QUARANTINE_DIRNAME = "_translator_quarantine"
MANIFEST_NAME = "_translator_quarantine.json"


def _manifest_path(root):
    return os.path.join(root, MANIFEST_NAME)


def _read_manifest(root):
    try:
        with open(_manifest_path(root), "r", encoding="utf-8") as f:
            data = json.load(f)
        files = data.get("files", [])
        return files if isinstance(files, list) else []
    except Exception:
        return []


def _write_manifest(root, files):
    path = _manifest_path(root)
    if not files:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except Exception:
            pass
        return
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"files": files}, f, ensure_ascii=False, indent=1)


def has_leftover(root):
    return bool(_read_manifest(root))


def quarantine(root, rel_paths, log=None):
    """Отодвигает файлы (пути от корня игры, с «/») в карантин. Для каждого .rpy вместе с ним
    отодвигается и скомпилированный .rpyc рядом (если он есть): иначе SDK загрузил бы код из
    .rpyc. Возвращает список реально перемещённых путей (включая .rpyc)."""
    log = log or (lambda msg: None)
    moved = _read_manifest(root)
    new = []
    expanded = []
    for rel in rel_paths:
        expanded.append(rel)
        if rel.lower().endswith(".rpy"):
            expanded.append(rel + "c")
    for rel in expanded:
        if rel in moved:
            continue
        src = os.path.join(root, *rel.split("/"))
        if not os.path.isfile(src):
            continue
        dst = os.path.join(root, QUARANTINE_DIRNAME, *rel.split("/"))
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            _write_manifest(root, moved + [rel])       # сначала манифест — потом перенос
            if os.path.exists(dst):
                os.remove(dst)
            shutil.move(src, dst)
        except Exception as e:
            log(tr("  {0}: не удалось убрать файл из папки игры ({1})").format(rel, e))
            _write_manifest(root, moved)
            continue
        moved.append(rel)
        new.append(rel)
    return new


def restore_all(root, log=None):
    """Возвращает все файлы из карантина на прежние места (в первоначальном виде).
    Возвращает список восстановленных путей."""
    log = log or (lambda msg: None)
    files = _read_manifest(root)
    restored = []
    remaining = []
    for rel in files:
        dst = os.path.join(root, *rel.split("/"))
        held = os.path.join(root, QUARANTINE_DIRNAME, *rel.split("/"))
        try:
            if game_patcher.restore_from_backup(root, dst):
                if os.path.isfile(held):
                    os.remove(held)
            elif os.path.isfile(held):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.move(held, dst)
            else:
                log(tr("  {0}: файла нет ни в карантине, ни в резервной копии.").format(rel))
                continue
            restored.append(rel)
        except Exception as e:
            log(tr("  {0}: не удалось вернуть файл на место ({1}) — он лежит в {2}").format(
                rel, e, os.path.join(root, QUARANTINE_DIRNAME)))
            remaining.append(rel)
    _write_manifest(root, remaining)
    if not remaining:
        _remove_empty_dirs(os.path.join(root, QUARANTINE_DIRNAME))
    return restored


def _remove_empty_dirs(top):
    if not os.path.isdir(top):
        return
    for cur, dirs, files in os.walk(top, topdown=False):
        try:
            os.rmdir(cur)
        except OSError:
            pass
