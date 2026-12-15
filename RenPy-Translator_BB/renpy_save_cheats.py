# -*- coding: utf-8 -*-
"""
renpy_save_cheats — правила для вкладки «Читы»: какие переменные считать полезными.

Как это работает
  1. Из сохранения берутся числа и флаги (True/False) из store: словари и объекты
     обходятся вглубь, списки/кортежи/строки пропускаются.
  2. Имя переменной разбирается на слова: gold_coins, goldCoins, Gold-Coins → [gold, coins].
     Поддерживаются английские и русские имена.
  3. Слова сравниваются со словарями категорий. Совпадение в имени даёт уверенность
     «точно»; совпадение только в имени родительского словаря — «вероятно».
  4. Технические имена (_имя, debug, seed, volume, timestamp, хэши, огромные числа и т.д.)
     отбрасываются. Числа, не попавшие ни в одну категорию, находятся в группе «Прочие числа».
  5. Контекстные флаги вроде gallery_seen и scene_viewed относятся к «Сюжету и событиям»;
     одиночные seen/viewed без игрового контекста по-прежнему отбрасываются.
  6. Пользовательские правила сохраняются в cheat_rules_user.json и остаются совместимыми
     с прежним форматом файла.
"""
import json
import os
import re
from collections import namedtuple

try:
    from . import renpy_save_core as core
except ImportError:
    import renpy_save_core as core

CATEGORY_ORDER = [
    "money", "resources", "stats", "relations", "story", "progress", "flags", "other"
]
CATEGORY_TITLES = {
    "money": "Деньги",
    "resources": "Ресурсы и предметы",
    "stats": "Характеристики и навыки",
    "relations": "Отношения и симпатия",
    "story": "Сюжет и события (главы, квесты, сцены, галерея)",
    "progress": "Опыт, уровни, очки и игровой прогресс",
    "flags": "Флаги и открытия (вкл/выкл)",
    "other": "Прочие числа (неопознанные)",
}

