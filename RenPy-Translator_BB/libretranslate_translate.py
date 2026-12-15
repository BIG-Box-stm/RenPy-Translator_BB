# -*- coding: utf-8 -*-
"""
Клиент локального LibreTranslate (self-hosted, работает офлайн на вашем
компьютере). В отличие от Google, LibreTranslate поддерживает
ОФИЦИАЛЬНУЮ пакетную отправку: можно передать список строк в поле "q",
и сервер вернёт список переводов той же длины и в ТОМ ЖЕ порядке — без
всякого трюка с разделителями.

Про маркеры (теги/подстановки вида {i}, [name] и т.п.): этот файл о них
ничего не знает и знать не должен — их подстановкой и восстановлением
занимается core.protect()/core.restore() ДО того, как текст сюда
попадёт, и ПОСЛЕ того, как отсюда вернётся перевод. Сюда прилетает уже
готовая защищённая строка, и она просто пересылается на сервер как
обычный текст — проверка целостности маркера здесь сознательно не
делается (раньше была, но заметно замедляла перевод, потому что при
любом расхождении пачка бесконечно делилась пополам; сам факт
"переведено/не переведено" всё равно перепроверяется в другом месте
программы).

Документация: https://docs.libretranslate.com/
"""

from i18n import tr
import json
import time
import urllib.error
import urllib.request

import core
from speaker_mixin import SpeakerMixin

DEFAULT_URL = "http://localhost:5000"


class LibreTranslateError(Exception):
    """Базовая ошибка LibreTranslate."""


class LibreTranslateConnectionError(LibreTranslateError):
    """Не удалось подключиться к серверу вообще (не запущен, неверный
    адрес и т.п.) — пытаться дальше бессмысленно."""


class LibreTranslateRequestError(LibreTranslateError):
    """Сервер ответил ошибкой на конкретный запрос (например, слишком
    длинный текст за один раз) — саму пачку стоит попробовать поделить
    на части поменьше."""

    def __init__(self, status, message):
        super().__init__("HTTP {0}: {1}".format(status, message))
        self.status = status


def fetch_languages(base_url, timeout=5):
    """Спрашивает у РАБОТАЮЩЕГО сервера список языков (GET /languages) и
    возвращает {код_языка: множество_кодов_на_которые_можно_перевести}."""
    url = base_url.rstrip("/") + "/languages"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as e:
        raise LibreTranslateConnectionError(
            tr("Не удалось подключиться к LibreTranslate по адресу {0} ({1}).").format(url, e.reason)
        )
    return {item["code"]: set(item.get("targets") or []) for item in data}


def pair_status(base_url, src, dest, timeout=5):
    """Умеет ли запущенный сервер переводить src -> dest. Возвращает
    (True, "") / (False, текст_причины) / (None, "") — если сервер не
    отвечает (тогда решать вызывающему коду; обычная ошибка соединения
    всё равно появится при самом переводе)."""
    try:
        langs = fetch_languages(base_url, timeout)
    except Exception:
        return None, ""
    if src not in langs:
        return False, tr("сервер не загрузил язык «{0}»").format(src)
    if dest not in langs[src]:
        return False, tr("сервер не умеет переводить {0} → {1} (не загружены нужные языки)").format(src, dest)
    return True, ""


def raw_translate_batch(texts, base_url, src, dest, api_key=None, timeout=60):
    """Переводит список строк ОДНИМ запросом (родная пакетная отправка
    LibreTranslate). Возвращает список переводов той же длины и в том же
    порядке, что texts."""
    url = base_url.rstrip("/") + "/translate"
    payload = {
        "q": texts,
        "source": src,
        "target": dest,
        "format": "text",
    }
    if api_key:
        payload["api_key"] = api_key
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        body_text = ""
        try:
            body_text = e.read().decode("utf-8", errors="ignore")
        except Exception:
            pass
        msg = body_text
        try:
            msg = json.loads(body_text).get("error", body_text)
        except Exception:
            pass
        raise LibreTranslateRequestError(e.code, msg)
    except urllib.error.URLError as e:
        raise LibreTranslateConnectionError(
            tr("Не удалось подключиться к LibreTranslate по адресу {0} ({1}). "
            "Убедитесь, что программа LibreTranslate запущена на этом "
            "компьютере и адрес указан верно.").format(url, e.reason)
        )
    data = json.loads(raw)
    result = data.get("translatedText")
    if isinstance(result, str):
        result = [result]
    if not isinstance(result, list) or len(result) != len(texts):
        raise LibreTranslateRequestError(
            200,
            tr("Неожиданный ответ сервера ({0} строк вместо {1}).")
            .format(len(result) if isinstance(result, list) else "?", len(texts)),
        )
    return result


