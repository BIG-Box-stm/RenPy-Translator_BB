# -*- coding: utf-8 -*-
"""
renpy_save_core — ядро редактора сохранений Ren'Py (без GUI, только стандартная библиотека).

Что внутри
  * загрузка/запись .save (ZIP с pickle) и persistent;
  * безопасный Unpickler: код из сохранения не выполняется, классы игры заменяются заглушками;
  * поиск сохранений в папке игры (ручные / авто / быстрые);
  * доступ к значениям по «пути» (набор ключей от корня) — get/set/remove_by_path;
  * история правок: что было до редактирования, откат, учёт перезаписи значений игрой.
"""
import builtins
import io
import json
import os
import pickle
import re
from i18n import tr
import shutil
import struct
import sys
import traceback
import zipfile
import zlib
from collections import namedtuple

sys.setrecursionlimit(20000)

# ---------------------------------------------------------------------------
#  Папка данных редактора (история правок, пользовательские правила и т.д.)
# ---------------------------------------------------------------------------
DATA_DIR = None


def set_data_dir(path):
    """Можно вызвать из основной программы, чтобы хранить данные в её папке."""
    global DATA_DIR
    DATA_DIR = path


def get_data_dir():
    d = DATA_DIR or os.path.join(os.path.expanduser("~"), ".renpy_save_editor")
    os.makedirs(d, exist_ok=True)
    return d


# ---------------------------------------------------------------------------
#  Pickle: безопасная загрузка и запись
# ---------------------------------------------------------------------------
SAFE_MODULES = {
    "collections", "datetime", "copyreg", "_codecs", "codecs",
    "decimal", "fractions", "random", "_random",
}
SAFE_BUILTINS = {
    "set", "frozenset", "list", "dict", "tuple", "int", "float", "complex",
    "str", "bytes", "bytearray", "object", "slice", "range", "bool",
}
PY2_BUILTIN_MAP = {"unicode": "str", "long": "int", "basestring": "str"}


class StubMixin:
    _rp_stub = True
    _rp_module = "?"
    _rp_name = "?"


class StubObject(StubMixin):
    """Заглушка для произвольного класса игры: хранит атрибуты как есть."""

    def __init__(self, *args, **kwargs):
        if args:
            self.__dict__["_rp_args"] = args

    def __setstate__(self, state):
        if (isinstance(state, tuple) and len(state) == 2
                and (state[0] is None or isinstance(state[0], dict))
                and (state[1] is None or isinstance(state[1], dict))):
            d, s = state
            if d:
                self.__dict__.update(d)
            if s:
                self.__dict__.update(s)
                self.__dict__["_rp_slots"] = tuple(s.keys())
        elif isinstance(state, dict):
            self.__dict__.update(state)
        else:
            self.__dict__["_rp_raw_state"] = state

    def __getstate__(self):
        d = self.__dict__
        if "_rp_raw_state" in d:
            return d["_rp_raw_state"]
        pub = {k: v for k, v in d.items() if not k.startswith("_rp_")}
        slots = d.get("_rp_slots")
        if slots:
            s = {k: pub.pop(k) for k in slots if k in pub}
            return (pub or None, s)
        return pub or None

    # Страховка для классов игры/движка, которые на самом деле наследуют
    # list/dict, но не известны программе (pickle заполняет их через
    # APPEND(S)/SETITEMS). Элементы складываем в скрытые поля и при
    # сохранении записываем обратно, чтобы ничего не потерять.
    def append(self, item):
        self.__dict__.setdefault("_rp_listitems", []).append(item)

    def extend(self, items):
        self.__dict__.setdefault("_rp_listitems", []).extend(items)

    def __setitem__(self, key, value):
        self.__dict__.setdefault("_rp_dictitems", []).append((key, value))

    def __reduce_ex__(self, proto):
        d = self.__dict__
        args = d.get("_rp_args")
        listitems = d.get("_rp_listitems")
        dictitems = d.get("_rp_dictitems")
        if listitems is not None or dictitems is not None:
            return (self.__class__, tuple(args or ()), self.__getstate__(),
                    iter(listitems) if listitems is not None else None,
                    iter(dictitems) if dictitems is not None else None)
        if args:
            return (self.__class__, args, self.__getstate__())
        return object.__reduce_ex__(self, proto)


class StubList(StubMixin, list):
    pass


class StubDict(StubMixin, dict):
    pass