# exact — слово целиком; stems — начало слова; ancestors — слова родительских
# словарей/объектов. Словари намеренно содержат и английские, и русские варианты:
# русские варианты срабатывают только тогда, когда кириллица действительно есть
# в имени переменной или ключе родительского словаря.
RULES = {
    "money": {
        "exact": {
            "money", "gold", "cash", "coin", "coins", "dollar", "dollars", "euro", "funds",
            "wallet", "balance", "credits", "credit", "bucks", "yen", "rub", "rubles",
            "gems", "gem", "diamonds", "diamond", "silver", "copper", "cents",
            "currency", "wealth", "fortune", "savings", "banknote", "banknotes",
            "platinum", "crystal", "crystals", "shard", "shards", "voucher", "vouchers",
            "premium", "token", "tokens",
            "dengi", "deneg", "zoloto", "monety", "rubli", "bablo",
            "деньги", "денег", "золото", "монеты", "рубли", "руб", "кошелек", "кошелёк",
            "баланс", "валюта", "наличные", "кристаллы", "кристалл", "алмазы", "бабки",
            "сбережения", "кредит", "жетон", "жетоны", "осколок", "осколки", "платина",
        },
        "stems": (
            "money", "coin", "dollar", "wallet", "currenc", "wealth", "fortun", "saving",
            "banknote", "platinum", "crystal", "shard", "voucher", "credit", "деньг",
            "денег", "золот", "монет", "кошел", "наличн", "валют", "сбереж", "кредит",
            "жетон", "оскол", "кристалл",
        ),
        "ancestors": {
            "wallet", "finance", "finances", "bank", "кошелек", "кошелёк", "финансы",
        },
    },
    "resources": {
        "exact": {
            "wood", "stone", "iron", "food", "water", "ore", "wheat", "fuel", "ammo",
            "ammunition", "resources", "resource", "supplies", "supply", "materials",
            "material", "potion", "potions", "herb", "herbs", "scrap", "parts", "medkit",
            "key", "keys", "ticket", "tickets", "gas", "oil", "coal",
            "cloth", "fabric", "leather", "hide", "steel", "fiber", "thread", "wool",
            "bone", "meat", "fish", "mushroom", "bandage", "medicine", "blueprint",
            "ingredient", "ingredients", "component", "components", "recipe", "recipes",
            "rope", "battery", "batteries", "lockpick", "lockpicks", "equipment", "gear",
            "weapon", "weapons", "consumable", "consumables",
            "дерево", "камень", "железо", "еда", "вода", "руда", "ресурсы", "ресурс",
            "припасы", "материалы", "зелье", "зелья", "ключ", "ключи", "билеты",
            "патроны", "топливо", "бензин", "травы", "ткань", "кожа", "сталь", "волокно",
            "нить", "шерсть", "кость", "мясо", "рыба", "гриб", "бинт", "лекарство",
            "чертеж", "чертёж", "ингредиент", "компонент", "рецепт", "веревка", "верёвка",
            "батарея", "отмычка", "снаряжение", "экипировка", "оружие", "расходник",
        },
        "stems": (
            "resourc", "suppl", "ammo", "ресурс", "припас", "материал", "патрон", "топлив",
            "ingredient", "component", "recipe", "blueprint", "lockpick", "consumable",
            "ингредиент", "компонент", "рецепт", "чертеж", "чертёж", "отмычк", "расход",
        ),
        "ancestors": {
            "inventory", "inv", "items", "item", "stock", "storage", "bag", "backpack",
            "resources", "supplies", "рюкзак", "инвентарь", "склад", "предметы", "ресурсы",
        },
    },
    "stats": {
        "exact": {
            "hp", "health", "mana", "mp", "sp", "stamina", "energy", "strength", "dex",
            "dexterity", "agility", "intelligence", "wisdom", "charisma", "luck", "speed",
            "defense", "defence", "attack", "damage", "armor", "armour", "endurance",
            "vitality", "willpower", "perception", "sanity", "morale", "mood", "fatigue",
            "hunger", "thirst", "stress", "fear", "courage", "beauty", "cleanliness",
            "shield", "barrier", "resistance", "accuracy", "precision", "evasion", "dodge",
            "critical", "crit", "stealth", "focus", "concentration", "magic", "magicpower",
            "rage", "block", "parry", "recovery", "regeneration", "immunity", "poisoning",
            "alchemy", "crafting", "cooking", "fishing", "hunting", "lockpicking",
            "persuasion", "survival", "swordsmanship", "archery", "hacking", "speech",
            "здоровье", "хп", "мана", "энергия", "выносливость", "сила", "ловкость",
            "интеллект", "мудрость", "харизма", "удача", "скорость", "защита", "атака",
            "урон", "броня", "рассудок", "мораль", "настроение", "усталость", "голод",
            "жажда", "стресс", "страх", "красота", "чистота", "щит", "барьер", "сопротивление",
            "точность", "меткость", "уклонение", "крит", "скрытность", "концентрация", "магия",
            "ярость", "парирование", "восстановление", "регенерация", "иммунитет", "отравление",
            "алхимия", "ремесло", "кулинария", "рыбалка", "охота", "убеждение", "выживание",
            "фехтование", "стрельба", "красноречие",
        },
        "stems": (
            "health", "stamin", "endur", "strength", "charism", "intellig", "agil", "accur",
            "precision", "evas", "dodg", "critic", "stealth", "concentr", "recover", "regener",
            "immun", "poison", "alchemy", "craft", "cook", "fish", "hunt", "lockpick",
            "persuas", "surviv", "sword", "archer", "hack", "speech", "здоров", "энерг",
            "вынослив", "ловк", "интеллект", "харизм", "настроен", "устал", "сопротив",
            "точн", "метк", "уклон", "скрытн", "концентр", "восстанов", "регенер", "иммун",
            "отравл", "алхим", "ремесл", "кулинар", "рыбал", "охот", "убежден", "убеждён",
            "выжив", "фехтов", "стрельб", "краснореч",
        ),
        "ancestors": {
            "stats", "stat", "skills", "skill", "attributes", "attrs", "attr",
            "характеристики", "навыки", "статы", "атрибуты", "параметры",
        },
    },
    "relations": {
        "exact": {
            "love", "affection", "affinity", "aff", "trust", "friendship", "relationship",
            "relation", "rel", "reputation", "rep", "respect", "lust", "attraction",
            "intimacy", "loyalty", "favor", "favour", "approval", "like", "likes", "bond",
            "romance", "corruption", "submission", "obedience", "jealousy", "arousal",
            "favorability", "attitude", "hostility", "chemistry", "compatibility", "resentment",
            "companionship", "disapproval", "fondness",
            "симпатия", "любовь", "доверие", "репутация", "дружба", "уважение",
            "отношения", "привязанность", "лояльность", "страсть", "влечение",
            "возбуждение", "ревность", "порча", "расположение", "отношение", "враждебность",
            "совместимость", "обида", "товарищество", "одобрение", "неодобрение", "близость",
            "приязнь",
        },
        "stems": (
            "affect", "affin", "relat", "reput", "loyal", "friend", "romanc", "trust", "love",
            "lust", "favorab", "attitud", "hostil", "chemistr", "compatib", "resent", "compan",
            "disapprov", "fond", "симпат", "любов", "довер", "репутац", "отношен", "дружб",
            "уважен", "привязан", "лояльн", "влечен", "располож", "враждеб", "совместим",
            "обид", "товарищ", "одобрен", "близост", "приязн",
        ),
        "ancestors": {
            "relationships", "relations", "affection", "love", "trust", "reputation", "friendship",
            "affinity", "likes", "отношения", "симпатия", "симпатии", "репутация", "дружба",
            "любовь", "доверие",
        },
    },
    "story": {
        "exact": {
            "quest", "quests", "mission", "missions", "objective", "objectives", "chapter",
            "chapters", "episode", "episodes", "stage", "stages", "milestone", "milestones",
            "achievement", "achievements", "completion", "scene", "scenes", "gallery", "galleries",
            "cg", "cgs", "event", "events", "cutscene", "cutscenes", "route", "routes", "ending",
            "endings", "story", "plot", "character", "characters", "location", "locations",
            "photo", "photos", "picture", "pictures", "artwork", "illustration", "illustrations",
            "коллекция", "галерея", "галереи", "сцена", "сцены", "событие", "события", "эпизод",
            "эпизоды", "глава", "главы", "квест", "квесты", "миссия", "миссии", "задание",
            "задания", "цель", "цели", "достижение", "достижения", "маршрут", "маршруты",
            "концовка", "концовки", "сюжет", "персонаж", "персонажи", "локация", "локации",
            "иллюстрация", "иллюстрации", "фото", "картинка", "картинки",
        },
        "stems": (
            "quest", "mission", "objectiv", "chapter", "episod", "mileston", "achiev",
            "scene", "galler", "cutscene", "ending", "story", "plot", "character", "location",
            "illustrat", "квест", "мисси", "задан", "глав", "эпизод", "этап", "достижен",
            "событ", "сцен", "галер", "маршрут", "концов", "сюжет", "персонаж", "локац",
            "иллюстрац",
        ),
        "ancestors": {
            "quest", "quests", "mission", "missions", "objective", "objectives", "chapter", "chapters",
            "episode", "episodes", "stage", "stages", "achievement", "achievements", "scene", "scenes",
            "gallery", "galleries", "cg", "cgs", "event", "events", "cutscene", "cutscenes",
            "route", "routes", "ending", "endings", "story", "plot", "character", "characters",
            "location", "locations", "photo", "photos", "picture", "pictures", "artwork",
            "галерея", "галереи", "сцена", "сцены", "событие", "события", "эпизод", "эпизоды",
            "глава", "главы", "квест", "квесты", "миссия", "миссии", "сюжет", "персонаж",
            "персонажи", "локация", "локации",
        },
    },
    "progress": {
        "exact": {
            "level", "lvl", "exp", "xp", "experience", "points", "score", "rank", "prestige",
            "fame", "day", "days", "progress", "skillpoints", "talents", "perks", "percentage", "percent",
            "round", "rounds", "turn", "turns", "wave", "waves", "floor", "streak", "combo",
            "win", "wins", "loss", "losses", "kill", "kills", "death", "deaths", "collectible",
            "collectibles", "уровень", "лвл", "опыт", "очки", "ранг", "слава", "день", "дни",
            "таланты", "раунд", "раунды", "ход", "ходы", "волна", "волны", "этаж", "серия",
            "победа", "победы", "поражение", "поражения", "убийство", "убийства", "смерть", "смерти",
            "коллекционный", "коллекционные",
        },
        "stems": (
            "experien", "progress", "уровен", "опыт", "percent", "процент", "побед", "поражен", "убийств",
            "смерт", "коллекцион",
        ),
        "ancestors": set(),
    },
    "flags": {
        "exact": {
            "flag", "flags", "unlocked", "unlock", "unlocks", "locked", "completed", "complete",
            "finished", "finish", "done", "met", "found", "learned", "bought", "owned", "owns",
            "cheat", "godmode", "invincible", "enabled", "disabled", "active", "inactive", "available",
            "accepted", "rejected", "passed", "failed", "won", "lost", "discovered", "collected",
            "claimed", "obtained", "activated", "visible", "hidden", "alive", "dead",
            "открыто", "открыт", "разблокировано", "разблокирован", "концовка", "маршрут",
            "пройдено", "завершено", "встретил", "включено", "выключено", "активно", "доступно",
            "принято", "отклонено", "обнаружено", "собрано", "получено", "активировано", "жив",
            "мертв", "мёртв",
        },
        "stems": (
            "unlock", "complet", "finish", "discover", "collect", "claim", "obtain", "activat",
            "enable", "disable", "availab", "accept", "reject", "pass", "fail", "разблок",
            "открыт", "концовк", "заверш", "включ", "выключ", "доступ", "обнаруж", "собран",
            "получен", "активир",
        ),
        "ancestors": set(),
    },
}

