# -*- coding: utf-8 -*-
"""
Запуск локального сервера LibreTranslate (кнопка «Запустить
LibreTranslate» в окне программы) — того самого, к которому потом
обращается libretranslate_translate.py.

LibreTranslate у пользователя стоит не в виртуальном окружении, а прямо
в Scripts\\ той версии Python, что установлена из Microsoft
Store/python.org в %LocalAppData%\\Python\\pythoncore-<версия>-<разрядность>
(это стандартное расположение для "user install" Python на Windows).
Так как версия Python на компьютере пользователя может со временем
обновиться, путь не зашит в код — при каждом нажатии кнопки программа
сама ищет все папки pythoncore-*, в каждой проверяет
Scripts\\libretranslate.exe и берёт самую свежую версию Python среди
тех, где он нашёлся.

Сам процесс запускается в отдельном окне консоли (как попросил
пользователь — «запускает командную строку»), чтобы был виден вывод
LibreTranslate (адрес, ошибки загрузки моделей и т.п.) и чтобы его
можно было остановить Ctrl+C, не закрывая саму программу перевода.
"""

from i18n import tr
import os
import re
import subprocess
import sys

import argos_packages

# LibreTranslate построен на Argos Translate. Все его модели переводят либо
# НА английский, либо С английского; между двумя неанглийскими языками
# Argos сам переводит «через английский» (fr -> en -> ru), для чего нужны
# обе модели и английский среди загруженных языков. Поэтому для пары
# языков в --load-only нужны: исходный, целевой и (если ни один из них не
# английский) "en". Больше ничего загружать не нужно.


def libre_code(code):
    """Код языка для LibreTranslate: китайский там "zh", а не "zh-CN";
    португальский — "pb" (бразильский)."""
    code = (code or "").strip().lower()
    # Португальский — бразильский (pb): у Argos есть прямые модели en->pb и pb->en.
    return {"zh-cn": "zh", "pt": "pb"}.get(code, code)


def libre_codes(src_code, dest_code):
    """Коды языков LibreTranslate для ПАРЫ (src, dest). Как libre_code(), но
    для пары «португальский ↔ испанский» берётся обычный код "pt": у Argos
    есть прямые модели pt↔es (перевод без английского), а бразильский "pb"
    с испанским напрямую не переводит."""
    def norm(code):
        code = (code or "").strip().lower()
        return "zh" if code == "zh-cn" else code
    s, d = norm(src_code), norm(dest_code)
    if {s, d} == {"pt", "es"}:
        return s, d
    return libre_code(src_code), libre_code(dest_code)


def languages_for_pair(src_code, dest_code):
    """Минимальный набор языков для --load-only под пару src -> dest."""
    s, d = libre_codes(src_code, dest_code)
    result = [s]
    if argos_packages.has_direct(s, d):
        # Есть прямая модель (сейчас только pt <-> es) — английский не нужен.
        return [s] if s == d else [s, d]
    if "en" not in (s, d):
        result.append("en")      # «опорный» язык для перевода через английский
    if d not in result:
        result.append(d)
    return result

_RE_VERSION_DIR = re.compile(r'^pythoncore-(\d+)\.(\d+)-(32|64)$')


class LibreTranslateLauncherError(Exception):
    pass