class StubSet(StubMixin, set):
    def __setstate__(self, state):
        if isinstance(state, tuple) and state and isinstance(state[0], (dict, set, list, tuple)):
            self.update(state[0])
        elif isinstance(state, dict):
            self.__dict__.update(state)

    def __reduce__(self):
        return (self.__class__, (list(self),), self.__dict__ or None)


_stub_cache = {}


def make_stub(module, name):
    key = (module, name)
    cls = _stub_cache.get(key)
    if cls is None:
        base = StubObject
        if name in ("RevertableList", "StackSummary"):
            base = StubList
        elif name == "RevertableDict":
            base = StubDict
        elif name == "RevertableSet":
            base = StubSet
        cls = type(name, (base,), {
            "_rp_module": module, "_rp_name": name, "__module__": module,
        })
        _stub_cache[key] = cls
    return cls


class RenpyUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if module == "__builtin__":
            module = "builtins"
            name = PY2_BUILTIN_MAP.get(name, name)
        elif module == "copy_reg":
            module = "copyreg"
        if module == "builtins":
            if name in SAFE_BUILTINS:
                return getattr(builtins, name)
            return make_stub(module, name)
        if module in SAFE_MODULES:
            try:
                return super().find_class(module, name)
            except Exception:
                pass
        return make_stub(module, name)


class RenpyPickler(pickle._Pickler):
    """Чистый-Python Pickler: умеет записывать классы-заглушки как GLOBAL."""

    def save_global(self, obj, name=None):
        if isinstance(obj, type) and getattr(obj, "_rp_stub", False):
            mod, nm = obj._rp_module, obj._rp_name
            if self.proto >= 4:
                self.save(mod)
                self.save(nm)
                self.write(pickle.STACK_GLOBAL)
            else:
                self.write(pickle.GLOBAL + mod.encode("utf-8") + b"\n"
                           + nm.encode("utf-8") + b"\n")
            self.memoize(obj)
            return
        super().save_global(obj, name)


def load_pickle(data):
    try:
        return RenpyUnpickler(io.BytesIO(data), encoding="utf-8").load()
    except UnicodeDecodeError:
        return RenpyUnpickler(io.BytesIO(data), encoding="latin1").load()


def dump_pickle(obj, proto=2):
    buf = io.BytesIO()
    RenpyPickler(buf, proto).dump(obj)
    return buf.getvalue()


def detect_proto(data):
    if data[:1] == b"\x80" and len(data) > 1:
        return min(data[1], pickle.HIGHEST_PROTOCOL)
    return 2


# ---------------------------------------------------------------------------
#  Работа с деревом значений
# ---------------------------------------------------------------------------
EDITABLE_TYPES = (bool, int, float, str, type(None))
TYPES = ["int", "float", "str", "bool", "None"]
_SEQ = (list, tuple, set, frozenset)


def is_editable(o):
    return type(o) in EDITABLE_TYPES


def is_container(o):
    return isinstance(o, (dict, list, tuple, set, frozenset, StubObject))


def iter_children(obj):
    if isinstance(obj, dict):
        return list(obj.items())
    if isinstance(obj, (list, tuple)):
        return list(enumerate(obj))
    if isinstance(obj, (set, frozenset)):
        return list(enumerate(sorted(obj, key=repr)))
    if isinstance(obj, StubObject):
        return [(k, v) for k, v in obj.__dict__.items() if not k.startswith("_rp_")]
    return []


def has_children(obj):
    if isinstance(obj, (dict, list, tuple, set, frozenset)):
        return len(obj) > 0
    if isinstance(obj, StubObject):
        return any(not k.startswith("_rp_") for k in obj.__dict__)
    return False


def type_name(o):
    if o is None:
        return "None"
    return getattr(type(o), "_rp_name", None) or type(o).__name__


def describe(o):
    if o is True:
        return "✔ True"
    if o is False:
        return "✘ False"
    if isinstance(o, (dict, list, tuple, set, frozenset)):
        return tr("{0} эл.").format(len(o))
    if isinstance(o, StubObject):
        return tr("{0} атриб.").format(len(iter_children(o)))
    s = repr(o)
    return s if len(s) <= 200 else s[:200] + "…"


