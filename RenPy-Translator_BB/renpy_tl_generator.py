# -*- coding: utf-8 -*-
"""Focused, dependency-free generator of Ren'Py 8 translation skeletons.

This module deliberately does *not* launch Ren'Py.  It reads already
prepared ``.rpy`` sources and writes the subset of ``game/tl/<language>``
that the translator needs.  It is being introduced alongside the SDK-based
generator, not as a replacement for it yet.

The important compatibility rule is the dialogue identifier.  For ordinary
``say`` statements Ren'Py 8 calculates it as the first eight characters of
the MD5 of the canonical say code plus CRLF.  Keeping that rule here makes a
generated translation block address the original statement at runtime.

The parser is intentionally conservative: unsupported syntax is recorded in
the returned report instead of being guessed at.  This makes it safe to use
as an analysis and comparison tool while its coverage is expanded.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import md5
from pathlib import Path
import re
from typing import Iterable

import renpy_sdk


# A Ren'Py string literal on one physical source line.  Escapes are retained
# verbatim: the generated translation file must mirror the source spelling.
_QUOTED = r'"(?:\\.|[^"\\])*"'
_RE_LABEL = re.compile(r'^\s*label\s+([^\s(:]+)\s*(?:\([^)]*\))?\s*:\s*(?:#.*)?$')
_RE_IMAGE = re.compile(r'^\s*(?:image|layeredimage)\s+[^:]+:\s*(?:#.*)?$')
_RE_NON_DIALOGUE_BLOCK = re.compile(r'^\s*(?:screen|style|transform)\b[^:]*:\s*(?:#.*)?$')
_RE_PYTHON_BLOCK = re.compile(r'^\s*(?:init(?:\s+[-+]?\d+)?\s+)?python\s*:\s*(?:#.*)?$')
_WHO_TOKEN = r'[@+\-]?[A-Za-z_][A-Za-z0-9_]*'
_WHO = r'(?:' + _WHO_TOKEN + r'(?:[ \t]+' + _WHO_TOKEN + r')*)?'
_RE_SAY = re.compile(
    r'^(?P<indent>[ \t]*)(?P<code>(?P<who>' + _WHO + r')\s*(?P<quoted>'
    + _QUOTED + r')(?P<tail>(?:\s*(?:with\s+\S+|nointeract|id\s+\S+|\([^\n]*\)))*)\s*)\s*(?:#.*)?$'
)
_RE_MENU = re.compile(
    r'^\s*menu(?:\s+(?P<label>[^\s(:]+))?\s*(?:\([^)]*\))?\s*:\s*(?:#.*)?$'
)
_RE_MENU_CHOICE = re.compile(
    r'^\s*(?P<quoted>' + _QUOTED + r')(?:\s+if\s+.+)?\s*(?::\s*)?(?:#.*)?$'
)
_RE_UNDERSCORE = re.compile(r'_\(\s*(?:u)?(?P<quoted>' + _QUOTED + r')\s*\)')

# These begin with tokens that otherwise satisfy the narrow ``who "what"``
# grammar, but are screen/ATL/Ren'Py statements rather than dialogue.
_NOT_SAY_PREFIXES = frozenset({
    'add', 'anchor', 'area', 'at', 'background', 'bar', 'button', 'call',
    'camera', 'default', 'define', 'drag', 'elif', 'else', 'fixed', 'font',
    'foreground', 'frame', 'grid', 'has', 'hide', 'hbox', 'hotbar', 'hotspot',
    'hvbox', 'id', 'image', 'imagemap', 'init', 'input', 'jump', 'key',
    'label', 'layeredimage', 'layout', 'menu', 'mousearea', 'nearrect', 'null',
    'old', 'on', 'pause', 'play', 'python', 'queue', 'return', 'scene', 'screen',
    'scrollbar', 'scrollbars', 'side', 'show', 'size_group', 'stop', 'style', 'style_prefix', 'text',
    'textbutton', 'timer', 'transform', 'translate', 'use', 'variant', 'vbar',
    'vbox', 'viewport', 'voice', 'window', 'with', 'xalign', 'xanchor', 'xfill',
    'xpos', 'xsize', 'yalign', 'yanchor', 'yfill', 'ypos', 'ysize', 'zorder',
    'exclude', 'hover_sound', 'thumb',
})

@dataclass(frozen=True)
class Dialogue:
    line: int
    label: str | None
    code: str
    identifier: str
    prefix: tuple = ()


@dataclass(frozen=True)
class StringEntry:
    line: int
    quoted: str
    source_relative: str | None = None


@dataclass
class FileResult:
    source: Path
    output: Path
    dialogues: int = 0
    strings: int = 0
    skipped_lines: list[int] = field(default_factory=list)


@dataclass
class GenerationReport:
    game_dir: Path
    output_dir: Path
    files: list[FileResult] = field(default_factory=list)
    skipped_sources: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def dialogue_count(self) -> int:
        return sum(item.dialogues for item in self.files)

    @property
    def string_count(self) -> int:
        return sum(item.strings for item in self.files)


@dataclass
class ComparisonReport:
    """Structural comparison with a skeleton produced by the official SDK."""
    missing_files: list[Path] = field(default_factory=list)
    unexpected_files: list[Path] = field(default_factory=list)
    dialogue_mismatches: dict[Path, tuple[list[str], list[str]]] = field(default_factory=dict)
    string_mismatches: dict[Path, tuple[list[str], list[str]]] = field(default_factory=dict)

    @property
    def matches(self) -> bool:
        return not (
            self.missing_files or self.unexpected_files or
            self.dialogue_mismatches or self.string_mismatches
        )


def dialogue_identifier(label: str | None, canonical_code: str, used: set[str]) -> str:
    """Return the Ren'Py 8 identifier for one ordinary say statement.

    ``canonical_code`` is the source statement without indentation or a
    trailing comment.  Ren'Py hashes UTF-8 text ending in CRLF, then adds a
    numeric suffix for duplicate identifiers in source traversal order.
    """
    digest = md5((canonical_code + '\r\n').encode('utf-8')).hexdigest()[:8]
    base = digest if label is None else label.replace('.', '_') + '_' + digest
    identifier = base
    suffix = 0
    while identifier in used:
        suffix += 1
        identifier = '{}_{}'.format(base, suffix)
    used.add(identifier)
    return identifier


def _strip_comment(code: str) -> str:
    """Remove a source comment without treating # inside a string as one."""
    quote = False
    escaped = False
    for index, char in enumerate(code):
        if escaped:
            escaped = False
        elif char == '\\':
            escaped = True
        elif char == '"':
            quote = not quote
        elif char == '#' and not quote:
            return code[:index].rstrip()
    return code.rstrip()


