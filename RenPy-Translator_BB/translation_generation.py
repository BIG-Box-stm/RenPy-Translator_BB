# -*- coding: utf-8 -*-
"""Background workflows for generating Ren'Py translation files."""

import os
import shutil
import tempfile

from i18n import tr
import game_patcher
import project
import renpy_tl_generator
import rpy_autofix
import rpy_quarantine


def restore_quarantine_leftovers(project_dir, log):
    """Restore any files left in quarantine after an interrupted prior run."""
    try:
        if rpy_quarantine.has_leftover(project_dir):
            restored = rpy_quarantine.restore_all(project_dir, log=log)
            log(tr("Файлы, оставшиеся в карантине с прошлого запуска, возвращены на место: {0}.")
                .format(len(restored)))
    except Exception as e:
        log(tr("Не удалось вернуть файлы из карантина: {0}").format(e))


def _backup_root(project_dir, game_dir=None):
    """Keep the backup archive outside game/, even when game/ was selected directly."""
    project_abs = os.path.abspath(project_dir)
    game_dir = game_dir or project.find_game_dir(project_dir)
    if game_dir and os.path.abspath(game_dir) == project_abs:
        return os.path.dirname(project_abs)
    return project_dir


def _fix_generated_tag_order(lang_dir, *, backup, log):
    """Keep a tag-repair failure from turning a completed generation into a failure."""
    try:
        return rpy_autofix.fix_translation_tag_order(lang_dir, backup=backup, log=log)
    except Exception as exc:
        log(tr("Автоисправление порядка тегов пропущено для {0}: {1}")
            .format(os.path.basename(lang_dir), exc))
        return 0