class LibreTranslator(SpeakerMixin):
    """Тот же интерфейс, что у gtranslate.CachedTranslator и
    deepl_translate.DeepLTranslator (вызываемый объект + .stats +
    .stop() + .warm_batch()), чтобы программа могла использовать любой
    из движков перевода одинаково."""

    BASE_DELAY = 0.0        # локальный сервер — задержка обычно не нужна
    RETRY_COOLDOWN = 3.0
    MAX_COOLDOWN = 20.0

    BATCH_ITEMS = 25
    BATCH_CHARS = 6000

    def __init__(self, base_url, src, dest, api_key=None, cache=None,
                 delay=None, retries=3, log=None, on_progress=None,
                 batch_items=None, batch_chars=None):
        self.base_url = (base_url or DEFAULT_URL).strip()
        self.src = src
        self.dest = dest
        self.api_key = api_key or None
        self.cache = cache if cache is not None else {}
        self.delay = delay if delay is not None else self.BASE_DELAY
        self.retries = retries
        self.log = log or (lambda msg: None)
        self.on_progress = on_progress or (lambda: None)
        # batch_items/batch_chars — только настройка размера пачки (поля
        # "Строк в пачке" / соответствующий предел символов в GUI). К
        # маркерам и к их проверке отношения не имеет.
        if batch_items is not None:
            self.BATCH_ITEMS = batch_items
        if batch_chars is not None:
            self.BATCH_CHARS = batch_chars
        self.stats = {
            "requests": 0, "cache_hits": 0, "errors": 0, "rate_limit_hits": 0,
            "batch_requests": 0, "batched_lines": 0,
        }
        self._stopped = False
        self._fatal_error = None
        # Режим «Учитывать пол говорящего»: ключ «Имя: текст» уходит на сервер
        # как есть (LibreTranslate локальный — лишние символы ничего не стоят),
        # а имя потом срезается из перевода.
        self._init_speakers()

    def stop(self):
        self._stopped = True

    def __call__(self, text):
        # Готовое из кэша отдаём и после остановки. Нет перевода — None (а не
        # исходный текст/ключ «Имя: текст», см. комментарий в DeepLTranslator).
        if text in self.cache:
            self.stats["cache_hits"] += 1
            return self._healed(text)
        if self._stopped or self._fatal_error:
            return None
        self._translate_with_split([text])
        return self.cache.get(text)

    @staticmethod
    def _is_usable(source, translated):
        """Годится ли перевод для кэша. Те же проверки, по которым
        core.translate_quoted() потом всё равно отбросит перевод: если такой
        результат записать в кэш, он будет «залипать» — каждый следующий запуск
        брал бы из кэша тот же испорченный перевод и снова не мог бы его
        использовать."""
        if not translated or "\n" in translated or "\r" in translated:
            return False
        if not core.tokens_preserved(source, translated):
            return False
        if core.markers_collapsed(source, translated):
            return False
        if core.looks_truncated(source, translated):
            return False
        return True

    def warm_batch(self, texts):
        pending = [t for t in dict.fromkeys(texts) if t not in self.cache]
        idx = 0
        while idx < len(pending):
            if self._stopped or self._fatal_error:
                return
            batch = []
            total_chars = 0
            while idx < len(pending) and len(batch) < self.BATCH_ITEMS:
                t = pending[idx]
                if batch and total_chars + len(t) > self.BATCH_CHARS:
                    break
                batch.append(t)
                total_chars += len(t)
                idx += 1
            self._translate_with_split(batch)

    def _translate_with_split(self, batch):
        """Переводит пачку; если сервер отклоняет запрос как таковой
        (например, суммарный текст слишком длинный), делит пачку пополам
        и пробует снова — пока не получится или пока не останется по
        одной строке за раз."""
        if not batch or self._stopped or self._fatal_error:
            return
        if self._translate_once(batch) or len(batch) == 1:
            return
        mid = len(batch) // 2
        self._translate_with_split(batch[:mid])
        self._translate_with_split(batch[mid:])

    def _translate_once(self, batch):
        """True — пачка обработана (успешно или после исчерпания
        попыток, оригинал оставлен как есть). False — стоит попробовать
        разделить пачку на части поменьше."""
        cooldown = self.RETRY_COOLDOWN
        for attempt in range(1, self.retries + 1):
            if self._stopped or self._fatal_error:
                return True
            try:
                parts = raw_translate_batch(
                    batch, self.base_url, self.src, self.dest, self.api_key,
                )
                bad = 0
                for src_text, translated in zip(batch, parts):
                    speaker, text = self._split_key(src_text)
                    if speaker:
                        translated = self._strip_name(speaker, text, translated)
                    if not self._is_usable(text, translated):
                        bad += 1          # в кэш не кладём — переведётся заново
                        continue
                    self.cache[src_text] = translated
                if bad:
                    self.log(
                        tr("LibreTranslate вернул повреждённый перевод (теги/подстановки) "
                        "у {0} из {1} строк — они не сохраняются в кэш и будут "
                        "переведены заново при следующем запуске.").format(bad, len(batch))
                    )
                self.stats["requests"] += 1
                if len(batch) > 1:
                    self.stats["batch_requests"] += 1
                    self.stats["batched_lines"] += len(batch)
                for _ in batch:
                    self.on_progress()
                if self.delay:
                    time.sleep(self.delay)
                return True

            except LibreTranslateConnectionError as e:
                self._fatal_error = e
                self.log(str(e))
                return True

            except LibreTranslateRequestError as e:
                if len(batch) > 1:
                    # Скорее всего пачка слишком большая для сервера —
                    # молча пробуем разделить её (см. _translate_with_split).
                    return False
                self.log(
                    tr("Ошибка LibreTranslate (попытка {0}/{1}): {2}.")
                    .format(attempt, self.retries, e)
                )
                time.sleep(cooldown)
                cooldown = min(self.MAX_COOLDOWN, cooldown * 1.7)

            except Exception as e:
                wait = min(1.0 * attempt, 5.0)
                self.log(
                    tr("Ошибка сети LibreTranslate (попытка {0}/{1}): {2}. "
                    "Повтор через {3:.1f} с.").format(attempt, self.retries, e, wait)
                )
                time.sleep(wait)

        self.stats["errors"] += len(batch)
        self.log(
            tr("Не удалось перевести {0} строк через LibreTranslate, оставляю "
            "оригинал.").format(len(batch))
        )
        return True