def _is_probable_say(line: str) -> tuple[str, str] | None:
    match = _RE_SAY.match(line)
    if not match:
        return None
    who = match.group('who').strip()
    if who and who.split(None, 1)[0] in _NOT_SAY_PREFIXES:
        return None
    code = _strip_comment(match.group('code')).strip()
    # Ren'Py's Say.get_code() canonicalises an argument list after a bare
    # narrator string: source ``""(multiple=2)`` becomes ``"" (multiple=2)``.
    # The space is therefore part of the identifier hash and generated output.
    code = re.sub(r'("(?:\\.|[^"\\])*")\(', r'\1 (', code)
    return code, match.group('quoted')


def _scan_file(path: Path, used_ids: set[str], hash_all: bool = True) -> tuple[list[Dialogue], list[StringEntry], list[int]]:
    """Collect the safe Ren'Py 8 subset from a decoded source file."""
    text = path.read_text(encoding='utf-8-sig')
    label: str | None = None
    dialogues: list[Dialogue] = []
    strings: list[StringEntry] = []
    skipped: list[int] = []
    in_menu_indent: int | None = None

    source_lines = text.splitlines()
    image_indent: int | None = None
    non_dialogue_indent: int | None = None
    triple_start: int | None = None
    triple_lines: list[str] = []
    initial_preamble = True
    prefix: list[str] = []   # voice / nvl clear перед репликой

    for line_no, raw in enumerate(source_lines, 1):
        stripped = raw.strip()
        if triple_start is not None:
            if '"""' in raw:
                # unrpyc occasionally emits a top-level triple-quoted string
                # that Ren'Py reads as two narration statements. Preserve that
                # legacy behaviour rather than silently omitting its text.
                chunks = [line.strip() for line in triple_lines if line.strip()]
                if chunks:
                    first = ' '.join(chunks[:2])
                    remainder = ' '.join(chunks[2:])
                    for value in (first, remainder):
                        if value:
                            quoted = '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'
                            dialogues.append(Dialogue(
                                triple_start, label, quoted,
                                dialogue_identifier(label, quoted, used_ids),
                            ))
                triple_start = None
                triple_lines = []
            else:
                triple_lines.append(raw)
            continue
        # A decompiler can leave a module docstring as a top-level Ren'Py
        # string.  In the Dreamland source that becomes two narration blocks
        # in the official SDK output.  Triple-quoted Python literals inside
        # ``init python`` must *not* be converted to dialogue, so this narrow
        # compatibility rule only applies to the initial module preamble.
        if initial_preamble and raw == raw.lstrip(' \t') and stripped.startswith('"""'):
            triple_start = line_no
            # A one-line triple string is not part of the decompiler pattern
            # above and is deliberately left for a future full parser.
            if stripped.count('"""') > 1:
                triple_start = None
            continue
        if not stripped or stripped.startswith('#'):
            continue
        initial_preamble = False
        if non_dialogue_indent is None and re.match(r'(voice\s|nvl\s+clear\b)', stripped):
            prefix.append(_strip_comment(stripped))
            continue
        block_prefix, prefix = tuple(prefix), []
        label_match = _RE_LABEL.match(raw)
        if label_match:
            # Labels are top-level statements. If a preceding screen/style or
            # image block was open, its indentation scope ends here.
            image_indent = None
            non_dialogue_indent = None
            label = label_match.group(1)
            continue
        indent = len(raw) - len(raw.lstrip(' \t'))
        if image_indent is not None and indent <= image_indent:
            image_indent = None
        if non_dialogue_indent is not None and indent <= non_dialogue_indent:
            non_dialogue_indent = None
        if _RE_IMAGE.match(raw):
            image_indent = indent
            continue
        if image_indent is not None:
            continue
        if _RE_NON_DIALOGUE_BLOCK.match(raw) or _RE_PYTHON_BLOCK.match(raw):
            non_dialogue_indent = indent
            continue
        menu_match = _RE_MENU.match(raw)
        if menu_match:
            # ``menu named_choice:`` is desugared by Ren'Py's parser into a
            # Label before the Menu node.  Its branch dialogue must therefore
            # use ``named_choice`` as the translation-ID prefix.
            if menu_match.group('label'):
                label = menu_match.group('label')
            in_menu_indent = indent
            continue
        if in_menu_indent is not None and indent <= in_menu_indent:
            in_menu_indent = None

        # Bare quoted entries in a menu (with or without a trailing colon)
        # are UI strings, not narrator dialogue. This has to run before the
        # generic say recogniser below.
        if in_menu_indent is not None and indent > in_menu_indent:
            choice = _RE_MENU_CHOICE.match(raw)
            # A choice/caption is an immediate child of ``menu``.  Deeper
            # indentation is the body of a selected choice, where a bare
            # quoted statement is narrator dialogue and needs a dialogue ID.
            choice_indent = len(raw) - len(raw.lstrip(' \t'))
            direct_child = choice_indent == in_menu_indent + 4
            if choice and direct_child:
                strings.append(StringEntry(line_no, choice.group('quoted')))
                continue

        say = None if non_dialogue_indent is not None else _is_probable_say(raw)
        if say is not None:
            code, _quoted = say
            # An anonymous quoted statement is narration only inside a script
            # label. Outside labels it is commonly data in an init/python
            # block, and treating it as dialogue would create a broken tl file.
            if label is not None or not code.startswith('"'):
                hashed = '\r\n'.join(block_prefix + (code,)) if hash_all else code
                dialogues.append(Dialogue(line_no, label, code,
                                          dialogue_identifier(label, hashed, used_ids), block_prefix))
            continue

        # Menu captions are string translations.  Ren'Py stores only the
        # first occurrence of an identical source string across the game.
        # Screen/UI strings represented by _() are unambiguous. Direct text
        # displayables are *not* collected here: Ren'Py's screen compiler
        # knows which of them are actual translation strings and which are
        # dynamic/style content, and guessing creates stale old/new entries.
        for match in _RE_UNDERSCORE.finditer(raw):
            if match.group('quoted') != '""':
                strings.append(StringEntry(line_no, match.group('quoted')))

        # Screen/style/transform bodies contain asset paths and properties
        # with quoted values. They are not dialogue; only explicit _() calls
        # above are safe to collect until their screen-language syntax is
        # parsed properly.
        if non_dialogue_indent is not None:
            continue

        # Record constructs that contain a quote but are not safely classified
        # yet.  They are review evidence, not an error.
        if '"' in raw and not stripped.startswith(('$', 'define ', 'image ')):
            skipped.append(line_no)

    return dialogues, strings, skipped


