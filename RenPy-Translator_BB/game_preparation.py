# -*- coding: utf-8 -*-
"""Background preparation of Ren'Py game files."""

from i18n import tr
import game_patcher
import rpa_tools
import rpy_autofix
import setup_wizard
import unrpyc_manager


class GamePreparationRunner:
    """Prepare one selected game without touching Tk widgets."""

    def __init__(self, *, game_dir, tools_dir, log_queue, log, log_gap,
                 announce, save_rpa_list, auto_delete_rpa=False):
        self.game_dir = game_dir
        self.tools_dir = tools_dir
        self.log_queue = log_queue
        self.log = log
        self.log_gap = log_gap
        self.announce = announce
        self.save_rpa_list = save_rpa_list
        self.auto_delete_rpa = auto_delete_rpa

    def run(self, need_unrpyc, clobber):
        self.announce()
        try:
            self.save_rpa_list()
            self.log_gap()
            self.log(tr("Ищу и распаковываю архивы .rpa..."))
            n_archives, n_files = rpa_tools.extract_all(self.game_dir, log=self.log)
            if n_archives:
                self.log(
                    tr("Распаковано архивов: {0}, файлов внутри — {1}.")
                    .format(n_archives, n_files)
                )
            if self.auto_delete_rpa and n_archives:
                root = game_patcher.project_root_of(self.game_dir)
                entries = rpa_tools.load_rpa_list(root)
                if entries:
                    plan = rpa_tools.plan_rpa_delete(self.game_dir, root, entries)
                    if plan["ok"]:
                        count, freed = rpa_tools.delete_files(plan["ok"], log=self.log)
                        self.log(tr("Автоматически удалено архивов .rpa: {0}.").format(count))
                        rpa_tools.remove_list_if_done(root, entries)
                    if plan["partial"]:
                        self.log(tr("Архивы .rpa с неполной распаковкой оставлены: {0}.").format(
                            len(plan["partial"])))

            self.log_gap()
            if need_unrpyc:
                unrpyc_manager.download(self.tools_dir, log=self.log)

            self.log_gap()
            self.log(tr("Раскомпилирую .rpyc в читаемый .rpy (unrpyc)..."))
            result = unrpyc_manager.decompile_all(
                self.game_dir, self.tools_dir, log=self.log, clobber=clobber,
            )

            self.log("")
            real_created = result.get("real_created", 0)
            real_pre = result.get("real_pre_existing", 0)
            real_missing = result.get("real_still_missing", 0)
            if clobber:
                self.log(
                    tr("Перезаписано (пересоздано из .rpyc) файлов: {0}.")
                    .format(real_created if real_created else result.get("reported_processed", "?"))
                )
            elif real_created > 0:
                self.log(
                    tr("Реально раскомпилировано новых файлов: {0}{1}. (Собственная "
                    "сводка unrpyc выше может показывать другие числа — она "
                    "иногда путается при параллельной раскомпиляции, эта "
                    "строка посчитана программой отдельно, простым сравнением "
                    "файлов до и после запуска.)").format(
                        real_created,
                        tr(" (уже было готово раньше: {0})").format(real_pre) if real_pre else "",
                    )
                )
            elif real_pre > 0:
                self.log(
                    tr("Раскомпилировать было нечего: все {0} файлов .rpyc уже "
                    "имели рядом читаемый .rpy — так бывает, некоторые игры "
                    "распространяются без обфускации исходников. Программа "
                    "их не трогала, это нормально, если только вы не хотите "
                    "принудительно перегенерировать их заново — тогда "
                    "включите галочку «Перезаписать уже раскомпилированные "
                    ".rpy (--clobber)» выше и запустите подготовку ещё раз.")
                    .format(real_pre)
                )
            if real_missing:
                self.log(
                    tr("Внимание: {0} файлов .rpyc так и не получили .rpy — "
                    "посмотрите сообщения об ошибках выше в журнале unrpyc "
                    "(такое бывает на отдельных повреждённых или "
                    "нестандартных .rpyc).")
                    .format(real_missing)
                )
            # Профилактика: unrpyc на Windows пишет файлы с переносами CRLF, а Ren'Py 7 не склеивает
            # строки, если после «\\» стоит CRLF (длинные кортежи ломали создание файлов перевода).
            root_dir = game_patcher.project_root_of(self.game_dir)
            n_crlf = rpy_autofix.normalize_tree(
                self.game_dir,
                backup=lambda paths: game_patcher.backup_files(root_dir, paths, log=self.log) is not None,
                log=self.log)
            if n_crlf:
                self.log(tr("Исправлено файлов .rpy с переносами CRLF после «\\»: {0}.").format(n_crlf))
            self.log("")
            ren_conflicts = unrpyc_manager.find_and_remove_ren_py_conflicts(
                self.game_dir, log=self.log
            )
            if ren_conflicts:
                self.log(
                    tr("Обнаружены и удалены конфликтующие файлы _ren.py "
                    "(см. выше) — без этого Ren'Py отказался бы "
                    "запускать игру.")
                )

            self.log(
                tr("Готово. Теперь можно сгенерировать файлы перевода: "
                "кнопкой «Сгенерировать файлы перевода» выше (нужен Ren'Py SDK в "
                "папке «tools\\RenPy SDK» рядом с программой), либо вручную через меню "
                "разработчика в игре.")
            )
        except (rpa_tools.RpaError, unrpyc_manager.UnrpycError) as e:
            self.log(tr("ОШИБКА: {0}").format(e))
        except Exception as e:
            self.log(tr("Неожиданная ошибка при подготовке игры: {0}").format(e))
        finally:
            self.log_queue.put("__PREPARE_DONE__")
