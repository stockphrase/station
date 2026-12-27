"""The notes in your Obsidian vault, for [[links]].

Typing [[ in the writing area offers the vault's notes to link to, and Ctrl+click on a
[[link]] opens that note in Obsidian. This file finds the notes, searches them by name,
and works out the obsidian:// address that opens one.

Station's own daily entries are left out of the offered list (hundreds of dates would
bury everything else) unless you start typing a number. Links to them still open.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote

from .attachments import find_vault

if TYPE_CHECKING:
    from .journal import Journal

# How long a list of the vault's notes is trusted before the folder is read again.
CACHE_SECONDS = 5.0
_cache: dict[str, tuple[float, list["Note"]]] = {}

# Where a [[link]] points: the note's name or path, before any #heading or |shown text.
LINK_RE = re.compile(r"^!?\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]$")


@dataclass
class Note:
    """One note in the vault."""
    name: str        # the file name without .md, like "Garden plan"
    path: str        # its place in the vault without .md, like "Projects/Garden plan"
    daily: bool      # True for one of Station's own daily entries


def _entries_prefix(j: "Journal", vault: Path) -> str | None:
    """The part of a note's path that marks Station's own daily entries, or None if they're
    not in the vault."""
    try:
        rel = j.entries_dir.resolve().relative_to(vault).as_posix()
    except ValueError:
        return None
    return None if rel == "." else rel + "/"      # entries kept at the vault's top: can't tell them apart


def list_notes(j: "Journal") -> list[Note]:
    """Every note in the vault (empty if the journal isn't in a vault). The folder is read
    again only every few seconds."""
    vault = find_vault(j.entries_dir) if j.entries_dir.exists() else None
    if vault is None:
        return []
    key = str(vault)
    cached = _cache.get(key)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]
    daily = _entries_prefix(j, vault)
    notes: list[Note] = []
    for folder, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if not d.startswith(".")]     # .obsidian, .trash, .git …
        for f in files:
            if f.endswith(".md") and not f.startswith("."):
                rel = (Path(folder) / f).relative_to(vault).as_posix()[:-3]
                notes.append(Note(f[:-3], rel, bool(daily) and rel.startswith(daily)))
    _cache[key] = (time.monotonic(), notes)
    return notes


def link_text(note: Note, notes: list[Note]) -> str:
    """What goes between the brackets: the name alone if no other note has it (as Obsidian
    does), otherwise the path."""
    same = sum(1 for n in notes if n.name.lower() == note.name.lower())
    return note.name if same == 1 else note.path


def search_notes(j: "Journal", query: str, limit: int = 12) -> list[dict]:
    """Notes whose name matches what's been typed, best first: names starting with it, then
    words starting with it, then names containing it. Daily entries only show if the query
    starts with a digit."""
    q = query.strip().lower()
    notes = list_notes(j)
    show_daily = q[:1].isdigit()
    scored = []
    for n in notes:
        if n.daily and not show_daily:
            continue
        name, path = n.name.lower(), n.path.lower()
        if not q:
            rank = 3
        elif name.startswith(q):
            rank = 0
        elif re.search(r"[\s_/-]" + re.escape(q), path):
            rank = 1
        elif q in path:
            rank = 2
        else:
            continue
        scored.append((rank, len(n.name), name, n))
    scored.sort(key=lambda s: s[:3])
    return [{"name": n.name, "path": n.path, "link": link_text(n, notes)}
            for *_, n in scored[:limit]]


def find_note(j: "Journal", ref: str) -> Note | None:
    """The note a [[link]] (or its inside, like "Projects/Garden plan#Soil") points to."""
    m = LINK_RE.match(ref.strip())
    target = (m.group(1) if m else ref).strip()
    if target.lower().endswith(".md"):
        target = target[:-3]
    if not target:
        return None
    want = target.lower().strip("/")
    notes = list_notes(j)
    if "/" in want:
        hits = [n for n in notes if n.path.lower() == want or n.path.lower().endswith("/" + want)]
    else:
        hits = [n for n in notes if n.name.lower() == want]
    return min(hits, key=lambda n: len(n.path)) if hits else None


def obsidian_uri(j: "Journal", note: Note) -> str | None:
    """The address that opens a note in Obsidian, or None if the journal isn't in a vault."""
    vault = find_vault(j.entries_dir) if j.entries_dir.exists() else None
    if vault is None:
        return None
    return f"obsidian://open?vault={quote(vault.name, safe='')}&file={quote(note.path, safe='')}"