def _relative_source_paths(game_dir: Path) -> Iterable[Path]:
    for path in sorted(game_dir.rglob('*.rpy')):
        try:
            relative = path.relative_to(game_dir)
        except ValueError:
            continue
        if relative.parts and relative.parts[0].lower() == 'tl':
            continue
        yield relative


def _scan_runtime_common(game_dir: Path) -> list[StringEntry]:
    """Read system UI strings from the game's bundled Ren'Py runtime.

    Ren'Py loads the top-level modules in ``renpy/common`` and places their
    strings into ``tl/<language>/common.rpy``.  The runtime ships with games,
    so this is not a dependency on the SDK.  Private layout/developer modules
    in subdirectories are intentionally not included, matching the loader.
    """
    common = game_dir.parent / 'renpy' / 'common'
    if not common.is_dir():
        return []
    entries: list[StringEntry] = []
    for source in sorted((*common.glob('*.rpy'), *common.glob('*.rpym'))):
        # The interactive developer console is distributed in the runtime,
        # but the normal Ren'Py translation pass does not include it.
        if source.name == '00console.rpy':
            continue
        try:
            text = source.read_text(encoding='utf-8-sig')
        except UnicodeDecodeError:
            continue
        source_name = 'renpy/common/{}'.format(source.name)
        for line_no, raw in enumerate(text.splitlines(), 1):
            for match in _RE_UNDERSCORE.finditer(raw):
                if match.group('quoted') != '""':
                    entries.append(StringEntry(line_no, match.group('quoted'), source_name))
    return entries