def parse_value(tname, text):
    if tname == "int":
        return int(text.strip())
    if tname == "float":
        return float(text.strip().replace(",", "."))
    if tname == "bool":
        t = text.strip().lower()
        if t in ("true", "1", "yes", "да", "истина"):
            return True
        if t in ("false", "0", "no", "нет", "ложь"):
            return False
        raise ValueError("Для bool введите True или False")
    if tname == "None":
        return None
    return text


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def value_sort_key(o):
    if isinstance(o, (bool, int, float)):
        try:
            return (0, float(o), "")
        except OverflowError:
            return (0, float("inf"), "")
    if o is None:
        return (1, 0.0, "")
    if isinstance(o, str):
        return (2, 0.0, o.lower())
    if is_container(o):
        return (3, float(len(iter_children(o))), "")
    return (4, 0.0, type_name(o))


def same_val(a, b):
    """Строгое сравнение: True != 1, 1 != 1.0; NaN равен NaN."""
    if type(a) is not type(b):
        return False
    if isinstance(a, float) and a != a and b != b:
        return True
    return a == b


# ---- пути -----------------------------------------------------------------
class ReprKey:
    """Ключ необычного типа, восстановленный из JSON (сопоставляется по repr)."""

    def __init__(self, r):
        self.r = r


def enc_key(k):
    return k if type(k) in (str, int) else {"r": repr(k)}


def dec_key(j):
    return ReprKey(j["r"]) if isinstance(j, dict) else j


def path_key(path):
    return json.dumps([enc_key(k) for k in path], ensure_ascii=False)


def find_key(container, k):
    if isinstance(k, ReprKey):
        for kk, _ in iter_children(container):
            if repr(kk) == k.r:
                return kk
        raise KeyError(k.r)
    return k


def get_child(c, key):
    if isinstance(c, (dict, list, tuple)):
        return c[key]
    if isinstance(c, (set, frozenset)):
        return sorted(c, key=repr)[key]
    if isinstance(c, StubObject):
        return c.__dict__[key]
    raise KeyError(key)


def replace_child(c, key, new):
    """Заменяет элемент; для неизменяемых контейнеров возвращает новый объект."""
    if isinstance(c, (dict, list)):
        c[key] = new
        return c
    if isinstance(c, tuple):
        lst = list(c)
        lst[key] = new
        try:
            return type(c)(*lst) if hasattr(c, "_fields") else tuple(lst)
        except Exception:
            return tuple(lst)
    if isinstance(c, (set, frozenset)):
        old = sorted(c, key=repr)[key]
        if isinstance(c, set):
            c.discard(old)
            c.add(new)
            return c
        return frozenset((set(c) - {old}) | {new})
    if isinstance(c, StubObject):
        c.__dict__[key] = new
        return c
    raise TypeError("Нельзя изменить элемент типа %s" % type(c).__name__)


def remove_child(c, key):
    if isinstance(c, (dict, list)):
        del c[key]
        return c
    if isinstance(c, tuple):
        return tuple(x for i, x in enumerate(c) if i != key)
    if isinstance(c, (set, frozenset)):
        old = sorted(c, key=repr)[key]
        if isinstance(c, set):
            c.discard(old)
            return c
        return frozenset(set(c) - {old})
    if isinstance(c, StubObject):
        del c.__dict__[key]
        return c
    raise TypeError("Нельзя удалить элемент типа %s" % type(c).__name__)


def get_by_path(obj, path):
    for k in path:
        obj = get_child(obj, find_key(obj, k))
    return obj


def set_by_path(obj, path, value):
    """Меняет значение по пути. Возвращает (возможно новый) корневой объект."""
    key = find_key(obj, path[0])
    if len(path) == 1:
        new_child = value
    else:
        new_child = set_by_path(get_child(obj, key), path[1:], value)
    return replace_child(obj, key, new_child)


def remove_by_path(obj, path):
    key = find_key(obj, path[0])
    if len(path) == 1:
        return remove_child(obj, key)
    new_child = remove_by_path(get_child(obj, key), path[1:])
    return replace_child(obj, key, new_child)


