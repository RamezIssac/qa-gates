"""Blast radius, docs facts: Sphinx and MyST pages with their labels, toctrees, sections and included files, and the
gettext translations a change leaves without a source message."""

import ast
import posixpath
import re
from fnmatch import fnmatch
from pathlib import PurePosixPath
from typing import NamedTuple

from .blast import SHOWN, Fact, count, module_of, places
from .blast_code import parse, template_name
from .callgraph import dotted
from .docs import headings

PAGE_SUFFIXES = (".rst", ".md")
LABEL = re.compile(r"^\.\. _([^:`][^:]*):\s*$|^\(([^()\s]+)\)=\s*$")
ROLE = re.compile(r"[:{](ref|numref|doc)[:}]`(?:[^`<]*<)?([^`<>]+)>?`")
DIRECTIVE = re.compile(r"^(\s*)(?:\.\. ([\w:-]+)::|```\{([\w:-]+)\})\s*(.*?)\s*$")
TITLED = re.compile(r"^.*<([^<>]+)>$")
INCLUDES = {"include", "literalinclude"}
AUTODOC = {"automodule", "autoclass", "autofunction", "automethod", "autoattribute", "autoexception", "autodata"}
GETTEXT = {"_", "gettext", "gettext_lazy", "gettext_noop", "ugettext", "ugettext_lazy", "ngettext", "ngettext_lazy", "ungettext"}
PGETTEXT = {"pgettext", "pgettext_lazy", "npgettext", "npgettext_lazy"}
TRANS_TAG = re.compile(r"""\{%-?\s*trans(?:late)?\s+(["'])(.*?)\1(?:\s+context\s+(["'])(.*?)\3)?""")
BLOCK_TAG = re.compile(r"\{%-?\s*blocktrans(?:late)?\b([^%]*)%\}(.*?)\{%-?\s*(?:plural|endblocktrans(?:late)?)\b", re.S)
VARIABLE = re.compile(r"\{\{\s*([\w.]+)[^}]*\}\}")
PO_FIELD = re.compile(r'^(msgctxt|msgid|msgid_plural|msgstr(?:\[\d+\])?)\s+"(.*)"\s*$')
PO_MORE = re.compile(r'^"(.*)"\s*$')


class Page(NamedTuple):
    """What one docs page declares and points at, each with its line: labels, references, toctree, includes, headings."""

    labels: dict
    refs: list
    docs: list
    toctree: list
    includes: list
    headings: dict


def resolve(target, folder, source):
    """Return the repository path a docs target names: relative to the page's folder, or with a leading / to the source dir."""
    target = target.strip()
    return posixpath.normpath(posixpath.join(source, target[1:]) if target.startswith("/") else posixpath.join(folder, target))


def docname(target, folder, source):
    """Return the page a toctree entry or :doc: target names, as a repository path without its suffix."""
    return resolve(target, folder, source).removesuffix(".rst").removesuffix(".md")


def toctree_entries(lines):
    """Yield (entry, line) for the entries of reST `.. toctree::` and MyST {toctree} blocks, options left out."""
    block = None  # pragma: no mutate
    for number, line in enumerate(lines, start=1):
        if block and in_toctree(block, line):
            entry = line.strip()
            yield from [(TITLED.sub(r"\1", entry), number)] if entry and not entry.startswith(":") else []
            continue
        match = DIRECTIVE.match(line)
        block = (bool(match[3]), len(match[1])) if match and "toctree" in (match[2], match[3]) else None


def in_toctree(block, line):
    """True while a line stays inside a toctree block: before the closing fence (MyST), blank or indented deeper (reST)."""
    fenced, indent = block
    stripped = line.strip()
    return stripped != "```" if fenced else not stripped or len(line) - len(line.lstrip()) > indent


def directive_source(match, page, modules):
    """Return (repository path, directive) for an include or autodoc directive, None for other directives."""
    name, argument = match[2] or match[3], match[4]
    if name in INCLUDES and argument:
        return resolve(argument, *page), name
    parts = argument.split(".") if name in AUTODOC else []
    found = next((modules[".".join(parts[:end])] for end in range(len(parts), 0, -1) if ".".join(parts[:end]) in modules), None)
    return (found, name) if found else None


