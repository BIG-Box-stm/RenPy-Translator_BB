# -*- coding: utf-8 -*-
"""
Создание файлов перевода движком самой игры — для игр, которые завершаются, если их запустить не из
клиента магазина (Steam и т.п.), и поэтому не дают Ren'Py SDK дойти до команды translate.

Идея: в папку игры на время кладётся маленький скрипт. Когда игру запускают как обычно, в самом конце
init он вызывает команду translate её собственного движка (та же функция, что и у SDK), после чего
удаляет себя, пишет файл-отметку и закрывает игру. Окно игры не появляется. Без Tkinter — можно
проверять отдельно от окна (само окно — renpy_translator.pyw).
"""

import os
import re

NAME = "zz_urt_generate_tl"
TIMEOUT_SECONDS = 20 * 60

SCRIPT = '''# Временный файл программы Universal RenPy Translator.
# Создаёт файлы перевода движком самой игры: выполняется один раз в конце init, затем удаляет себя
# и закрывает игру. Если файл остался в папке игры (запуск прервали) — его можно удалить.
init 1000 python:
    import io, os, sys, traceback

    _urt_dir = renpy.config.gamedir
    _urt_lang = "__LANG__"
    _urt_name = "zz_urt_generate_tl"

    def _urt_log(text):
        try:
            if isinstance(text, bytes):
                text = text.decode("utf-8", "replace")
            with io.open(os.path.join(_urt_dir, _urt_name + ".log"), "a", encoding="utf-8") as f:
                f.write(text + u"\\n")
        except Exception:
            pass

    _urt_status = "error"
    try:
        import renpy.translation.generation as _urt_gen
        import renpy.arguments as _urt_args

        _urt_orig_parse = _urt_args.ArgumentParser.parse_args

        def _urt_parse(self, *a, **k):
            if a or k:
                return _urt_orig_parse(self, *a, **k)
            _urt_last = None
            for _urt_lst in (["translate", _urt_lang], [_urt_lang], [".", "translate", _urt_lang]):
                try:
                    return _urt_orig_parse(self, _urt_lst)
                except SystemExit as _urt_e:
                    _urt_last = _urt_e
            raise _urt_last

        _urt_args.ArgumentParser.parse_args = _urt_parse
        try:
            _urt_gen.translate_command()
        finally:
            _urt_args.ArgumentParser.parse_args = _urt_orig_parse

        _urt_found = False
        for _urt_root, _urt_dirs, _urt_files in os.walk(os.path.join(_urt_dir, "tl", _urt_lang)):
            if any(_urt_f.endswith(".rpy") for _urt_f in _urt_files):
                _urt_found = True
                break
        _urt_status = "ok" if _urt_found else "empty"
    except BaseException:
        _urt_log(traceback.format_exc())

    for _urt_ext in (".rpy", ".rpyc"):
        try:
            os.remove(os.path.join(_urt_dir, _urt_name + _urt_ext))
        except Exception:
            pass
    try:
        with open(os.path.join(_urt_dir, _urt_name + ".done"), "w") as _urt_f:
            _urt_f.write(_urt_status)
    except Exception:
        pass
    renpy.quit()
'''

_RE_LANG = re.compile(r'^[A-Za-z][A-Za-z0-9_-]*$')
_EXTS = (".rpy", ".rpyc", ".log", ".done")


def paths(game_dir):
    """{расширение: полный путь} временных файлов в папке game."""
    return {ext: os.path.join(game_dir, NAME + ext) for ext in _EXTS}


def script_text(lang):
    if not _RE_LANG.match(lang or ""):
        raise ValueError("Недопустимый код языка: {0!r}".format(lang))
    return SCRIPT.replace("__LANG__", lang)


def write_script(game_dir, lang):
    """Записывает временный скрипт (старые временные файлы предварительно удаляются)."""
    text = script_text(lang)
    cleanup(game_dir)
    with open(paths(game_dir)[".rpy"], "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def cleanup(game_dir):
    """Удаляет все временные файлы. Возвращает число удалённых."""
    removed = 0
    for path in paths(game_dir).values():
        try:
            os.remove(path)
            removed += 1
        except OSError:
            pass
    return removed


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def find_steam_appid(project_dir):
    """AppID игры из Steam по её расположению: <библиотека>\\steamapps\\common\\<installdir>\\...
    ищется steamapps\\appmanifest_<id>.acf с тем же installdir. Запасной вариант — steam_appid.txt
    в корне игры. None — игра не из Steam (или определить не удалось)."""
    parts = os.path.normpath(project_dir).split(os.sep)
    low = [p.lower() for p in parts]
    for i in range(len(parts) - 2, 0, -1):
        if low[i] == "common" and low[i - 1] == "steamapps":
            installdir = parts[i + 1].lower()
            steamapps = os.sep.join(parts[:i]) or os.sep
            try:
                names = os.listdir(steamapps)
            except OSError:
                break
            for name in names:
                m = re.match(r'^appmanifest_(\d+)\.acf$', name, re.IGNORECASE)
                if not m:
                    continue
                found = re.search(r'"installdir"\s+"([^"]*)"', read_text(os.path.join(steamapps, name)))
                if found and found.group(1).lower() == installdir:
                    return m.group(1)
            break
    text = read_text(os.path.join(project_dir, "steam_appid.txt")).strip()
    return text if text.isdigit() else None


_SKIP_EXE = ("unins", "uninst", "dxwebsetup", "vc_redist", "vcredist", "python", "renpy", "crashpad")


def find_game_exe(project_dir):
    """Единственный подходящий .exe в корне игры или None (если их нет или несколько — какой из них
    настоящий, программа не гадает, игру нужно запустить вручную)."""
    try:
        names = os.listdir(project_dir)
    except OSError:
        return None
    exes = [n for n in names
            if n.lower().endswith(".exe") and not n.lower().startswith(_SKIP_EXE)
            and not n.lower().endswith("-32.exe")]
    return os.path.join(project_dir, exes[0]) if len(exes) == 1 else None