# ---------------------------------------------------------------------------
#  Документ сохранения
# ---------------------------------------------------------------------------
class SaveDocument:
    def __init__(self):
        self.path = None
        self.kind = None         # "save" | "persistent"
        self.entries = None      # [(имя, байты)] для .save
        self.proto = 2
        self.payload = None
        self.root_obj = None

    @classmethod
    def open(cls, path):
        with open(path, "rb") as f:
            raw = f.read()
        doc = cls()
        doc.path = path
        if zipfile.is_zipfile(io.BytesIO(raw)):
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                doc.entries = [(i.filename, z.read(i.filename)) for i in z.infolist()]
            names = dict(doc.entries)
            if "log" not in names:
                raise ValueError("В архиве нет файла 'log' — это не сохранение Ren'Py.")
            data, doc.kind = names["log"], "save"
        else:
            try:
                data = zlib.decompress(raw)
            except zlib.error:
                raise ValueError("Файл не похож ни на .save (ZIP), ни на persistent.")
            doc.kind = "persistent"
        doc.proto = detect_proto(data)
        doc.payload = load_pickle(data)
        p = doc.payload
        if (doc.kind == "save" and isinstance(p, tuple) and len(p) == 2
                and isinstance(p[0], dict)):
            doc.root_obj = p[0]
        else:
            doc.root_obj = p
        return doc

    def set_root(self, new_root):
        """Нужно только если корень был неизменяемым и пересобран."""
        p = self.payload
        if (self.kind == "save" and isinstance(p, tuple) and len(p) == 2
                and p[0] is self.root_obj):
            self.payload = (new_root,) + tuple(p[1:])
        else:
            self.payload = new_root
        self.root_obj = new_root

    def meta(self):
        ed = dict(self.entries or [])
        info = {}
        if "json" in ed:
            try:
                for k, v in json.loads(ed["json"].decode("utf-8", "replace")).items():
                    if isinstance(v, (str, int, float)) and len(str(v)) < 80:
                        info[k] = v
            except Exception:
                pass
        ver = ed.get("renpy_version")
        return {
            "renpy_version": ver.decode("utf-8", "replace").strip() if ver else None,
            "info": info,
            "screenshot": ed.get("screenshot.png"),
            "signed": "signatures" in ed,
        }

    def to_bytes(self):
        data = dump_pickle(self.payload, self.proto)
        if self.kind == "save":
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                for name, blob in self.entries:
                    if name == "signatures":      # подпись станет недействительной
                        continue
                    z.writestr(name, data if name == "log" else blob)
            return out.getvalue()
        return zlib.compress(data)

    def write(self, path=None):
        path = path or self.path
        blob = self.to_bytes()
        if os.path.exists(path) and not os.path.exists(path + ".bak"):
            shutil.copy2(path, path + ".bak")
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(blob)
        os.replace(tmp, path)
        self.path = path


# ---------------------------------------------------------------------------
#  Поиск сохранений в папке игры
# ---------------------------------------------------------------------------
SaveInfo = namedtuple("SaveInfo", "path name category mtime folder")


def renpy_appdata_dir():
    if sys.platform.startswith("win"):
        return os.path.join(os.environ.get("APPDATA", ""), "RenPy")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/RenPy")
    return os.path.expanduser("~/.renpy")


def _read_rpyc_bytes(path):
    with open(path, "rb") as f:
        data = f.read()
    out = []
    try:
        if data.startswith(b"RENPY RPC2"):
            pos = 10
            while True:
                slot, start, length = struct.unpack("<III", data[pos:pos + 12])
                pos += 12
                if slot == 0:
                    break
                try:
                    out.append(zlib.decompress(data[start:start + length]))
                except zlib.error:
                    pass
        else:
            out.append(zlib.decompress(data))
    except Exception:
        pass
    return b"\n".join(out)


def detect_save_directory(game_dir):
    """Ищет имя папки config.save_directory в %APPDATA%/RenPy (options.rpy/rpyc или по имени игры)."""
    base = os.path.abspath(game_dir)
    app = renpy_appdata_dir()
    if not os.path.isdir(app):
        return None
    existing = [d for d in os.listdir(app) if os.path.isdir(os.path.join(app, d))]
    if not existing:
        return None
    blobs = []
    for g in (os.path.join(base, "game"), base):
        for fn in ("options.rpy", "options.rpyc"):
            p = os.path.join(g, fn)
            if os.path.isfile(p):
                try:
                    if fn.endswith("c"):
                        blobs.append(_read_rpyc_bytes(p))
                    else:
                        with open(p, "rb") as f:
                            blobs.append(f.read())
                except OSError:
                    pass
    for blob in blobs:
        for m in re.finditer(rb"save_directory", blob):
            window = blob[m.end():m.end() + 400]
            for q in re.findall(rb"[\"']([^\"'\r\n]{2,100})[\"']", window):
                name = q.decode("utf-8", "ignore")
                if name in existing:
                    return name
    gname = os.path.basename(base)
    if gname.lower() == "game":
        gname = os.path.basename(os.path.dirname(base))

    def norm(s):
        return re.sub(r"[\W_]+", "", s.lower())

    gn, best, best_len = norm(gname), None, 0
    for d in existing:
        cn = norm(re.sub(r"-\d{6,}$", "", d))
        if cn and gn and (cn in gn or gn in cn) and len(cn) > best_len:
            best, best_len = d, len(cn)
    return best