def _write_translation_file(path: Path, language: str, source_relative: Path,
                            dialogues: list[Dialogue], strings: list[StringEntry],
                            seen_strings: set[str]) -> tuple[int, int]:
    lines: list[str] = ['# Generated by Universal RenPy Translator (experimental Ren\'Py 8 generator).', '']
    dialogue_count = 0
    for item in dialogues:
        lines.extend((
            '# game/{}:{}'.format(source_relative.as_posix(), item.line),
            'translate {} {}:'.format(language, item.identifier),
            '',
            *('    # {}'.format(code) for code in item.prefix + (item.code,)),
            *('    {}'.format(code) for code in item.prefix + (item.code,)),
            '',
        ))
        dialogue_count += 1

    unique_strings: list[StringEntry] = []
    for item in strings:
        inner = item.quoted[1:-1]
        if inner not in seen_strings:
            seen_strings.add(inner)
            unique_strings.append(item)
    if unique_strings:
        lines.extend(('translate {} strings:'.format(language), ''))
        for item in unique_strings:
            origin = item.source_relative or 'game/{}'.format(source_relative.as_posix())
            lines.extend((
                '    # {}:{}'.format(origin, item.line),
                '    old {}'.format(item.quoted),
                '    new {}'.format(item.quoted),
                '',
            ))

    if dialogue_count == 0 and not unique_strings:
        return 0, 0
    path.parent.mkdir(parents=True, exist_ok=True)
    # SDK skeletons are UTF-8 with BOM. Newlines are deliberately LF: Ren'Py
    # accepts them, and output comparison normalises line endings separately.
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8-sig', newline='\n')
    return dialogue_count, len(unique_strings)


