# -*- coding: utf-8 -*-
"""Post-translation checks for generated Ren'Py translation files."""

import os
import re
import subprocess
import sys
from collections import Counter

import core
import renpy_sdk
import project
import editor_store
import rpy_autofix
from i18n import tr


def _issue(kind, severity, path, line, details):
    return {"kind": kind, "severity": severity, "path": path, "line": line,
            "details": details}


def _defined_interpolation_names(game_dir, lang_dir):
    """Names declared as Ren'Py/Python variables, to avoid unwrapping real [vars]."""
    names = set()
    if not game_dir:
        return names
    assignment = re.compile(r"^\s*(?:(?:default|define)\s+)?([A-Za-z_]\w*)\s*=")
    lang_root = os.path.abspath(lang_dir)
    for path in project.find_rpy_files(game_dir):
        try:
            if os.path.commonpath((lang_root, os.path.abspath(path))) == lang_root:
                continue
        except ValueError:
            pass
        try:
            for line in project.read_lines(path):
                match = assignment.match(line)
                if match and match.group(1).isupper():
                    names.add(match.group(1))
        except (OSError, UnicodeError):
            continue
    return names


def repair_critical_translation_issues(lang_dir, game_dir=None, log=None):
    """Remove extra markup and literal-word brackets; revert unsafe results."""
    log = log or (lambda _message: None)
    manual = editor_store.load_protected(lang_dir)
    defined_names = None
    changes = []
    for path in project.find_rpy_files(lang_dir):
        rel = os.path.relpath(path, lang_dir)
        change_start = len(changes)
        try:
            lines = project.read_lines(path)
        except Exception as exc:
            log(tr("Автоисправление пропущено для {0}: {1}").format(rel, exc))
            continue
        protected = manual.get(editor_store.rel_of(lang_dir, path), set())
        out = list(lines)
        file_changed = False
        for entry in core.find_translatable(out):
            if entry["key"] in protected:
                continue
            source = entry["orig_quoted"][1:-1]
            current = entry.get("current_inner", "")
            fixed, tag_order_repaired = rpy_autofix.fix_tag_closing_order(current)
            source_tokens = Counter(core._pieces(source))
            current_tokens = Counter(core._pieces(fixed))
            removed = []
            for token, count in (current_tokens - source_tokens).items():
                replacement = None
                if token.startswith("{") and token.endswith("}"):
                    replacement = token[1:-1]
                elif re.fullmatch(r"\[[A-Z][A-Z0-9_]*\]", token):
                    word = token[1:-1]
                    source_plain = core._RE_PROTECT.sub("", source)
                    literal_in_source = re.search(
                        r"(?<![A-Za-z0-9_])" + re.escape(word) + r"(?![A-Za-z0-9_])",
                        source_plain,
                    )
                    if literal_in_source:
                        if defined_names is None:
                            defined_names = _defined_interpolation_names(game_dir, lang_dir)
                        if word not in defined_names:
                            replacement = word
                if replacement is None:
                    continue
                for _ in range(count):
                    pos = fixed.find(token)
                    if pos < 0:
                        break
                    fixed = fixed[:pos] + replacement + fixed[pos + len(token):]
                    removed.append(token)
            problems = core.tag_problems(source, fixed)
            if tag_order_repaired and Counter(core._pieces(fixed)) == source_tokens:
                order_problem = tr("теги {..} идут в другом порядке")
                problems = [problem for problem in problems if problem != order_problem]
            unbalanced_braces = fixed.count("{") != fixed.count("}")
            if unbalanced_braces:
                problems.append(tr("В переводе не совпадает количество фигурных скобок."))
            critical = bool(problems)
            if problems:
                # This list contains only structural Ren'Py failures: missing,
                # extra or reordered tags/placeholders, broken quote escapes,
                # or unbalanced braces. Content-quality findings are checked
                # elsewhere and never cause a fallback to the original.
                if critical:
                    fixed = source
                    outcome = tr("Перевод заменён оригиналом: после автоисправления остались критические проблемы с тегами или подстановками.")
                else:
                    outcome = tr("Автоисправление не удалось; перевод оставлен без изменений: {0}").format("; ".join(problems))
            elif removed:
                curly = [token for token in removed if token.startswith("{")]
                square = [token for token in removed if token.startswith("[")]
                outcomes = []
                if curly:
                    outcomes.append(tr("Удалены лишние фигурные скобки вокруг: {0}").format(", ".join(curly)))
                if square:
                    outcomes.append(tr("Удалены квадратные скобки вокруг: {0}").format(", ".join(square)))
                outcome = "; ".join(outcomes)
            elif tag_order_repaired:
                outcome = tr("Порядок закрывающих Ren’Py-тегов исправлен.")
            else:
                continue
            if fixed != current or (problems and not critical):
                editor_store._set_inner(out, entry, fixed)
                file_changed = True
                changes.append(_issue("repair", "info", rel,
                                      entry.get("new_line_idx", entry.get("code_line_idx", 0)) + 1,
                                      outcome))
                changes[-1]["fixed"] = not bool(problems)
        if file_changed:
            try:
                if game_dir:
                    import game_patcher
                    backup_root = os.path.dirname(os.path.abspath(game_dir))
                    if game_patcher.backup_files(backup_root, [path], log=log) is None:
                        changes = changes[:change_start]
                        continue
                project.write_lines(path, out)
            except Exception as exc:
                changes = changes[:change_start]
                log(tr("Не удалось записать автоисправления для {0}: {1}").format(rel, exc))
    return changes