def _probe_executable(exe_path, timeout=15):
    """Проверяет, что launcher LibreTranslate действительно может стартовать.

    После обновления/переноса Python в системе нередко остаётся
    ``Scripts\\libretranslate.exe``, но интерпретатор, на который он был
    собран, уже удалён. Сам файл при этом существует, однако мгновенно
    завершается с кодом 1. ``--help`` разбирается до запуска сервера и не
    загружает модели; его можно безопасно использовать как быструю проверку.
    """
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        completed = subprocess.run(
            [exe_path, "--help"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", timeout=timeout,
            creationflags=flags,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    if completed.returncode == 0:
        return True, ""
    detail = (completed.stdout or "").strip().replace("\r", " ").replace("\n", " ")
    return False, detail[:300] or "exit code {0}".format(completed.returncode)


def _local_app_data():
    path = os.environ.get("LocalAppData") or os.environ.get("LOCALAPPDATA")
    if not path:
        raise LibreTranslateLauncherError(
            tr("Не удалось определить папку %LocalAppData% — переменная "
            "окружения не задана (это не Windows?).")
        )
    return path


def _exe_of_current_python():
    """libretranslate.exe в Scripts того Python, которым запущена сама
    программа (в том числе Python с python.org, который ставит мастер
    установки: он лежит в %LocalAppData%\\Programs\\Python, а не в
    %LocalAppData%\\Python\\pythoncore-*), либо в пользовательской папке
    Scripts (pip install --user)."""
    candidates = [os.path.join(os.path.dirname(sys.executable), "Scripts", "libretranslate.exe")]
    try:
        import sysconfig
        candidates.append(os.path.join(sysconfig.get_path("scripts") or "", "libretranslate.exe"))
        for scheme in ("nt_user", "posix_user"):
            try:
                candidates.append(os.path.join(sysconfig.get_path("scripts", scheme) or "", "libretranslate.exe"))
            except Exception:
                pass
    except Exception:
        pass
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def find_libretranslate_exe(python_root=None):
    """Ищет libretranslate.exe в самой свежей версии Python, найденной
    под %LocalAppData%\\Python\\pythoncore-<версия>-<разрядность>\\Scripts.
    Среди нескольких версий выбирается та, где сам exe присутствует, с
    наибольшим (major, minor); 64-битная разрядность предпочитается
    32-битной при равной версии. Возвращает полный путь к exe.
    Бросает LibreTranslateLauncherError с понятным текстом, если ничего
    не нашлось."""
    rejected = []
    if python_root is None:
        own = _exe_of_current_python()
        if own:
            ok, reason = _probe_executable(own)
            if ok:
                return own
            rejected.append((own, reason))

    root = python_root or os.path.join(_local_app_data(), "Python")
    if not os.path.isdir(root):
        raise LibreTranslateLauncherError(
            tr("Папка {0} не найдена. Похоже, Python здесь не установлен "
            "через официальный установщик/Microsoft Store как "
            "'для этого пользователя', либо LibreTranslate не был "
            "установлен командой 'pip install libretranslate'.").format(root)
        )

    candidates = []
    for name in os.listdir(root):
        m = _RE_VERSION_DIR.match(name)
        if not m:
            continue
        exe = os.path.join(root, name, "Scripts", "libretranslate.exe")
        if os.path.isfile(exe):
            major, minor, bits = int(m.group(1)), int(m.group(2)), int(m.group(3))
            ok, reason = _probe_executable(exe)
            if ok:
                candidates.append(((major, minor, bits), exe))
            else:
                rejected.append((exe, reason))

    if not candidates:
        if rejected:
            paths = "\n".join("  {0}: {1}".format(path, reason) for path, reason in rejected)
            raise LibreTranslateLauncherError(
                tr("Найдены файлы LibreTranslate, но ни один не запускается. Обычно это "
                   "остаётся после обновления Python. Откройте «Мастер установки», снова "
                   "выберите LibreTranslate и установите его для текущего Python.\n\n"
                   "Проверенные файлы:\n{0}").format(paths)
            )
        raise LibreTranslateLauncherError(
            tr("В папке {0} не нашлось ни одной версии Python с "
            "установленным LibreTranslate (файл Scripts\\libretranslate.exe). "
            "Установите его командой: pip install libretranslate").format(root)
        )

    candidates.sort(key=lambda item: item[0])
    return candidates[-1][1]


def build_command(exe_path, languages):
    return [exe_path, "--load-only", ",".join(languages)]


def launch(python_root=None, languages=None, log=None):
    """Находит libretranslate.exe и запускает его в новом окне консоли.
    Не ждёт завершения (сервер работает, пока окно открыто) — функция
    возвращает сразу после запуска. Возвращает путь к найденному exe."""
    log = log or (lambda msg: None)
    if not languages:
        raise LibreTranslateLauncherError(
            tr("Не указаны языки для загрузки (--load-only).")
        )
    exe_path = find_libretranslate_exe(python_root)
    cmd = build_command(exe_path, languages)
    log(tr("Найден LibreTranslate: {0}").format(exe_path))
    log(tr("Запускаю: {0}").format(" ".join(cmd)))
    # CREATE_NEW_CONSOLE — отдельное окно консоли, не заблокированное
    # ожиданием (start /wait не нужен); работает только на Windows, но
    # весь этот модуль имеет смысл только на Windows.
    creationflags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen(cmd, creationflags=creationflags)
    return exe_path