def parse_page(path, text, source, modules):
    """Return the Page of one docs page; modules maps dotted module names to paths for autodoc directives."""
    lines, where = text.splitlines(), (posixpath.dirname(path), source)
    numbered = list(enumerate(lines, start=1))
    roles = [(role, target.strip(), number) for number, line in numbered for role, target in ROLE.findall(line)]
    sources = [(directive_source(match, where, modules), number) for number, line in numbered if (match := DIRECTIVE.match(line))]
    return Page(
        labels={match[1] or match[2]: number for number, line in numbered if (match := LABEL.match(line))},
        refs=[(target, number) for role, target, number in roles if role != "doc"],
        docs=[(docname(target, *where), number) for role, target, number in roles if role == "doc"],
        toctree=[(docname(entry, *where), number) for entry, number in toctree_entries(lines) if "://" not in entry and entry != "self"],
        includes=[(found[0], number, found[1]) for found, number in sources if found],
        headings={title.lower(): (number, title) for number, title in headings(lines, PurePosixPath(path).suffix)},
    )


def pointing_at(pages, name):
    """Return (None, path, line) for every toctree entry, :doc: target or include in pages that names the page name."""
    return [
        (None, path, line) for path, page in pages.items()
        for target, line in [*page.docs, *page.toctree, *((include[0], include[1]) for include in page.includes)]
        if target in (name, f"{name}.rst", f"{name}.md")
    ]


def page_facts(pages, entries, source):
    """Yield a fact for each page added, deleted or renamed, with the pages still pointing at a gone one."""
    listed = {target for page in pages.values() for target, _line in page.toctree}
    for status, old, new in entries:
        if status == "A":
            stem = posixpath.splitext(new)[0]
            orphan = stem not in listed and stem != f"{source}/index"
            yield Fact("page-added", f"`{new}` page added" + (", listed in no toctree" if orphan else ""))
            continue
        if status in ("D", "R"):
            refs = pointing_at(pages, posixpath.splitext(old)[0])
            verb = "deleted" if status == "D" else f"renamed to `{new}`"
            yield Fact("page-gone", f"`{old}` page {verb}" + (f", still pointed at by {places(refs, 'place')}" if refs else ""))


def label_facts(before, after):
    """Yield a fact for each :ref: label the change removes, with the pages that still refer to it."""
    labels = {label: (path, line) for path, page in before.items() for label, line in page.labels.items()}
    kept = {label for page in after.values() for label in page.labels}
    for label in sorted(labels.keys() - kept):
        refs = [(None, path, line) for path, page in after.items() for ref, line in page.refs if ref == label]
        where = f"`{labels[label][0]}:{labels[label][1]}`"
        yield Fact("label-dangling" if refs else "label-removed", f"{where} label `{label}` removed" + (f", still referenced by {places(refs, 'place')}" if refs else ", no page refers to it"))


def entry_list(targets, pages, folder):
    """Render toctree entries relative to the page's folder, marking those that name no page in pages."""
    known = {posixpath.splitext(page)[0] for page in pages}
    return ", ".join(f"`{posixpath.relpath(target, folder)}`" + ("" if target in known else " (no such page)") for target in targets)


def toctree_facts(before, after, pairs):
    """Yield a fact for each changed page whose toctree loses or gains entries; entries naming no page are marked."""
    for old, new in pairs:
        was, now = [target for target, _line in before[old].toctree], [target for target, _line in after[new].toctree]
        removed, added = [target for target in was if target not in now], [target for target in now if target not in was]
        if removed or added:
            folder = posixpath.dirname(new)
            line = next(number for target, number in [*after[new].toctree, *before[old].toctree] if target in (added or removed))
            parts = ([f"removed {entry_list(removed, before, folder)}"] if removed else []) + ([f"added {entry_list(added, after, folder)}"] if added else [])
            yield Fact("toctree-removed" if removed else "toctree-added", f"`{new}:{line}` toctree {', '.join(parts)}")