def inspect_translation(lang_dir, game_dir=None):
    """Check translated entries using the same conservative parser as the editor."""
    groups = {"critical": [], "structure": [], "review": [], "auto": []}
    totals = {"entries": 0, "empty": 0, "original": 0, "tag": 0,
              "short": 0, "long": 0, "duplicate": 0}
    duplicate_map = {}
    seen_ids = {}
    for path in project.find_rpy_files(lang_dir):
        rel = os.path.relpath(path, lang_dir)
        try:
            lines = project.read_lines(path)
        except Exception as exc:
            groups["critical"].append(_issue("read", "critical", rel, 0, str(exc)))
            continue
        for entry in core.find_translatable(lines):
            totals["entries"] += 1
            original = entry["orig_quoted"][1:-1]
            translated = entry.get("current_inner", "")
            loc = entry.get("new_line_idx", entry.get("code_line_idx", 0)) + 1
            if not translated.strip():
                totals["empty"] += 1
                groups["critical"].append(_issue("empty", "critical", rel, loc, original[:180]))
                continue
            if translated == original:
                totals["original"] += 1
                groups["review"].append(_issue("original", "review", rel, loc, original[:180]))
            problems = core.tag_problems(original, translated)
            if problems:
                totals["tag"] += 1
                groups["critical"].append(_issue("tag", "critical", rel, loc, "; ".join(problems)))
            plain_src = re.sub(r"\{[^{}]*\}|\[[^\[\]]*\]|%[-+#0-9.]*[a-zA-Z]", "", original).strip()
            plain_dst = re.sub(r"\{[^{}]*\}|\[[^\[\]]*\]|%[-+#0-9.]*[a-zA-Z]", "", translated).strip()
            if len(plain_src) >= 12 and len(plain_dst) <= max(2, int(len(plain_src) * 0.25)):
                totals["short"] += 1
                groups["review"].append(_issue("short", "review", rel, loc, translated[:180]))
            if len(plain_src) >= 20 and len(plain_dst) > max(100, len(plain_src) * 4):
                totals["long"] += 1
                groups["review"].append(_issue("long", "review", rel, loc, translated[:180]))
            if translated.strip():
                duplicate_map.setdefault(translated.strip(), []).append((original, rel, loc))
        # Check generated dialogue block IDs against the source location
        # recorded by Ren'Py. Skip blocks with no usable source annotation.
        current_source = None
        for line_no, raw in enumerate(lines, 1):
            loc_match = re.match(r"^\s*#\s*(.+?\.rpym?):(\d+)\s*$", raw.rstrip("\r\n"), re.I)
            if loc_match:
                current_source = (loc_match.group(1).replace("\\", "/"), int(loc_match.group(2)))
            head = re.match(r"^\s*translate\s+\S+\s+(?!strings\b|python\b|style\b)([^\s:]+)\s*:", raw)
            if not head:
                continue
            ident = head.group(1)
            if ident in seen_ids:
                groups["structure"].append(_issue("id_duplicate", "structure", rel, line_no,
                    tr("Идентификатор {0} встречается в нескольких блоках перевода.").format(ident)))
            seen_ids[ident] = rel
            if game_dir and current_source:
                source_rel, source_line = current_source
                if source_rel.lower().startswith("game/"):
                    source_rel = source_rel[5:]
                candidate = os.path.normpath(os.path.join(game_dir, source_rel))
                try:
                    safe_source = os.path.commonpath((os.path.abspath(game_dir), os.path.abspath(candidate))) == os.path.abspath(game_dir)
                except ValueError:
                    safe_source = False
                if safe_source and not os.path.isfile(candidate):
                    groups["structure"].append(_issue("id_missing", "structure", rel, line_no,
                        tr("Исходный файл {0} не найден.").format(source_rel)))
                elif safe_source:
                    try:
                        with open(candidate, "r", encoding="utf-8-sig", errors="replace") as source_file:
                            source_count = sum(1 for _ in source_file)
                    except OSError:
                        source_count = source_line
                    if source_line > source_count:
                        groups["structure"].append(_issue("id_missing", "structure", rel, line_no,
                            tr("Исходный файл {0} не содержит строку {1}.").format(source_rel, source_line)))
    for translated, entries in duplicate_map.items():
        originals = {item[0] for item in entries}
        if len(originals) > 1:
            totals["duplicate"] += 1
            _original, rel, loc = entries[0]
            groups["review"].append(_issue("duplicate", "review", rel, loc,
                                             tr("Одинаковый перевод используется для {0} разных оригиналов.").format(len(originals))))
    return {"groups": groups, "totals": totals}