class TranslationGenerationRunner:
    """Generate translation files and perform the existing recovery steps."""

    def __init__(self, *, log_queue, log, log_gap, announce, run_generate_once,
                 handle_silent_failure, extract_names, fix_tl_ids):
        self.log_queue = log_queue
        self.log = log
        self.log_gap = log_gap
        self.announce = announce
        self.run_generate_once = run_generate_once
        self.handle_silent_failure = handle_silent_failure
        self.extract_names = extract_names
        self.fix_tl_ids = fix_tl_ids

    def run_experimental(self, game_dir, renpy_lang, target_dir, project_dir):
        self.announce()
        try:
            self.generate_experimental_core(game_dir, renpy_lang, target_dir, project_dir)
        finally:
            self.log_queue.put("__GENERATE_TL_DONE__")

    def generate_experimental_core(self, game_dir, renpy_lang, target_dir, project_dir):
        return _generate_experimental_core(
            game_dir, renpy_lang, target_dir, project_dir,
            log=self.log, extract_names=self.extract_names)

    def run_sdk(self, sdk_dir, renpy_lang, project_dir):
        self.announce()
        try:
            # Файлы, отодвинутые в карантин при прошлом (прерванном) запуске, возвращаем на место.
            restore_quarantine_leftovers(project_dir, self.log)
            self.log(
                tr("Запускаю Ren'Py SDK для генерации файлов перевода "
                "(язык: {0})...").format(renpy_lang)
            )
            self.log_gap()
            result = self.run_generate_once(project_dir, sdk_dir, renpy_lang)
            if result.ok:
                self.log("")
                self.log(tr("Готово. Языковая папка создана."))
                self.extract_names(project_dir, renpy_lang)
                return
            if result.silent:
                self.handle_silent_failure(project_dir, renpy_lang)
                return
            # --- Попытка №1 провалилась — ищем в выводе SDK конкретные
            # места ошибок (файл + номер строки) и точечно чиним только
            # их, не трогая остальной файл (см. rpy_autofix.py про то,
            # почему НЕ сканируем файлы целиком). Перед правкой каждого
            # файла его первоначальный вид кладётся в резервный архив. ---
            locations_1 = rpy_autofix.parse_renpy_error_locations(result.output_lines)
            if not locations_1:
                self.log("")
                self.log(
                    tr("Не удалось разобрать сообщение SDK на конкретные места "
                    "(файл/строка) — почините вручную по журналу выше.")
                )
                return

            self.log("")
            self.log(
                tr("Обнаружено проблемных мест: {0}. Пробую точечно "
                "исправить известные ошибки unrpyc и повторить "
                "генерацию...").format(len(locations_1))
            )
            self._apply_targeted_fixes(project_dir, locations_1)

            self.log("")
            self.log(tr("Повторяю генерацию файлов перевода (попытка 2)..."))
            result2 = self.run_generate_once(project_dir, sdk_dir, renpy_lang)
            if result2.ok:
                self.log("")
                self.log(tr("Готово. Языковая папка создана (после автоисправления)."))
                self.extract_names(project_dir, renpy_lang)
                return

            # --- Попытка №2 тоже провалилась. Если ошибка осталась
            # ровно на тех же местах (файл+строка), что и в попытке 1 —
            # значит, точечная правка её не решила — такие строки удаляем
            # (кроме строк внутри цепочек продолжения через "\": их удаление
            # склеило бы соседние операторы). Новые места, которых не было
            # в попытке 1, не трогаем — их могло заслонять более раннее
            # место ошибки в том же файле. -------------------------------
            locations_2 = rpy_autofix.parse_renpy_error_locations(result2.output_lines)
            keys_1 = {(loc["file"], loc["line"]) for loc in locations_1}
            keys_2 = {(loc["file"], loc["line"]) for loc in locations_2}
            still_broken = keys_1 & keys_2

            self.log("")
            if still_broken:
                self.log(
                    tr("На {0} месте(ах) ошибка сохранилась на той же строке "
                    "после попытки исправления — удаляю эти строки целиком "
                    "(проверьте эти места в игре вручную после перевода):")
                    .format(len(still_broken))
                )
                self._delete_lines(project_dir, still_broken)
            else:
                self.log(
                    tr("Прежние места исправлены, но обнаружились новые "
                    "ошибки в других местах — удалять нечего, перехожу к "
                    "финальной попытке как есть.")
                )

            self.log("")
            self.log(tr("Ещё одна попытка сгенерировать файлы перевода (попытка 3)..."))
            result3 = self.run_generate_once(project_dir, sdk_dir, renpy_lang)
            self.log("")
            if result3.ok:
                self.log(tr("Готово. Языковая папка создана (после удаления неисправимых строк)."))
                self.extract_names(project_dir, renpy_lang)
                return

            # --- Последняя мера: файлы, в которых ошибки остались, на время
            # отодвигаются в карантин, SDK запускается без них, затем файлы
            # возвращаются на место в первоначальном виде. ----------------
            locations_3 = rpy_autofix.parse_renpy_error_locations(result3.output_lines)
            bad_files = sorted({loc["file"] for loc in locations_3})
            if not bad_files:
                self.log(
                    tr("Не удалось сгенерировать файлы перевода даже после "
                    "автоисправлений — смотрите сообщения об ошибках выше, "
                    "оставшиеся места придётся поправить вручную.")
                )
                return
            self.log(
tr("Исправить ошибки в файлах не удалось: {0}. Последняя мера: убираю эти файлы "
                   "(вместе с их .rpyc) из папки игры на время создания файлов перевода, верну "
                   "их на место в первоначальном виде, а для их строк файлы перевода создаст "
                   "встроенный экспериментальный генератор.").format(", ".join(bad_files))
            )
            moved = rpy_quarantine.quarantine(project_dir, bad_files, log=self.log)
            moved = [m for m in moved if not m.lower().endswith(".rpyc")] or moved
            if not moved:
                self.log(tr("Не удалось убрать файлы — оставшиеся места придётся поправить вручную."))
                return
            try:
                self.log(tr("Генерация файлов перевода без этих файлов (попытка 4)..."))
                result4 = self.run_generate_once(project_dir, sdk_dir, renpy_lang)
            finally:
                restored = rpy_quarantine.restore_all(project_dir, log=self.log)
                self.log(tr("Файлы возвращены на место: {0}.").format(len(restored)))
            self.log("")
            if result4.ok:
                still_missing = self._translate_quarantined_experimental(project_dir, renpy_lang, moved)
                if still_missing:
                    self.log(
                        tr("Готово. Языковая папка создана БЕЗ файлов: {0} — их строки не попали "
                           "в перевод и останутся на языке оригинала. Сами файлы лежат на своих "
                           "местах как были; если игра из-за них не запускается, удалите такой "
                           ".rpy (рядом остаётся исходный .rpyc).").format(", ".join(still_missing))
                    )
                else:
                    self.log(
                        tr("Готово. Языковая папка создана; файлы, которые SDK не смог прочитать ({0}), "
                           "обработаны встроенным экспериментальным генератором — его результат "
                           "проверен меньше, чем результат SDK.").format(", ".join(moved))
                    )
                self.extract_names(project_dir, renpy_lang)
            else:
                self.log(
                    tr("Не удалось сгенерировать файлы перевода даже после "
                    "автоисправлений — смотрите сообщения об ошибках выше, "
                    "оставшиеся места придётся поправить вручную.")
                )
        except Exception as e:
            self.log(tr("Неожиданная ошибка при запуске Ren'Py SDK: {0}").format(e))
            try:
                rpy_quarantine.restore_all(project_dir, log=self.log)
            except Exception:
                pass
        finally:
            self.fix_tl_ids(renpy_lang)
            game_dir = project.find_game_dir(project_dir)
            if game_dir:
                lang_dir = os.path.join(game_dir, "tl", renpy_lang)
                if os.path.isdir(lang_dir):
                    _fix_generated_tag_order(
                        lang_dir,
                        backup=lambda paths: game_patcher.backup_files(
                            _backup_root(project_dir, game_dir), paths, log=self.log) is not None,
                        log=self.log,
                    )
            self.log_queue.put("__GENERATE_TL_DONE__")


    def _translate_quarantined_experimental(self, project_dir, renpy_lang, moved):
        """После SDK: файлы, которые он не смог прочитать (они уже вернулись на место), по одному
        прогоняются через экспериментальный генератор, чтобы их строки не потерялись.
        Возвращает список файлов (пути от корня игры), для которых файл перевода не создан."""
        game_dir = project.find_game_dir(project_dir)
        if not game_dir:
            return list(moved)
        game_root = os.path.realpath(game_dir)
        rels = {}
        for rel in moved:
            full = os.path.join(project_dir, *rel.split("/"))
            rels[os.path.relpath(full, game_dir).replace(os.sep, "/")] = rel
        self.log_gap()
        self.log(tr("Файлы, которые SDK не смог прочитать, обрабатываю встроенным "
                     "экспериментальным генератором: {0}.").format(", ".join(moved)))

        def rel_of(path):
            try:
                return os.path.relpath(os.path.realpath(str(path)), game_root).replace(os.sep, "/")
            except ValueError:
                return str(path)

        try:
            report = renpy_tl_generator.generate_for_files(
                game_dir, renpy_lang, list(rels), os.path.join(game_dir, "tl", renpy_lang))
        except Exception as e:
            self.log(tr("Экспериментальный генератор не смог обработать эти файлы: {0}").format(e))
            return list(moved)
        for item in report.files:
            self.log(tr("  {0}: диалогов — {1}, строк интерфейса — {2}.").format(
                rel_of(item.source), item.dialogues, item.strings))
        failed = []
        for src in report.skipped_sources:
            key = rel_of(src)
            failed.append(rels.get(key, key))
            self.log(tr("  {0}: экспериментальный генератор не создал файл.").format(key))
        for warning in report.warnings:
            self.log("  " + warning)
        return failed


    def _apply_targeted_fixes(self, project_dir, locations):
        """Пытается починить места из locations (dict 'file'/'line'/'message'). Для каждого
        файла: сначала правило уровня файла (CRLF после «\\»; после него остальные места файла
        не разбираются — их проверит повторный запуск SDK), иначе построчные правила.
        Файл пишется один раз, а перед первой правкой его первоначальный вид попадает в
        резервный архив."""
        by_file = {}
        for loc in locations:
            by_file.setdefault(loc["file"], []).append(loc)
        for file_rel, locs in by_file.items():
            path = os.path.join(project_dir, *file_rel.split("/"))
            try:
                with open(path, "r", encoding="utf-8", newline="") as f:
                    lines = f.readlines()
            except Exception as e:
                self.log(tr("  {0}: ОШИБКА чтения ({1})").format(file_rel, e))
                continue

            new_lines, desc = rpy_autofix.apply_file_level_fix(lines, [l["line"] for l in locs])
            if desc is not None:
                if not self._backup_ok(project_dir, path):
                    self.log(tr("  {0}: не удалось сделать резервную копию — файл не изменён.").format(file_rel))
                    continue
                try:
                    with open(path, "w", encoding="utf-8", newline="") as f:
                        f.writelines(new_lines)
                except Exception as e:
                    self.log(tr("  {0}: ОШИБКА записи ({1})").format(file_rel, e))
                    continue
                self.log(tr("  {0}: {1}").format(file_rel, desc))
                continue

            cur = lines
            changed = False
            for loc in locs:
                fixed, desc = rpy_autofix.apply_fix_at_line(cur, loc["line"])
                if desc is None:
                    self.log(
                        tr("  {0}, строка {1}: не подошло ни одно известное "
                        "правило автоисправления ({2})")
                        .format(file_rel, loc["line"], loc["message"])
                    )
                    continue
                cur = fixed
                changed = True
                self.log(tr("  {0}, строка {1}: {2}").format(file_rel, loc["line"], desc))
            if not changed:
                continue
            if not self._backup_ok(project_dir, path):
                self.log(tr("  {0}: не удалось сделать резервную копию — файл не изменён.").format(file_rel))
                continue
            try:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.writelines(cur)
            except Exception as e:
                self.log(tr("  {0}: ОШИБКА записи ({1})").format(file_rel, e))


    def _delete_lines(self, project_dir, keys):
        """Удаляет строки, перечисленные в keys (множество пар (file_rel, line_no)), из
        соответствующих файлов — после резервной копии файла. Строки внутри цепочки
        продолжения через «\\» не удаляются: это склеило бы соседние операторы и испортило
        код (такие файлы обрабатывает последняя мера — карантин). Строки внутри одного
        файла удаляются от конца к началу, чтобы номера остальных не съезжали."""
        by_file = {}
        for file_rel, line_no in keys:
            by_file.setdefault(file_rel, []).append(line_no)

        for file_rel, line_nos in by_file.items():
            path = os.path.join(project_dir, *file_rel.split("/"))
            try:
                with open(path, "r", encoding="utf-8", newline="") as f:
                    lines = f.readlines()
            except Exception as e:
                self.log(tr("  {0}: ОШИБКА чтения ({1})").format(file_rel, e))
                continue
            chain = [n for n in sorted(set(line_nos)) if rpy_autofix.in_continuation_chain(lines, n)]
            if chain:
                self.log(
                    tr("  {0}: строки внутри цепочки продолжения через «\\» не удаляю "
                       "(удаление склеило бы соседний код): {1}").format(
                           file_rel, self._format_line_ranges(chain))
                )
            todo = [n for n in sorted(set(line_nos)) if n not in chain]
            if not todo:
                continue
            if not self._backup_ok(project_dir, path):
                self.log(tr("  {0}: не удалось сделать резервную копию — файл не изменён.").format(file_rel))
                continue
            removed = []
            for line_no in sorted(todo, reverse=True):
                lines, text = rpy_autofix.delete_line(lines, line_no)
                if text is not None:
                    removed.append((line_no, text))
            try:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.writelines(lines)
            except Exception as e:
                self.log(tr("  {0}: ОШИБКА записи ({1})").format(file_rel, e))
                continue
            for line_no, text in sorted(removed):
                self.log(
                    tr("  {0}, строка {1}: строка удалена целиком — было: {2!r}")
                    .format(file_rel, line_no, text)
                )


    @staticmethod
    def _format_line_ranges(numbers):
        """[144, 145, 146, 189] -> '144–146, 189' (для краткости журнала)."""
        parts = []
        start = prev = None
        for n in numbers + [None]:
            if start is None:
                start = prev = n
            elif n is not None and n == prev + 1:
                prev = n
            else:
                parts.append(str(start) if start == prev else "{0}–{1}".format(start, prev))
                start = prev = n
        return ", ".join(parts)


    def _backup_ok(self, project_dir, path):
        """Первоначальный вид файла — в резервный архив в корне игры (до первой правки).
        False — копию сделать не удалось (тогда файл править нельзя)."""
        return game_patcher.backup_files(project_dir, [path], log=self.log) is not None