def moved_facts(before, after, entries):
    """Yield a fact for each section heading that leaves one page and appears in another."""
    gone, fresh = {}, {}
    for _status, old, new in entries:
        was, now = before[old].headings if old in before else {}, after[new].headings if new in after else {}
        gone.update({title: (old, was[title]) for title in was.keys() - now.keys()})
        fresh.update({title: (new, now[title]) for title in now.keys() - was.keys()})
    for title in sorted(gone.keys() & fresh.keys()):
        (old, (old_line, text)), (new, (new_line, _text)) = gone[title], fresh[title]
        if old != new:
            yield Fact("section-moved", f'`{old}:{old_line}` section "{text}" moved to `{new}:{new_line}`')


def include_facts(before, after, statuses):
    """Yield a fact for each changed file a page includes or documents, and each new include of an unchanged file."""
    feeds = {}
    for path, page in after.items():
        for source, line, directive in page.includes:
            feeds.setdefault(source, []).append((f"`{directive}`", path, line))
    changed = {new: status for status, _old, new in statuses}
    for path, status in changed.items():
        verb = {"A": "added", "D": "deleted"}.get(status, "changed")
        yield from [Fact("include-gone" if status == "D" else "include-source", f"`{path}` {verb}, feeds {places(feeds[path], 'page')}")] if path in feeds else []
    yield from added_includes(before, after, changed.keys())


def added_includes(before, after, changed):
    """Yield a fact for each include a changed page gains of a file the change leaves alone."""
    for path, page in ((path, page) for path, page in after.items() if path in before):
        known = {source for source, _line, _directive in before[path].includes} | changed
        yield from (Fact("include-added", f"`{path}:{line}` now includes `{source}` (`{directive}`)") for source, line, directive in page.includes if source not in known)


def is_page(path, source):
    """True for a reST or Markdown page under the docs source directory."""
    return path.startswith(f"{source}/") and path.endswith(PAGE_SUFFIXES)


def page_entry(status, old, new, source):
    """Return the (status, old, new) of a page change; a rename across the docs source edge is an add or a delete, None for other files."""
    was, now = is_page(old, source), is_page(new, source)
    return (status, old, new) if was and now else ("A", new, new) if now else ("D", old, old) if was else None


def facts(change):
    """Return the docs facts of a change: pages, labels, toctrees, moved sections, includes, the Sphinx config, translations."""
    source = change.docs_source
    modules = {module_of(path).removeprefix("src."): path for path in change.head_paths if path.endswith(".py")}
    after = {path: parse_page(path, change.head(path), source, modules) for path in change.head_paths if is_page(path, source)}
    entries = [entry for row in change.statuses if (entry := page_entry(*row, source))]
    touched = {new for _status, _old, new in entries}
    before = {path: page for path, page in after.items() if path not in touched}
    base = change.at_base([old for _status, old, _new in entries])
    before.update({old: parse_page(old, text, source, modules) for old, text in base.items()})
    pairs = [(old, new) for _status, old, new in entries if old in before and new in after]
    conf = f"{source}/conf.py"
    config = [Fact("docs-config", f"`{conf}` changed: the Sphinx build of all {len(after)} pages")] if any(new == conf for _s, _o, new in change.statuses) else []
    return [
        *page_facts(after, entries, source), *label_facts(before, after), *toctree_facts(before, after, pairs),
        *moved_facts(before, after, entries), *include_facts(before, after, change.statuses), *config, *translation_facts(change),
    ]


def python_messages(text):
    """Return {(context, msgid): line} for the gettext calls with literal strings in Python source."""
    found = {}
    for node in (node for node in ast.walk(parse(text) or ast.Module(body=[], type_ignores=[])) if isinstance(node, ast.Call)):
        name = (dotted(node.func) or "").split(".")[-1]  # pragma: no mutate
        strings = [arg.value if isinstance(arg, ast.Constant) and isinstance(arg.value, str) else None for arg in node.args]
        key = ("", *strings[:1]) if name in GETTEXT else tuple(strings[:2]) if name in PGETTEXT else ()
        if len(key) == 2 and None not in key:
            found.setdefault(key, node.lineno)
    return found