def run_lint(project_dir, game_dir, lang_dir, program_dir, log=None):
    """Run the installed SDK matching the project's Ren'Py major version."""
    log = log or (lambda _message: None)
    version, _source = renpy_sdk.detect_game_version(project_dir)
    installed = renpy_sdk.installed_sdks(program_dir)
    sdk = renpy_sdk.pick_sdk(installed, version[0]) if version else None
    if not sdk:
        return {"status": "unavailable", "output": tr("Подходящий Ren’Py SDK не найден.")}
    try:
        launcher = renpy_sdk.find_launcher(sdk["path"])
        cmd = ([sys.executable, launcher, project_dir, "lint", "--error-code", "--all-problems"]
               if launcher.lower().endswith(".py") else [launcher, project_dir, "lint", "--error-code", "--all-problems"])
        log(tr("Ren’Py Lint проверяет весь проект; на больших играх это может занять несколько минут."))
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace", timeout=300)
        output = proc.stdout or ""
        lang_rel = os.path.relpath(lang_dir, game_dir).replace("\\", "/").strip("/").lower()
        target = ("game/" + lang_rel + "/").lower()
        relevant = []
        current_relevant_file = False
        hidden = 0
        for line in output.splitlines():
            normalized = line.replace("\\", "/").lower()
            has_file = bool(re.search(r"(?:^|\s)[^\s]*\.rpy(?:m)?(?::\d+)?\s*(?:$|:|.)", normalized))
            if has_file:
                current_relevant_file = target in normalized or (lang_rel + "/") in normalized
                if current_relevant_file:
                    relevant.append(line)
                elif proc.returncode:
                    hidden += 1
            elif current_relevant_file and line.strip():
                relevant.append(line)
            elif proc.returncode and re.match(r"^\s*\*\s+line\s+\d+", line, re.I):
                hidden += 1
        if proc.returncode == 0:
            status, details = "passed", ""
        elif proc.returncode != 1 or "traceback (most recent call last)" in output.lower():
            status, details = "failed", "\n".join(output.splitlines()[-30:])
        elif proc.returncode == 1 and relevant:
            status, details = "issues", "\n".join(relevant[-100:])
        elif proc.returncode == 1:
            status, details = "passed_filtered", tr("Ren’Py Lint завершился штатно. Замечаний вне папки перевода: {0}; они скрыты из отчёта.").format(hidden)
            log(tr("Ren’Py Lint нашёл замечания вне папки перевода; они не показаны в итоговом отчёте."))
        return {"status": status, "output": details, "sdk": sdk["name"],
                "exit_code": proc.returncode, "ignored_count": hidden}
    except Exception as exc:
        return {"status": "failed", "output": str(exc), "sdk": sdk["name"]}


def build_report(project_dir, game_dir, lang_dir, program_dir, log=None):
    repaired = repair_critical_translation_issues(lang_dir, game_dir=game_dir, log=log)
    report = inspect_translation(lang_dir, game_dir=game_dir)
    report["groups"]["auto"] = repaired
    if log:
        log(tr("Автоисправлено строк: {0}.").format(
            sum(1 for issue in repaired if issue.get("fixed"))))
    report["lint"] = run_lint(project_dir, game_dir, lang_dir, program_dir, log=log)
    return report