def _generate_experimental_core(game_dir, renpy_lang, target_dir, project_dir, *, log, extract_names):
    """Результат генератора сначала собирается во временной папке рядом с game и только
    потом переносится целиком: пока разбор всего дерева не завершился успешно, в game
    ничего не пишется. Повторная проверка защищает от папки, появившейся за время работы.
    Уже существующая папка языка допускается только без файлов .rpy (например, там лежит
    один файл имён персонажей): тогда результат переносится в неё."""
    try:
        log(tr("Запускаю экспериментальный внутренний генератор "
                     "(язык: {0})...").format(renpy_lang))
        # Временная папка рядом с game — на том же томе, что и game/tl: перенос на Windows
        # это переименование, а не медленное копирование с возможной недокопированной папкой.
        with tempfile.TemporaryDirectory(
            prefix="universal_renpy_tl_", dir=os.path.dirname(os.path.abspath(game_dir)),
        ) as temp_root:
            staged_dir = os.path.join(temp_root, "generated")
            report = renpy_tl_generator.generate(game_dir, renpy_lang, staged_dir)
            if os.path.lexists(target_dir):
                if not os.path.isdir(target_dir) or project.find_rpy_files(target_dir):
                    raise FileExistsError(
                        tr("Папка перевода уже появилась во время генерации: {0}").format(target_dir)
                    )
                for name in os.listdir(staged_dir):
                    dst = os.path.join(target_dir, name)
                    if os.path.lexists(dst):
                        raise FileExistsError(
                            tr("Папка перевода уже появилась во время генерации: {0}").format(dst)
                        )
                    shutil.move(os.path.join(staged_dir, name), dst)
            else:
                os.makedirs(os.path.dirname(os.path.abspath(target_dir)), exist_ok=True)
                shutil.move(staged_dir, target_dir)

        log("")
        log(
            tr("Готово без SDK: файлов — {0}, диалогов — {1}, строк интерфейса — {2}.")
            .format(len(report.files), report.dialogue_count, report.string_count)
        )
        if report.warnings:
            # Почти все такие предупреждения — пути к ресурсам или данные Python, которые
            # сознательно не считаются текстом для перевода; построчный список на больших
            # играх занимает сотни строк и делает успешный запуск похожим на сбой.
            log(
                tr("  Диагностика: в {0} файлах есть нераспознанные строки "
                   "с кавычками. Они не были добавлены в перевод; обычно это "
                   "пути к ресурсам или программный код.").format(len(report.warnings))
            )
        _fix_generated_tag_order(
            target_dir,
            backup=lambda paths: game_patcher.backup_files(
                _backup_root(project_dir, game_dir), paths, log=log) is not None,
            log=log,
        )
        extract_names(project_dir, renpy_lang)
    except Exception as e:
        log(tr("Экспериментальный генератор не создал файлы: {0}").format(e))