def template_messages(text):
    """Return {(context, msgid): line} for trans and blocktrans tags; blocktrans variables become %(name)s, as makemessages writes them."""
    found = {}
    for match in TRANS_TAG.finditer(text):
        found.setdefault((match[4] or "", match[2]), text.count("\n", 0, match.start()) + 1)
    for match in BLOCK_TAG.finditer(text):
        body = VARIABLE.sub(r"%(\1)s", match[2])
        body = " ".join(line.strip() for line in body.strip().splitlines()) if "trimmed" in match[1] else body
        context = re.search(r"""context\s+(["'])(.*?)\1""", match[1])
        found.setdefault((context[2] if context else "", body), text.count("\n", 0, match.start()) + 1)
    return found


def messages(path, text):
    """Return {(context, msgid): line} for a Python file or a template."""
    return python_messages(text) if path.endswith(".py") else template_messages(text) if template_name(path) else {}


def unescape(text):
    """Undo the C escapes of a .po string."""
    return re.sub(r"\\(.)", lambda match: {"n": "\n", "t": "\t"}.get(match[1], match[1]), text)


def po_fields(lines):
    """Return {keyword: string} for one .po entry's msgctxt, msgid, msgid_plural and msgstr lines, continuations joined."""
    fields, current = {}, None
    for line in lines:
        start, more = PO_FIELD.match(line), PO_MORE.match(line)
        if start:
            current = start[1]
            fields[current] = unescape(start[2])
        elif more and current:
            fields[current] += unescape(more[1])
    return fields


def translated(text):
    """Return the (context, msgid) keys of a .po file's live entries with a translation; fuzzy and obsolete ones are left out."""
    found = set()
    for block in re.split(r"\n\s*\n", text):
        lines = block.splitlines()
        fields = {} if any(line.startswith("#,") and "fuzzy" in line for line in lines) else po_fields(lines)
        if fields.get("msgid") and any(value for name, value in fields.items() if name.startswith("msgstr")):
            found.add((fields.get("msgctxt", ""), fields["msgid"]))
    return found


def language(path):
    """Return the language of a .po path: the folder above LC_MESSAGES, else the file name."""
    parts = PurePosixPath(path).parts
    return parts[parts.index("LC_MESSAGES") - 1] if "LC_MESSAGES" in parts[1:] else PurePosixPath(path).stem


def gone_messages(change):
    """Return {(context, msgid): (base path, line)} for the messages of changed source files that no tracked file holds now."""
    gone = {}
    for old, text in change.at_base([old for _status, old, _new in change.statuses if old.endswith(".py") or template_name(old)]).items():
        for key, line in messages(old, text).items():
            gone.setdefault(key, (old, line))
    sources = [path for path in change.head_paths if path.endswith(".py") or template_name(path)]
    for path in sources if gone else ():
        for key in messages(path, change.head(path)):
            gone.pop(key, None)
    return gone


def translation_facts(change):
    """Yield, per .po file under the locale globs, the translated messages that no source file holds any more."""
    po_files = [path for path in change.base_paths if any(fnmatch(path, glob) for glob in change.settings["locale"])]
    gone = gone_messages(change) if po_files else {}
    for po, text in sorted(change.at_base(po_files).items()) if gone else ():
        lost = sorted(key for key in translated(text) if key in gone)
        shown = ", ".join(f'"{key[1][:40].replace(chr(10), " ")}" (`{gone[key][0]}:{gone[key][1]}`)' for key in lost[:SHOWN])
        more = f" and {len(lost) - SHOWN} more" if len(lost) > SHOWN else ""
        if lost:
            yield Fact("translation-lost", f"`{po}` {language(po)}: {count(len(lost), 'translated message')} gone from the source: {shown}{more}")
