"""Searching the journal.

A query is a mix of words, "exact phrases", #tags and @mentions, any of which
can start with a minus to leave out what has it:

    garlic                  notes with a word starting "garlic" (garlic, garlic's)
    "raised beds"           that exact phrase
    #garden                 that tag
    @Sam                    that mention
    #garden @Sam -compost   all of those together

Everything must match, upper or lower case alike. Writing, todos and the text
of tracker values (reading items, exercise notes) are all searched.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .entries import DONE_RE, TAG_RE

# An @mention: @ then a letter, not straight after a letter, @, . or / (so e-mail addresses don't count).
MENTION_RE = re.compile(r"(?<![\w@./])@([A-Za-z][\w-]*)")
# One part of a search: an optional minus, then either "a quoted phrase" or a single word.
TOKEN_RE = re.compile(r'(-?)"([^"]+)"|(-?)(\S+)')


@dataclass
class Query:
    """A search, split into its parts: words, phrases, #tags and @mentions, each wanted or left
    out."""
    terms: list[tuple[bool, re.Pattern, str]] = field(default_factory=list)   # (wanted, pattern, shown as)

    @classmethod
    def parse(cls, text: str) -> "Query":
        """Split what was typed into the search box into its parts."""
        q = cls()
        for m in TOKEN_RE.finditer(text.strip()):
            if m.group(2) is not None:
                neg, raw = m.group(1) == "-", m.group(2)
                pattern = re.compile(re.escape(raw), re.I)
                q.terms.append((not neg, pattern, f'"{raw}"'))
                continue
            neg, raw = m.group(3) == "-", m.group(4)
            if raw.startswith("#") and len(raw) > 1:
                pattern = re.compile(rf"(?<![\w&/])#{re.escape(raw[1:])}(?![\w-])", re.I)
            elif raw.startswith("@") and len(raw) > 1:
                pattern = re.compile(rf"(?<![\w@./])@{re.escape(raw[1:])}(?![\w-])", re.I)
            else:
                word = raw.strip(".,;:!?()[]")
                if not word:
                    continue
                pattern = re.compile(rf"(?<![\w]){re.escape(word)}", re.I)
            q.terms.append((not neg, pattern, raw))
        return q

    @property
    def empty(self) -> bool:
        """True when nothing is being looked for (only things to leave out, or nothing at all)."""
        return not any(wanted for wanted, _, _ in self.terms)

    def matches(self, text: str) -> bool:
        """True if the text has everything wanted and nothing left out."""
        return all(bool(p.search(text)) == wanted for wanted, p, _ in self.terms)

    def spans(self, text: str) -> list[tuple[int, int]]:
        """Where each wanted thing appears in the text, for highlighting."""
        out = []
        for wanted, p, _ in self.terms:
            if wanted:
                out += [(m.start(), m.end()) for m in p.finditer(text)]
        return sorted(out)


def plain(body: str) -> str:
    """Writing without its markdown symbols, for showing in results."""
    lines = []
    for line in body.split("\n"):
        line = re.sub(r"^\s*#{1,6}\s+", "", line)
        line = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?", "", line)
        line = re.sub(r"^\s*>\s?", "", line)
        line = DONE_RE.sub(" ", line).rstrip()
        line = re.sub(r"!\[\[[^\]]*\]\]", "", line)
        line = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", line)
        line = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", line)
        line = re.sub(r"(\*\*|__|\*|_|~~|`)(?=\S)(.+?)(?<=\S)\1", r"\2", line)
        if line.strip() and not re.match(r"^\s*(```|~~~|---+\s*$)", line):
            lines.append(line.strip())
    out = ""
    for line in lines:
        out += ("" if not out else " " if out[-1] in ".!?:;,…" else " · ") + line
    return out


def _snippets(text: str, spans: list[tuple[int, int]], most: int = 2, width: int = 70) -> list[dict[str, Any]]:
    """Short pieces of text around the matches, with where to highlight in each."""
    out, used_to = [], -1
    for a, b in spans:
        if a < used_to:
            continue
        start = max(0, a - width, used_to)
        end = min(len(text), b + width)
        # Begin and end on whole words.
        if start > 0:
            sp = text.find(" ", start, a)
            start = sp + 1 if sp >= 0 else start
        if end < len(text):
            sp = text.rfind(" ", b, end)
            end = sp if sp >= 0 else end
        piece = text[start:end]
        lead = piece.lstrip()
        shift = start + (len(piece) - len(lead))
        piece = lead.rstrip()
        # Runs of spaces and line breaks become single spaces; the highlights
        # move with the text.
        flat, where, prev_space = [], [], False
        for i, ch in enumerate(piece):
            if ch.isspace():
                if prev_space:
                    continue
                ch, prev_space = " ", True
            else:
                prev_space = False
            flat.append(ch)
            where.append(i)
        pos = {orig: k for k, orig in enumerate(where)}
        marks = []
        for x, y in spans:
            if x >= shift and y <= shift + len(piece) and (x - shift) in pos:
                k0 = pos[x - shift]
                k1 = pos.get(y - shift - 1, k0) + 1
                marks.append([k0, k1])
        out.append({"text": "".join(flat), "marks": marks, "before": start > 0, "after": end < len(text)})
        used_to = end
        if len(out) >= most:
            break
    return out


def _field_text(j, meta: dict) -> list[tuple[str, str]]:
    """Tracker values that hold text, as (tracker name, text)."""
    out = []
    for k, v in meta.items():
        if k == "date":
            continue
        t = j.trackers.get(k)
        name = t.name if t else k
        items = v if isinstance(v, list) else [v]
        for it in items:
            if isinstance(it, dict):
                text = " · ".join(str(x) for x in it.values() if isinstance(x, str))
            elif isinstance(it, str):
                text = it
            else:
                continue
            if text.strip():
                out.append((name, text))
    return out


def search(j, text: str, limit: int = 200) -> dict[str, Any]:
    """Search every note and todo, returning matches with highlighted snippets (or, for an empty
    search, every tag and mention)."""
    q = Query.parse(text)
    rows = list(j.index.db.execute(
        "SELECT e.date, e.body, e.words FROM entries e WHERE e.error IS NULL ORDER BY e.date DESC"))
    meta_by_date: dict[str, dict] = {}
    for r in j.index.db.execute("SELECT date, tracker, value FROM vals"):
        meta_by_date.setdefault(r["date"], {})[r["tracker"]] = json.loads(r["value"])

    if q.empty:
        return {"query": text, "empty": True, **browse(rows, meta_by_date)}

    entries = []
    for r in rows:
        body = r["body"] or ""
        fields = _field_text(j, meta_by_date.get(r["date"], {}))
        whole = body + "\n" + "\n".join(f"{n}: {t}" for n, t in fields)
        if not q.matches(whole):
            continue
        shown = plain(body)
        snippets = _snippets(shown, q.spans(shown))
        for name, ftext in fields:
            if len(snippets) >= 3:
                break
            spans = q.spans(ftext)
            if spans:
                for s in _snippets(ftext, spans, most=1):
                    s["field"] = name
                    snippets.append(s)
        entries.append({"date": r["date"], "words": r["words"], "snippets": snippets,
                        "hits": len(q.spans(whole))})
        if len(entries) >= limit:
            break

    todos = []
    for t in j.todos(done=None):
        if q.matches(t["text"]):
            todos.append({"id": t["id"], "date": t["date"].isoformat(), "title": t["title"], "tags": t["tags"],
                          "done": t["done"], "priority": t["priority"],
                          "done_on": t["done_on"].isoformat() if t["done_on"] else None,
                          "marks": [list(s) for s in q.spans(t["title"])]})
    todos.sort(key=lambda t: (not t["done"], t["priority"], t["date"]), reverse=True)

    return {"query": text, "empty": False, "terms": [shown for _, _, shown in q.terms],
            "entries": entries, "todos": todos[:limit],
            "counts": {"entries": len(entries), "todos": len(todos)}}


def browse(rows, meta_by_date) -> dict[str, Any]:
    """Every #tag and @mention, with how many days use it."""
    tags: dict[str, list] = {}
    mentions: dict[str, list] = {}
    for r in rows:
        body = r["body"] or ""
        for m in set(t.lower() for t in TAG_RE.findall(body)):
            tags.setdefault(m, [0, r["date"]])[0] += 1
        seen = {}
        for m in MENTION_RE.findall(body):
            seen.setdefault(m.lower(), m)
        for low, shown in seen.items():
            entry = mentions.setdefault(low, [0, r["date"], shown])
            entry[0] += 1
    order = lambda d: sorted(d.items(), key=lambda kv: (-kv[1][0], kv[0]))
    return {"tags": [{"name": k, "days": v[0], "last": v[1]} for k, v in order(tags)],
            "mentions": [{"name": v[2], "days": v[0], "last": v[1]} for k, v in order(mentions)]}