# is_/has_/can_/was_/did_ часто обозначают булевы состояния, даже если в конце
# не стоит привычное completed/unlocked. Проверяем только первый токен имени.
BOOLEAN_PREFIXES = {"is", "has", "can", "was", "did"}
BOOLEAN_SUFFIXES = {
    "unlocked", "completed", "finished", "done", "visited", "discovered", "collected",
    "claimed", "obtained", "activated", "enabled", "available", "accepted", "rejected",
    "passed", "failed", "won", "lost", "opened", "closed", "met", "found", "learned",
    "bought", "owned", "alive", "dead", "seen", "viewed", "shown",
}

# Эти слова обычно относятся к техническому состоянию Ren'Py/интерфейсу.
# seen/viewed/shown намеренно вынесены отдельно: они разрешаются только при наличии
# сюжетного контекста (например, gallery_seen, scene_viewed, event_shown).
BLOCK_TOKENS = {
    "debug", "dev", "developer", "test", "tmp", "temp", "cache", "cached", "seed", "rng",
    "random", "rand", "fps", "volume", "vol", "mute", "muted", "music", "sound", "sfx",
    "voice", "channel", "version", "ver", "build", "uuid", "guid", "hash", "index", "idx",
    "pos", "xpos", "ypos", "xalign", "yalign", "zorder", "alpha", "width", "height", "size",
    "color", "colour", "font", "screen", "tooltip", "hover", "cursor", "scroll", "page",
    "slot", "timer", "timestamp", "ctime", "mtime", "tick", "frame", "delay", "dissolve",
    "transition", "history", "rollback", "skip", "auto", "autosave", "afm", "persistent",
    "preferences", "pref", "prefs", "config", "gui", "renpy", "say", "menu", "choice", "save",
    "load", "lang", "language", "locale", "text", "dialogue", "dialog", "last", "prev",
    "previous", "old", "backup", "default", "initial", "start", "mouse", "keyboard", "gamepad",
    "window", "fullscreen", "отладка", "тест", "громкость", "музыка", "звук", "версия", "язык",
    "шрифт", "размер",
}
CONTENT_STATE_TOKENS = {"seen", "viewed", "shown"}