def generate(game_dir: str | Path, language: str, output_dir: str | Path) -> GenerationReport:
    """Generate a fresh experimental ``tl/<language>`` tree.

    ``output_dir`` must be outside ``game_dir``. The function refuses to
    overwrite an existing output tree so that testing it cannot damage an
    installed game or an already translated project.
    """
    game = Path(game_dir).resolve()
    output = Path(output_dir).resolve()
    if not game.is_dir():
        raise ValueError('Папка game не найдена: {}'.format(game))
    if output == game or game in output.parents:
        raise ValueError('Для экспериментального генератора выберите папку вне game.')
    if output.exists():
        raise FileExistsError('Папка результата уже существует: {}'.format(output))

    report = GenerationReport(game, output)
    version, _source = renpy_sdk.detect_game_version(str(game))
    hash_all = not version or tuple(version) < (8, 5, 1)
    used_ids: set[str] = set()
    seen_strings: set[str] = set()
    for relative in _relative_source_paths(game):
        source = game / relative
        try:
            dialogues, strings, skipped = _scan_file(source, used_ids, hash_all)
        except UnicodeDecodeError:
            report.skipped_sources.append(source)
            report.warnings.append('Не удалось прочитать UTF-8 файл: {}'.format(relative.as_posix()))
            continue
        destination = output / relative
        dialogue_count, string_count = _write_translation_file(
            destination, language, relative, dialogues, strings, seen_strings,
        )
        if dialogue_count or string_count:
            report.files.append(FileResult(source, destination, dialogue_count, string_count, skipped))
        elif skipped:
            report.warnings.append(
                '{}: строки с кавычками, пока не разобранные генератором: {}'.format(
                    relative.as_posix(), ', '.join(map(str, skipped[:12]))
                )
            )
    common_strings = _scan_runtime_common(game)
    if common_strings:
        destination = output / 'common.rpy'
        _dialogue_count, string_count = _write_translation_file(
            destination, language, Path('common.rpy'), [], common_strings, seen_strings,
        )
        if string_count:
            report.files.append(FileResult(game.parent / 'renpy' / 'common', destination, 0, string_count))
    else:
        report.warnings.append(
            'Системные строки не созданы: не найдена папка renpy/common рядом с game.'
        )
    return report


_RE_TRANSLATE_HEADER = re.compile(
    r'^translate\s+[^\s]+\s+(?!strings\s*:)(?P<identifier>[^\s:]+)\s*:\s*$', re.MULTILINE,
)
_RE_OLD_LINE = re.compile(r'^\s*old\s+(?P<quoted>' + _QUOTED + r')\s*$', re.MULTILINE)


def _translation_signature(path: Path) -> tuple[list[str], list[str]]:
    text = path.read_text(encoding='utf-8-sig')
    identifiers = [match.group('identifier') for match in _RE_TRANSLATE_HEADER.finditer(text)]
    strings = [match.group('quoted') for match in _RE_OLD_LINE.finditer(text)]
    return identifiers, strings