def find_save_dirs(game_dir):
    base = os.path.abspath(game_dir)
    cands = [os.path.join(base, "game", "saves"), os.path.join(base, "saves")]
    sd = detect_save_directory(base)
    if sd:
        cands.append(os.path.join(renpy_appdata_dir(), sd))
    seen, out = set(), []
    for c in cands:
        k = os.path.normcase(os.path.abspath(c))
        if k in seen or not os.path.isdir(c):
            continue
        seen.add(k)
        out.append(c)
    return out


def classify_save_name(filename):
    n = filename.lower()
    if n.startswith("auto-"):
        return "auto"
    if n.startswith("quick-"):
        return "quick"
    return "manual"


def find_saves(game_dir):
    """Все .save из папок игры, новые сверху."""
    saves = []
    for d in find_save_dirs(game_dir):
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for fn in names:
            if not fn.lower().endswith(".save"):
                continue
            p = os.path.join(d, fn)
            try:
                mt = os.path.getmtime(p)
            except OSError:
                continue
            saves.append(SaveInfo(p, fn, classify_save_name(fn), mt, d))
    saves.sort(key=lambda s: s.mtime, reverse=True)
    return saves


def latest_save(saves, categories):
    best = None
    for s in saves:
        if s.category in categories and (best is None or s.mtime > best.mtime):
            best = s
    return best


def read_preview(path):
    """(png-байты | None, название сохранения из json | '')"""
    png, title = None, ""
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if "screenshot.png" in names:
                png = z.read("screenshot.png")
            if "json" in names:
                try:
                    title = str(json.loads(z.read("json").decode("utf-8", "replace"))
                                .get("_save_name", "") or "")
                except Exception:
                    pass
    except Exception:
        pass
    return png, title


# ---------------------------------------------------------------------------
#  История правок
# ---------------------------------------------------------------------------
class EditHistory:
    """
    Для каждого файла сохранения хранит правки: путь, значение ДО и значение ПОСЛЕ.
    При следующем открытии файла правки сверяются с содержимым (см. reconcile).
    """

    def __init__(self, filename=None):
        self.filename = filename or os.path.join(get_data_dir(), "edit_history.json")
        self.data = {}
        try:
            with open(self.filename, "r", encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    @staticmethod
    def _norm(path):
        return os.path.normcase(os.path.abspath(path))

    def get(self, save_path):
        recs = []
        for r in self.data.get(self._norm(save_path), []):
            try:
                recs.append({"path": tuple(dec_key(k) for k in r["path"]),
                             "orig": r["orig"], "edited": r["edited"]})
            except (KeyError, TypeError):
                continue
        return recs

    def put(self, save_path, records):
        k = self._norm(save_path)
        if records:
            self.data[k] = [{"path": [enc_key(x) for x in r["path"]],
                             "orig": r["orig"], "edited": r["edited"]} for r in records]
        else:
            self.data.pop(k, None)
        self._flush()

    def _flush(self):
        try:
            tmp = self.filename + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False)
            os.replace(tmp, self.filename)
        except OSError:
            pass


def reconcile(root, records):
    """
    Сверяет сохранённые правки с текущим содержимым файла.
      значение == «стало»   → правка на месте, её можно откатить (оставляем);
      значение == «было»    → уже откачена (убираем запись);
      любое другое значение → его изменила игра: оно становится новой базой,
                              запись удаляется (остальные правки не затрагиваются).
    Возвращает (активные_правки, статистика).
    """
    active = []
    st = {"game_changed": 0, "reverted": 0, "missing": 0}
    for r in records:
        try:
            cur = get_by_path(root, r["path"])
        except (KeyError, IndexError, TypeError, AttributeError):
            st["missing"] += 1
            continue
        if same_val(cur, r["edited"]):
            active.append(r)
        elif same_val(cur, r["orig"]):
            st["reverted"] += 1
        else:
            st["game_changed"] += 1
    return active, st