HASHLIKE = re.compile(r"[0-9a-fA-F]{8,}")
MAX_DEPTH = 8
MAX_ABS_VALUE = 1e9          # числа больше (таймстампы, id, хэши) не показываем
MAX_NAME_LEN = 40

CheatItem = namedtuple("CheatItem", "path category confidence value label")

_SPLIT = re.compile(r"[^0-9A-Za-zА-Яа-яЁё]+")
_CAMEL = re.compile(r"(?<=[a-zа-яё])(?=[A-ZА-ЯЁ])")
_WORDS = re.compile(r"[A-Za-zА-Яа-яЁё]+")


def tokenize(name):
    out = []
    for part in _SPLIT.split(str(name)):
        for sub in _CAMEL.sub(" ", part).split():
            out.extend(w.lower() for w in _WORDS.findall(sub))
    return out


class CheatRules:
    def __init__(self, user_file=None):
        self.user_file = user_file or os.path.join(core.get_data_dir(), "cheat_rules_user.json")
        self.user = {"names": {}, "blocked": []}
        try:
            with open(self.user_file, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            self.user["names"] = dict(loaded.get("names", {}))
            self.user["blocked"] = list(loaded.get("blocked", []))
        except (OSError, ValueError, AttributeError):
            pass

    # ---- пользовательские правила -------------------------------------
    def _save(self):
        try:
            with open(self.user_file, "w", encoding="utf-8") as f:
                json.dump(self.user, f, ensure_ascii=False, indent=1)
        except OSError:
            pass

    def add_name(self, category, name):
        """Переменная с точно таким именем всегда относится к категории."""
        name = str(name).lower()
        for lst in self.user["names"].values():
            if name in lst:
                lst.remove(name)
        if name in self.user["blocked"]:
            self.user["blocked"].remove(name)
        self.user["names"].setdefault(category, []).append(name)
        self._save()

    def block(self, name):
        """Переменная с таким именем больше не показывается во вкладке «Читы»."""
        name = str(name).lower()
        for lst in self.user["names"].values():
            if name in lst:
                lst.remove(name)
        if name not in self.user["blocked"]:
            self.user["blocked"].append(name)
        self._save()

    # ---- сопоставление ---------------------------------------------------
    @staticmethod
    def _hit(tokens, rule, key):
        if key == "ancestors":
            return any(t in rule["ancestors"] for t in tokens)
        for t in tokens:
            if t in rule["exact"]:
                return True
            for s in rule["stems"]:
                if t.startswith(s):
                    return True
        return False

    @classmethod
    def _has_story_context(cls, tokens):
        return cls._hit(tokens, RULES["story"], "name")

    @classmethod
    def _is_flag_name(cls, tokens):
        if cls._hit(tokens, RULES["flags"], "name"):
            return True
        if len(tokens) > 1 and tokens[0] in BOOLEAN_PREFIXES:
            return True
        if tokens and tokens[-1] in BOOLEAN_SUFFIXES:
            return True
        return False

    def _match(self, tokens, anc=False):
        # Сюжет проверяется до общего прогресса: chapter/quest/scene должны
        # попадать в отдельную сюжетную категорию, а не в «Прогресс».
        for cat in ("money", "resources", "stats", "relations", "story", "progress"):
            rule = RULES[cat]
            if anc:
                if self._hit(tokens, rule, "ancestors"):
                    return cat
            elif self._hit(tokens, rule, "name"):
                return cat
        return None

    def classify(self, rel, value):
        """rel — путь без корня store; возвращает (категория, уверенность) или None."""
        last = rel[-1]
        lname = last.lower()
        if lname in self.user["blocked"]:
            return None
        for cat, names in self.user["names"].items():
            if lname in names:
                return (cat, "high")
        if len(last) > MAX_NAME_LEN or HASHLIKE.fullmatch(last):
            return None
        if len(last) > 10 and sum(c.isdigit() for c in last) / len(last) > 0.4:
            return None

        toks = tokenize(last)
        if not toks:
            return None
        anc = [t for a in rel[:-1] for t in tokenize(a)]
        all_toks = toks + anc

        # Технические токены в имени или пути блокируют запись. Для seen/viewed/shown
        # сделано контекстное исключение ниже, чтобы не терять галереи и сюжетные сцены.
        if any(t in BLOCK_TOKENS for t in all_toks):
            return None
        content_state = any(t in CONTENT_STATE_TOKENS for t in all_toks)
        story_context = self._has_story_context(all_toks)
        if content_state and not story_context:
            return None

        # armor само по себе обычно означает характеристику защиты, но составные
        # имена armor_item / item_armor и значения внутри inventory — предметы.
        armor_terms = {"armor", "armour"}
        equipment_context = {"item", "items", "equipment", "gear", "inventory", "inv"}
        if armor_terms.intersection(toks) and equipment_context.intersection(all_toks):
            return ("resources", "high")

        if type(value) is bool:
            if story_context:
                return ("story", "high")
            if self._is_flag_name(toks):
                return ("flags", "high")
            return None

        if isinstance(value, float) and (value != value or abs(value) == float("inf")):
            return None
        if abs(value) >= MAX_ABS_VALUE:
            return None

        # Некоторые игры хранят флаги как 0/1 вместо True/False.
        # Ограничиваем это правило строго бинарными значениями и узнаваемыми именами.
        numeric_flag = type(value) in (int, float) and value in (0, 1)
        if numeric_flag and story_context:
            return ("story", "high")
        if numeric_flag and self._is_flag_name(toks):
            return ("flags", "high")

        cat = self._match(toks)
        if cat:
            return (cat, "high")
        cat = self._match(anc, anc=True)
        if cat:
            return (cat, "mid")
        # seen/viewed/shown с родительским сюжетным контекстом также распознаются
        # как сюжетные флаги (например, gallery["seen"] = 1).
        if content_state and story_context:
            return ("story", "mid")
        return ("other", "unknown")

    # ---- обход сохранения -----------------------------------------------
    def scan(self, root_obj, only_roots=("store",), include_unknown=False):
        out = []
        budget = [150000]

        def walk(obj, path, rel_start, depth, seen):
            if depth > MAX_DEPTH or id(obj) in seen:
                return
            seen = seen | {id(obj)}
            for k, v in core.iter_children(obj):
                budget[0] -= 1
                if budget[0] < 0:
                    return
                if not isinstance(k, str) or k.startswith("_"):
                    continue
                p = path + (k,)
                if type(v) in (int, float, bool):
                    res = self.classify(p[rel_start:], v)
                    if res and (res[0] != "other" or include_unknown):
                        out.append(CheatItem(p, res[0], res[1], v, " › ".join(p[rel_start:])))
                elif isinstance(v, (dict, core.StubObject)):
                    walk(v, p, rel_start, depth + 1, seen)

        if only_roots is None:
            walk(root_obj, (), 0, 0, frozenset())
        elif isinstance(root_obj, dict):
            for rk in only_roots:
                sub = root_obj.get(rk)
                if isinstance(sub, (dict, core.StubObject)):
                    walk(sub, (rk,), 1, 0, frozenset())
        return out