def compare_with_sdk(reference_dir: str | Path, generated_dir: str | Path) -> ComparisonReport:
    """Compare identifiers and ``old`` strings without relying on timestamps.

    It is intentionally structural rather than byte-for-byte: SDK adds a
    current-time TODO header, and a future writer may choose a different but
    valid newline convention.  Any mismatch here is still actionable because
    it means a line would be absent, duplicated, or addressed differently.
    """
    reference = Path(reference_dir).resolve()
    generated = Path(generated_dir).resolve()
    if not reference.is_dir() or not generated.is_dir():
        raise ValueError('Для сравнения нужны две существующие папки tl.')
    ref_files = {p.relative_to(reference) for p in reference.rglob('*.rpy')}
    got_files = {p.relative_to(generated) for p in generated.rglob('*.rpy')}
    report = ComparisonReport(
        missing_files=sorted(ref_files - got_files),
        unexpected_files=sorted(got_files - ref_files),
    )
    for relative in sorted(ref_files & got_files):
        expected_ids, expected_strings = _translation_signature(reference / relative)
        actual_ids, actual_strings = _translation_signature(generated / relative)
        if expected_ids != actual_ids:
            report.dialogue_mismatches[relative] = (expected_ids, actual_ids)
        # ``translate <language> strings`` is a key/value table. Its entry
        # order is not used by Ren'Py (unlike dialogue identifiers, where the
        # order affects duplicate suffixes), and common runtime modules may
        # be initialized in a different order across compatible 8.x builds.
        if sorted(expected_strings) != sorted(actual_strings):
            report.string_mismatches[relative] = (expected_strings, actual_strings)
    return report


def generate_for_files(game_dir: str | Path, language: str, relative_files: Iterable[str],
                       tl_dir: str | Path) -> GenerationReport:
    """Generate translation skeletons for a few source files only.

    Used for files that the official SDK could not parse: they are written into the
    already existing ``tl_dir`` (``game/tl/<language>``) under the same relative path
    the SDK would have used.  Identifiers and ``old`` strings that already exist in
    ``tl_dir`` are loaded first, so the new files do not duplicate them (Ren'Py rejects
    duplicate translations).  An existing output file is never overwritten: such a
    source is reported in ``skipped_sources`` together with unreadable or missing ones.
    """
    game = Path(game_dir).resolve()
    tl = Path(tl_dir).resolve()
    if not game.is_dir():
        raise ValueError('Папка game не найдена: {}'.format(game))
    if game not in tl.parents:
        raise ValueError('Папка перевода должна лежать внутри game: {}'.format(tl))

    report = GenerationReport(game, tl)
    version, _source = renpy_sdk.detect_game_version(str(game))
    hash_all = not version or tuple(version) < (8, 5, 1)
    used_ids: set[str] = set()
    seen_strings: set[str] = set()
    if tl.is_dir():
        for existing in tl.rglob('*.rpy'):
            try:
                text = existing.read_text(encoding='utf-8-sig')
            except (UnicodeDecodeError, OSError):
                continue
            used_ids.update(m.group('identifier') for m in _RE_TRANSLATE_HEADER.finditer(text))
            seen_strings.update(m.group('quoted')[1:-1] for m in _RE_OLD_LINE.finditer(text))

    for rel in relative_files:
        relative = Path(rel)
        source = game / relative
        destination = tl / relative
        if not source.is_file():
            report.skipped_sources.append(source)
            report.warnings.append('Файл не найден: {}'.format(relative.as_posix()))
            continue
        if destination.exists():
            report.skipped_sources.append(source)
            report.warnings.append('Файл перевода уже существует, не перезаписываю: {}'.format(
                destination.relative_to(game).as_posix()))
            continue
        try:
            dialogues, strings, skipped = _scan_file(source, used_ids, hash_all)
        except UnicodeDecodeError:
            report.skipped_sources.append(source)
            report.warnings.append('Не удалось прочитать UTF-8 файл: {}'.format(relative.as_posix()))
            continue
        dialogue_count, string_count = _write_translation_file(
            destination, language, relative, dialogues, strings, seen_strings,
        )
        if dialogue_count or string_count:
            report.files.append(FileResult(source, destination, dialogue_count, string_count, skipped))
    return report
