# -*- coding: utf-8 -*-
"""Background translation workers used by the main Ren'Py Translator window.

The runner owns worker state and reports progress through the application's
queue. UI updates stay in the main Tk thread.
"""

import concurrent.futures
import os
import threading
import time
import traceback

from i18n import tr
import character_names
import core
import deepl_translate
import editor_store
import gemma4_translate
import google_api_translate
import gtranslate
import libretranslate_launcher
import libretranslate_translate
import project
import translate_gemma


def _libre_codes(src, dest):
    """Return LibreTranslate language codes for a source/destination pair."""
    return libretranslate_launcher.libre_codes(src, dest)


class TranslationRunner:
    """Run one translation pass without accessing Tk widgets directly."""

    def __init__(self, *, game_dir, settings, log_queue, log, log_gap,
                 fix_tl_ids, prepare_report, source_code=None, dest_code=None):
        self.game_dir = game_dir
        self.settings = dict(settings or {})
        self.log_queue = log_queue
        self.log = log
        self.log_gap = log_gap
        self.fix_tl_ids = fix_tl_ids
        self.prepare_report = prepare_report
        self.source_code = source_code
        self.dest_code = dest_code
        self.stop_event = threading.Event()
        self.translator = None
        self._cache_ctx = None
        self._system_protected = {}

    def request_stop(self):
        """Request a stop and notify an active translator when it supports it."""
        self.stop_event.set()
        if self.translator:
            self.translator.stop()

    def run_standard(self, *args, **kwargs):
        """Обёртка над _worker_impl: что бы ни случилось внутри (в том числе
        неожиданное исключение), ошибка попадёт в журнал со всеми подробностями,
        уже переведённое сохранится в кэш, а кнопки окна разблокируются."""
        self._cache_ctx = None
        try:
            self.fix_tl_ids(os.path.basename(os.path.normpath(args[0])))
            self._apply_system_translations(args[0], args[1], args[4])
            self._worker_impl(*args, **kwargs)
        except Exception:
            self.log("")
            self.log(
                tr("НЕОЖИДАННАЯ ОШИБКА в работе переводчика — перевод остановлен. "
                "Подробности (пришлите их, если ошибка повторяется):\n{0}")
                .format(traceback.format_exc())
            )
            ctx = self._cache_ctx
            if ctx:
                project.save_cache(*ctx[:3])
                if len(ctx) > 3 and ctx[3]:
                    project.save_cache(ctx[0], ctx[3][0], ctx[3][1])
                self.log(tr("Уже переведённые строки сохранены в кэш."))
        finally:
            self.log_queue.put("__DONE__")

    def _apply_system_translations(self, lang_dir, files, overwrite):
        import system_strings
        self._system_protected = system_strings.apply_catalog(
            lang_dir, files, self.source_code, self.dest_code,
            overwrite=overwrite, log=self.log,
        )

    def _worker_impl(self, lang_dir, files, src_code, dest_code, overwrite, use_cache,
                     engine, api_key, libre_url, libre_key, batch_items=None,
                     batch_delay=None, gemma4_cfg=None, gender_cfg=None):
        cache_names = {
            "google": project.CACHE_FILENAME,
            "deepl": project.CACHE_FILENAME_DEEPL,
            "libretranslate": project.CACHE_FILENAME_LIBRE,
        }
        if gemma4_cfg:
            # Один общий кэш на движок — без привязки к выбранному промпту.
            cache_names["gemma4"] = gemma4_cfg.get("cache_file") or project.CACHE_FILENAME_GEMMA4
        engine_titles = {
            "google": "Google Translate",
            "deepl": "DeepL",
            "libretranslate": "LibreTranslate",
            "gemma4": (gemma4_cfg or {}).get("title", "Gemma 4"),
        }
        cache_name = cache_names[engine]
        if use_cache and cache_name == project.CACHE_FILENAME_GEMMA4:
            cache = project.load_gemma4_cache(lang_dir, self.log)    # + разовое слияние старых кэшей
        else:
            cache = project.load_cache(lang_dir, cache_name) if use_cache else {}
        # Бесплатный Google: строки, которые он стабильно возвращает с испорченным
        # тегом/подстановкой, помечаются «непереводимыми для этого переводчика» и
        # запоминаются в отдельном файле (для остальных переводчиков не действует).
        free_google = engine == "google" and not api_key
        unfit_name = project.CACHE_FILENAME_GOOGLE_UNFIT
        unfit = project.load_cache(lang_dir, unfit_name) if (free_google and use_cache) else {}
        if not isinstance(unfit, dict):
            unfit = {}

        def save_caches():
            project.save_cache(lang_dir, cache, cache_name)
            if free_google:
                project.save_cache(lang_dir, unfit, unfit_name)

        # Нужен обёртке _worker: если поток упадёт с неожиданной ошибкой,
        # уже переведённое всё равно сохранится в кэш.
        self._cache_ctx = (lang_dir, cache, cache_name, (unfit, unfit_name) if free_google else None) if use_cache else None

        # Периодически сохраняем кэш во время работы, чтобы при остановке
        # посреди большого файла переведённые строки не терялись.
        progress_counter = {"n": 0}
        phase1_done = {"n": 0}
        phase1_total = {"n": 0}

        # Прогресс ТЕКУЩЕГО файла (для журнала режима «файл за файлом», Gemma 4):
        # сколько строк этого файла переведено, сколько всего и когда/при каком
        # числе токенов выводилась прошлая строка журнала (для скорости).
        file_progress = {"done": 0, "total": 0, "t": 0.0, "tokens": 0}

        def on_progress():
            progress_counter["n"] += 1
            if use_cache and progress_counter["n"] % 15 == 0:
                save_caches()
            phase1_done["n"] += 1
            n, total = phase1_done["n"], phase1_total["n"]
            # Общий прогресс — только в полосе прогресса.
            self.log_queue.put(("__PHASE1_PROGRESS__", n, total))
            # В журнал не пишем каждую строку — только периодически, чтобы было
            # видно, что программа не зависла, но лог не разрастался.
            if incremental:
                fp = file_progress
                fp["done"] += 1
                fn, ftotal = fp["done"], fp["total"]
                if ftotal and (fn == ftotal or fn % 50 == 0):
                    now = time.monotonic()
                    tokens = getattr(translator, "tokens_total", None)
                    speed = None
                    if tokens is not None and now > fp["t"]:
                        speed = (tokens - fp["tokens"]) / (now - fp["t"])
                        fp["t"], fp["tokens"] = now, tokens
                    if speed:
                        self.log(tr("Переведено {0} из {1} уникальных строк... [~{2:.1f} tok/s]")
                                  .format(fn, ftotal, speed))
                    else:
                        self.log(tr("Переведено {0} из {1} уникальных строк...").format(fn, ftotal))
            elif total and (n == total or n % 50 == 0):
                self.log(tr("Переведено {0} из {1} уникальных строк...").format(n, total))

        if engine == "deepl":
            translator = deepl_translate.DeepLTranslator(
                api_key=api_key, src=src_code, dest=dest_code, cache=cache,
                log=self.log, on_progress=on_progress,
                delay=batch_delay, batch_items=batch_items,
            )
        elif engine == "libretranslate":
            translator = libretranslate_translate.LibreTranslator(
                base_url=libre_url, src=_libre_codes(src_code, dest_code)[0],
                dest=_libre_codes(src_code, dest_code)[1],
                api_key=(libre_key or None), cache=cache,
                log=self.log, on_progress=on_progress,
                delay=batch_delay, batch_items=batch_items,
            )
        elif engine == "gemma4":
            translator = gemma4_translate.Gemma4Translator(
                base_url=gemma4_cfg["url"], system_prompt=gemma4_cfg["prompt"],
                np=gemma4_cfg["np"], max_tokens=gemma4_cfg["n_predict"],
                cache=cache, log=self.log, on_progress=on_progress,
            )
        elif api_key:
            # engine == "google" и введён ключ -> официальный Cloud Translation
            # API (кэш общий с бесплатным Google: перевод тот же по смыслу, и
            # так ключом можно «добить» строки, на которых бесплатный
            # эндпоинт упёрся в лимит).
            engine_titles["google"] = tr("Google Cloud Translation (по ключу API)")
            self.log(tr("Google: используется официальный API по введённому ключу."))
            translator = google_api_translate.GoogleApiTranslator(
                api_key=api_key, src=src_code, dest=dest_code, cache=cache,
                log=self.log, on_progress=on_progress,
                delay=batch_delay, batch_items=batch_items,
                speaker_join=self.settings.get("google_speaker_join"),
            )
        else:
            translator = gtranslate.CachedTranslator(
                src=src_code, dest=dest_code, cache=cache,
                log=self.log, on_progress=on_progress,
                delay=batch_delay, batch_items=batch_items, unfit=unfit,
                speaker_join=self.settings.get("google_speaker_join"),
            )
        self.translator = translator

        total_stats = {"translated": 0, "skipped": 0, "failed": 0, "nothing_to_translate": 0}

        # Строки, правленные вручную в «Редакторе переводов», не
        # перезаписываются никогда (даже при галочке «Перезаписывать...»);
        # то же для строк, отмеченных «Перевод не требуется».
        manual = editor_store.load_protected(lang_dir)
        for rel, keys in self._system_protected.items():
            manual.setdefault(rel, set()).update(keys)

        def protected_for(path):
            return manual.get(editor_store.rel_of(lang_dir, path))

        # --- Режим «Учитывать пол говорящего»: в запрос добавляется имя говорящего из
        # define ... = Character(...). Gemma 4 / Translate Gemma («жёсткое») получают
        # «Имя: текст» построчно; Google, DeepL и LibreTranslate — реплики одного
        # говорящего вместе (см. speaker_mixin.py). ----------------------
        key_fn = resolve_fn = None
        speaker_cfg = gemma4_cfg if (gemma4_cfg and gemma4_cfg.get("gender")) else gender_cfg
        if speaker_cfg:
            names = {}
            if self.game_dir:
                try:
                    names = character_names.scan_character_names(self.game_dir)
                except Exception as e:
                    self.log(tr("  ОШИБКА при сканировании персонажей: {0}").format(e))
            self.log(tr("Найдено определений персонажей: {0}.").format(len(names)))
            key_fn = translator.key_for
            # Уже переведённые имена персонажей (_character_names.txt) —
            # чтобы срезать их из ответа, даже если в самой реплике есть двоеточие.
            try:
                names_file = os.path.join(lang_dir, character_names.NAMES_FILENAME)
                for e in character_names.parse_names_file(names_file):
                    if e["new"] and e["new"] != e["old"]:
                        translator.add_known_prefix(e["old"], e["new"])
            except Exception as e:
                self.log(tr("  Не удалось прочитать файл имён: {0}").format(e))
            _player_gender = speaker_cfg.get("player_gender", "male")
            if gender_cfg:
                # Онлайн-переводчики: игрок — нейтральная метка-имя (потом срезается).
                _neutral = {"male": "John", "female": "Anna"}

                def resolve_fn(who, _names=names, _g=_player_gender):
                    label = character_names.speaker_label_for_gender(who, _names, _g)
                    if label and label.startswith(character_names.PLAYER_PLACEHOLDER + " ("):
                        return _neutral[_g]
                    return label
            else:
                resolve_fn = lambda who: character_names.speaker_label_for_gender(
                    who, names, _player_gender)

        # --- Фаза 1: читаем все файлы и собираем уникальные строки,
        # которые нужно перевести, чтобы перевести их пачками (несколько
        # строк за один запрос) — это в разы быстрее, чем по одной. -----
        self.log_gap()
        self.log(tr("Читаю файлы и ищу непереведённые строки..."))
        files_lines = {}
        all_needed = set()
        for path in files:
            try:
                lines = project.read_lines(path)
            except Exception as e:
                self.log(tr("  ОШИБКА чтения файла {0}: {1}").format(path, e))
                continue
            files_lines[path] = lines
            all_needed |= core.collect_needed_texts(
                lines, overwrite=overwrite, key_fn=key_fn, resolve_fn=resolve_fn,
                protected=protected_for(path))

        if speaker_cfg and resolve_fn is not None:
            # Какие метки говорящих реально уходят переводчику — чтобы было видно,
            # распознан ли игрок (метка John/Anna) и что получают остальные.
            who_count = {}
            for _lines in files_lines.values():
                for _entry in core.find_translatable(_lines):
                    if _entry['type'] == 'dialogue' and _entry['who']:
                        who_count[_entry['who']] = who_count.get(_entry['who'], 0) + 1
            if who_count:
                self.log(tr("Метки говорящих, которые уходят переводчику (код → метка, строк):"))
                for _who, _n in sorted(who_count.items(), key=lambda kv: -kv[1])[:10]:
                    self.log("  {0} → {1} ({2})".format(_who, resolve_fn(_who) or "—", _n))

        already_cached = sum(1 for t in all_needed if t in cache)
        already_unfit = sum(1 for t in all_needed if t in unfit and t not in cache)
        self.log(
            tr("Найдено уникальных строк для перевода: {0} (из них уже в кэше: {1}).")
            .format(len(all_needed), already_cached)
        )
        if already_unfit:
            self.log(
                tr("Из них помечены непереводимыми для бесплатного Google (по прошлым запускам): {0} — "
                "они пропускаются.").format(already_unfit)
            )
        # Gemma 4 переводит долго (десятки тысяч строк — часы), поэтому для
        # неё перевод идёт ФАЙЛ ЗА ФАЙЛОМ и результат записывается в .rpy
        # сразу после каждого файла, а не после перевода всей игры (иначе
        # при остановке/сбое на середине не остаётся ничего в самих файлах,
        # хотя переводы лежат в кэше). Пакетные движки (Google/DeepL/Libre)
        # быстрые и выигрывают от общих больших пачек, у них схема прежняя.
        incremental = engine == "gemma4"
        aborted = False     # нет соединения с переводчиком: дальше не пытаемся

        def fatal():
            return getattr(translator, "_fatal_error", None)

        if all_needed:
            self.log_gap()
            if incremental:
                self.log(
                    tr("Перевожу построчно, потоков: {0}. Переводы записываются в "
                    "файлы .rpy сразу после обработки каждого файла...")
                    .format(gemma4_cfg["np"])
                )
            else:
                self.log(tr("Перевожу пачками (несколько строк за один запрос)..."))
            # Считаем только то, что реально уйдёт переводчику: строки,
            # уже лежащие в кэше, on_progress не вызывают — если включить
            # их в общее число, полоса прогресса не дойдёт до конца, а
            # прогноз времени будет завышен.
            pending = len(all_needed) - already_cached - already_unfit
            phase1_total["n"] = pending
            if pending > 0:
                self.log_queue.put(("__PHASE1_PROGRESS__", 0, pending))
            if not incremental:
                translator.warm_batch(all_needed)
                if use_cache:
                    save_caches()
                aborted = bool(fatal()) and not self.stop_event.is_set()
                self.log(
                    tr("Пакетный перевод завершён: запросов к {0} — {1} "
                    "(из них пакетных — {2}, ими переведено {3} строк), "
                    "прямо из кэша — {4}.").format(
                        engine_titles[engine],
                        translator.stats["requests"], translator.stats["batch_requests"],
                        translator.stats["batched_lines"], translator.stats["cache_hits"],
                    )
                )

        # --- Фаза 2: расставляем переводы по местам в каждом файле.
        # Благодаря фазе 1 это почти не делает новых сетевых запросов. ---
        total_files = len(files)
        for idx, path in enumerate(files, start=1):
            if self.stop_event.is_set():
                break
            rel = os.path.relpath(path, lang_dir)
            if path not in files_lines:
                if not incremental:
                    self.log_queue.put(("__PHASE2_PROGRESS__", idx, total_files, rel))
                continue
            self.log(tr("Обрабатываю: {0} [{1}/{2}]").format(rel, idx, total_files))
            try:
                lines = files_lines[path]
                file_stats = {"translated": 0, "skipped": 0, "failed": 0, "nothing_to_translate": 0}
                if incremental:
                    # Переводим строки ЭТОГО файла (параллельно, в -np потоков)
                    # и тут же расставляем их по местам. Если нажали
                    # «Остановить», всё, что успело перевестись, всё равно
                    # записывается в файл (из кэша), а не пропадает.
                    file_needed = core.collect_needed_texts(
                        lines, overwrite=overwrite, key_fn=key_fn, resolve_fn=resolve_fn,
                        protected=protected_for(path))
                    file_progress.update(
                        done=0, total=len([t for t in file_needed if t not in cache]),
                        t=time.monotonic(), tokens=getattr(translator, "tokens_total", 0) or 0)
                    translator.warm_batch(file_needed)
                    if fatal() and not self.stop_event.is_set():
                        aborted = True
                silent = aborted or (incremental and self.stop_event.is_set())
                new_lines = core.process_lines(
                    lines, translator, overwrite=overwrite, stats=file_stats,
                    log=(lambda m: None) if silent else self.log,
                    file_name=rel, key_fn=key_fn, resolve_fn=resolve_fn,
                    protected=protected_for(path),
                )
                if file_stats["translated"] > 0:
                    project.write_lines(path, new_lines)
                if silent:
                    # После «Остановить» или обрыва связи оставшиеся строки не переведены
                    # не из-за сбоя самой строки — в «не удалось» не считаем и в журнал не пишем.
                    file_stats["failed"] = 0
                total_stats["translated"] += file_stats["translated"]
                total_stats["skipped"] += file_stats["skipped"]
                total_stats["failed"] += file_stats["failed"]
                total_stats["nothing_to_translate"] += file_stats["nothing_to_translate"]
                self.log(
                    tr("  переведено: {0}, пропущено (уже переведено): {1}{2}").format(
                        file_stats["translated"], file_stats["skipped"],
                        tr(", НЕ УДАЛОСЬ: {0}").format(file_stats["failed"])
                        if file_stats["failed"] else "",
                    )
                )
            except Exception as e:
                self.log(tr("  ОШИБКА при обработке файла {0}: {1}").format(rel, e))

            if use_cache:
                save_caches()

            if aborted and incremental:
                break

            if not incremental:
                self.log_queue.put(("__PHASE2_PROGRESS__", idx, total_files, rel))
            else:
                self.log(tr("  файл {0} из {1} готов").format(idx, total_files))

        self.log("")
        if aborted:
            self.log(
                tr("Перевод прерван из-за ошибки соединения с переводчиком (см. сообщение выше). "
                "Всё уже переведённое сохранено; после устранения проблемы запустите перевод ещё раз.")
            )
            return
        if self.stop_event.is_set():
            self.log(tr("Остановлено пользователем."))
        self.log(
            tr("Готово. Всего переведено строк: {0}, пропущено: {1}, "
            "не удалось перевести: {2}, без переводимого текста (только "
            "теги — пропущены): {3}, запросов к переводчику ({4}): {5} "
            "(из них пакетных: {6}, переведено ими строк: {7}), взято из кэша прошлых "
            "запусков: {8}, срабатываний ограничения скорости: {9}, ошибок "
            "перевода: {10}.").format(
                total_stats["translated"], total_stats["skipped"],
                total_stats["failed"], total_stats["nothing_to_translate"],
                engine_titles[engine],
                translator.stats["requests"], translator.stats["batch_requests"],
                translator.stats["batched_lines"], already_cached,
                translator.stats["rate_limit_hits"], translator.stats["errors"],
            )
        )
        if total_stats["failed"] > 0 and not self.stop_event.is_set():
            self.log(
                tr("{0} строк(и) остались непереведёнными (см. пометки "
                "«Не удалось перевести» выше) — обычно это значит, что "
                "переводчик вернул ответ с повреждённым тегом/подстановкой "
                "внутри, и программа сознательно не стала его использовать, "
                "чтобы не сломать игру. Такие строки не запоминаются как "
                "«готовые» и будут снова предложены к переводу при "
                "следующем запуске — просто запустите перевод ещё раз "
                "(при необходимости — с другим движком).")
                .format(total_stats["failed"])
            )
        if translator.stats["rate_limit_hits"] > 0:
            self.log(
                tr("Сервис перевода несколько раз ограничивал скорость — это "
                "нормально при большом количестве строк для бесплатного "
                "сервиса. Программа сама притормаживала запросы. Уже "
                "переведённые строки сохранены в кэш — если что-то "
                "осталось непереведённым, просто запустите перевод ещё "
                "раз (лучше через какое-то время), и он продолжит с того "
                "места, на котором лимит был исчерпан.")
            )
        self.log(
            tr("Не забудьте протестировать игру и вручную поправить неудачные "
            "автопереводы — машинный перевод не идеален, особенно для имён, "
            "шуток и игровых терминов.")
        )
        self.prepare_report(lang_dir, {
            "translated": total_stats["translated"], "skipped": total_stats["skipped"],
            "failed": total_stats["failed"], "errors": translator.stats.get("errors", 0),
            "requests": translator.stats.get("requests", 0),
        })

    # ------------------------------------------------------------------
    # Фоновый поток перевода — Translate Gemma (контекстный, по файлам
    # параллельно, без общего кэша — см. обсуждение в handoff-документе)
    # ------------------------------------------------------------------
    def run_translate_gemma(self, *args, **kwargs):
        """Обёртка над _worker_gemma_impl — то же, что _worker: ошибка
        попадает в журнал, кнопки разблокируются при любом исходе."""
        try:
            self.fix_tl_ids(os.path.basename(os.path.normpath(args[0])))
            self._apply_system_translations(args[0], args[1], args[2])
            self._worker_gemma_impl(*args, **kwargs)
        except Exception:
            if self.stop_event is not None:
                self.stop_event.set()
            self.log("")
            self.log(
                tr("НЕОЖИДАННАЯ ОШИБКА в работе переводчика — перевод остановлен. "
                "Подробности (пришлите их, если ошибка повторяется):\n{0}")
                .format(traceback.format_exc())
            )
        finally:
            self.log_queue.put("__DONE__")

    def _worker_gemma_impl(self, lang_dir, files, overwrite, gemma_url, gemma_np, n_predict,
                           context_prompt=None, no_context_prompt=None):
        # Ставится при первой же ошибке соединения: все потоки останавливаются,
        # в журнале остаётся одно сообщение (а не «Не удалось перевести» по каждой строке).
        fatal_event = threading.Event()
        speaker_format = self.settings.get("gemma_speaker_format", "label")

        # --- Словарь "код персонажа -> настоящее имя" собирается ОДИН
        # раз перед началом перевода — дальше только читается, поэтому
        # безопасно использовать из нескольких потоков одновременно. ----
        names = {}
        if self.game_dir:
            self.log(
                tr("Сканирую game/ на определения персонажей "
                "(define ... = Character(...))...")
            )
            try:
                names = character_names.scan_character_names(self.game_dir)
            except Exception as e:
                self.log(tr("  ОШИБКА при сканировании персонажей: {0}").format(e))
            self.log(tr("Найдено определений персонажей: {0}.").format(len(names)))
        else:
            self.log(
                tr("Папка game не определена — имена персонажей резолвиться "
                "не будут (в RULES попадёт код персонажа как есть).")
            )

        def resolve_speaker(who):
            return character_names.resolve_speaker_name(who, names)

        stats_lock = threading.Lock()
        total_stats = {"translated": 0, "skipped": 0, "failed": 0, "nothing_to_translate": 0}
        engine_stats = {"errors": 0, "requests": 0}
        files_done = {"n": 0}
        total_files = len(files)

        # --- Общее число строк к переводу: нужно для полосы прогресса и
        # прогноза времени («Времени до завершения»). Считаем заранее по
        # тем же правилам, по которым потом идёт сам перевод
        # (core.count_pending), поэтому число совпадает с реальным
        # количеством обращений к модели. -------------------------------
        manual = editor_store.load_protected(lang_dir)
        for rel, keys in self._system_protected.items():
            manual.setdefault(rel, set()).update(keys)

        def protected_for(path):
            return manual.get(editor_store.rel_of(lang_dir, path))

        total_lines = 0
        for path in files:
            try:
                total_lines += core.count_pending(
                    project.read_lines(path), overwrite=overwrite, protected=protected_for(path))
            except Exception:
                pass  # ошибку чтения этого файла честно покажет сам перевод ниже
        self.log(tr("Строк к переводу: {0}.").format(total_lines))

        lines_lock = threading.Lock()
        lines_done = {"n": 0}
        if total_lines > 0:
            self.log_queue.put(("__PHASE1_PROGRESS__", 0, total_lines))

        def on_line_done():
            # put() внутри блокировки — чтобы счётчик, приходящий в окно из
            # разных потоков, никогда не шёл назад (5, 4, 6...).
            with lines_lock:
                lines_done["n"] += 1
                self.log_queue.put(("__PHASE1_PROGRESS__", lines_done["n"], total_lines))

        def translate_one_file(path):
            rel = os.path.relpath(path, lang_dir)
            if self.stop_event.is_set() or fatal_event.is_set():
                return
            self.log(tr("Начинаю: {0}").format(rel))

            # Свой экземпляр движка на каждый файл/поток — translate_line()
            # не потокобезопасен по .stats, а общий стоп-флаг всё равно
            # передаётся всем экземплярам, так что "Остановить" действует
            # сразу на все потоки.
            translator = translate_gemma.GemmaTranslator(
                base_url=gemma_url, max_tokens=n_predict, log=self.log,
                stop_event=self.stop_event,
                context_prompt=context_prompt, no_context_prompt=no_context_prompt,
                fatal_event=fatal_event, speaker_format=speaker_format,
            )

            def translate_and_count(prev_source, prev_translation, protected, rules_name,
                                    previous_name=None):
                try:
                    return translator.translate_line(
                        prev_source, prev_translation, protected, rules_name, previous_name
                    )
                finally:
                    # Считаем и неудачные строки — для прогноза важно,
                    # сколько строк уже ОБРАБОТАНО, а не только успешно.
                    on_line_done()

            try:
                lines = project.read_lines(path)
            except Exception as e:
                self.log(tr("  ОШИБКА чтения файла {0}: {1}").format(rel, e))
                return

            file_stats = {"translated": 0, "skipped": 0, "failed": 0, "nothing_to_translate": 0}
            try:
                new_lines = core.process_lines_contextual(
                    lines, translate_and_count, resolve_speaker,
                    overwrite=overwrite, stats=file_stats,
                    log=(lambda m: None if (self.stop_event.is_set() or fatal_event.is_set())
                         else self.log(m)),
                    file_name=rel, protected=protected_for(path),
                )
                if file_stats["translated"] > 0:
                    project.write_lines(path, new_lines)
                if self.stop_event.is_set() or fatal_event.is_set():
                    file_stats["failed"] = 0   # остановка или обрыв связи — не сбой перевода
            except Exception as e:
                self.log(tr("  ОШИБКА при обработке файла {0}: {1}").format(rel, e))

            with stats_lock:
                for k in total_stats:
                    total_stats[k] += file_stats.get(k, 0)
                engine_stats["errors"] += translator.stats.get("errors", 0)
                engine_stats["requests"] += translator.stats.get("requests", 0)
                files_done["n"] += 1
                n = files_done["n"]
            self.log(
                tr("Готово [{0}/{1}]: {2} — переведено: {3}, пропущено: {4}{5}").format(
                    n, total_files, rel, file_stats["translated"], file_stats["skipped"],
                    tr(", НЕ УДАЛОСЬ: {0}").format(file_stats["failed"])
                    if file_stats["failed"] else "",
                )
            )

        self.log(
            tr("Запускаю перевод {0} файлов, потоков: {1}...").format(total_files, gemma_np)
        )
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, gemma_np)) as executor:
            list(executor.map(translate_one_file, files))

        self.log("")
        if fatal_event.is_set():
            self.log(
                tr("Перевод прерван из-за ошибки соединения с переводчиком (см. сообщение выше). "
                "Всё уже переведённое сохранено; после устранения проблемы запустите перевод ещё раз.")
            )
            return
        if self.stop_event.is_set():
            self.log(tr("Остановлено пользователем."))
        self.log(
            tr("Готово. Всего переведено строк: {0}, пропущено: {1}, не "
            "удалось перевести: {2}, без переводимого текста (только "
            "теги — пропущены): {3}.").format(
                total_stats["translated"], total_stats["skipped"],
                total_stats["failed"], total_stats["nothing_to_translate"],
            )
        )
        if total_stats["failed"] > 0:
            self.log(
                tr("{0} строк(и) остались непереведёнными — Translate Gemma "
                "не ответила или повредила защищённый маркер (тег/"
                "подстановку). Такие строки не запоминаются как «готовые» "
                "и будут снова найдены при следующем запуске.").format(
                    total_stats["failed"]
                )
            )
        self.log(
            tr("Не забудьте протестировать игру и вручную поправить неудачные "
            "автопереводы — машинный перевод не идеален, особенно для имён, "
            "шуток и игровых терминов.")
        )
        self.prepare_report(lang_dir, {
            "translated": total_stats["translated"], "skipped": total_stats["skipped"],
            "failed": total_stats["failed"], "errors": engine_stats["errors"],
            "requests": engine_stats["requests"],
        })
