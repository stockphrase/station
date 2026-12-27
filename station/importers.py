"""Bringing in entries from other journals.

jrnl writes each entry as a line starting with its date and time in square
brackets, then a title (its first sentence), then the entry's text on the
lines that follow, until the next bracketed date:

    [2024/09/29 08:39 AM] Revenge. A first line of text on the same line, sometimes.
    More of the entry...

    [2024/09/29 09:12 PM] Evening.
    ...

Dates may use / or -, times may have seconds or AM/PM; all of jrnl's usual
formats are understood.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .entries import Entry

HEADER_RE = re.compile(
    r"^\[(?P<date>\d{4}[-/.]\d{1,2}[-/.]\d{1,2})"
    r"(?:[ T]+(?P<time>\d{1,2}:\d{2}(?::\d{2})?)\s*(?P<ampm>[AaPp]\.?[Mm]\.?)?)?\]\s?(?P<rest>.*)$")
SENTENCE_END = re.compile(r"(?<=[.!?])(?:\s+|$)")
SECTION_HEADING = "## From jrnl"


@dataclass
class JrnlEntry:
    """One entry from a jrnl export: when it was written, its title, its text, and whether it
    was starred."""
    when: dt.datetime
    has_time: bool
    title: str
    body: str
    starred: bool = False

    @property
    def heading(self) -> str:
        """The section heading the entry gets in its daily note, like '## 8:39 AM · Revenge'."""
        if self.has_time:
            hour = self.when.hour % 12 or 12
            t = f"{hour}:{self.when.minute:02d} {'AM' if self.when.hour < 12 else 'PM'}"
        else:
            t = ""
        title = self.title.strip()
        parts = [p for p in (t, title) if p]
        # A starred entry gets a #starred tag, so starred entries can be searched for.
        return "## " + " · ".join(parts) + (" #starred" if self.starred else "") if parts else "## Entry"


def parse_jrnl(text: str) -> tuple[list[JrnlEntry], list[str]]:
    """Every entry in a jrnl export, and notes on anything odd."""
    entries: list[JrnlEntry] = []
    problems: list[str] = []
    current: dict[str, Any] | None = None
    lines: list[str] = []

    def finish():
        """Store the entry that has just been read, now that the next one (or the end of the
        file) has started."""
        if current is None:
            return
        body = "\n".join(lines).strip("\n")
        body = re.sub(r"\n{3,}", "\n\n", body)
        entries.append(JrnlEntry(current["when"], current["has_time"], current["title"],
                                 (current["first"] + ("\n" + body if body else "")).strip() if current["first"] else body,
                                 current["starred"]))

    for n, line in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), start=1):
        m = HEADER_RE.match(line)
        when = _when(m) if m else None
        if m and when is None:
            problems.append(f"line {n}: “{line[:60]}” looks like an entry but its date can't be read; kept as text")
        if when is None:
            if current is None:
                if line.strip():
                    problems.append(f"line {n}: text before the first entry was left out: “{line.strip()[:60]}”")
                continue
            lines.append(line.rstrip())
            continue
        finish()
        rest = m.group("rest").strip()
        starred = False
        if rest.endswith(" *") or rest == "*":
            starred, rest = True, rest[:-1].rstrip()
        # The title is the first sentence; anything after it on the line starts the text.
        split = SENTENCE_END.search(rest)
        if split and split.end() < len(rest):
            title, first = rest[:split.start()], rest[split.end():]
        else:
            title, first = rest, ""
        title = title.rstrip(".").strip()
        current = {"when": when[0], "has_time": when[1], "title": title, "first": first, "starred": starred}
        lines = []
    finish()
    return entries, problems


def _when(m: re.Match) -> tuple[dt.datetime, bool] | None:
    """The date and time from an entry's [brackets], or None if they aren't a real date and
    time."""
    try:
        y, mo, d = (int(x) for x in re.split(r"[-/.]", m.group("date")))
        day = dt.date(y, mo, d)
    except ValueError:
        return None
    t = m.group("time")
    if not t:
        return dt.datetime.combine(day, dt.time()), False
    parts = [int(x) for x in t.split(":")]
    hour, minute = parts[0], parts[1]
    second = parts[2] if len(parts) > 2 else 0
    ampm = (m.group("ampm") or "").lower().replace(".", "")
    if ampm:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if ampm == "pm" else 0)
    try:
        return dt.datetime.combine(day, dt.time(hour, minute, second)), True
    except ValueError:
        return None


def _section(e: JrnlEntry) -> str:
    """An entry as a section of a daily note: its heading, then its text."""
    return f"{e.heading}\n\n{e.body}".rstrip() if e.body else e.heading


def import_jrnl(j, source: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Turn a jrnl export into daily notes. Never overwrites: a day that already
    has a note gets the entries added at its end, and entries brought in before
    are skipped."""
    raw = Path(source).expanduser().read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    entries, problems = parse_jrnl(text)
    today = dt.date.today()
    days: dict[dt.date, list[JrnlEntry]] = {}
    for e in entries:
        if e.when.date() > today:
            problems.append(f"{e.when:%Y-%m-%d}: left out, since that day hasn't happened yet")
            continue
        days.setdefault(e.when.date(), []).append(e)

    # A new note starts with the template's title line, if it has one (but not
    # the rest of the template, like an empty Todo section).
    first = next((l for l in j.new_body(today).split("\n") if l.strip()), "")
    title_pattern = None
    if first.startswith("#"):
        template = j.template_path.read_text(encoding="utf-8") if j.template_path and j.template_path.is_file() else ""
        title_pattern = next((l for l in template.split("\n") if l.strip().startswith("#")), None)

    report = {"entries": len(entries), "days": len(days), "created": 0, "added_to": 0,
              "skipped": 0, "problems": problems, "first": None, "last": None, "sample": None}
    if days:
        report["first"], report["last"] = min(days).isoformat(), max(days).isoformat()
    for d in sorted(days):
        todays = sorted(days[d], key=lambda e: e.when)
        path = j.path_for(d)
        if path.exists():
            entry = Entry.read(path, date=d)
            fresh = [e for e in todays if e.heading not in entry.body.split("\n")]
            report["skipped"] += len(todays) - len(fresh)
            if not fresh:
                continue
            block = "\n\n".join(_section(e) for e in fresh)
            if SECTION_HEADING not in entry.body.split("\n"):
                block = f"{SECTION_HEADING}\n\n{block}"
            entry.body = entry.body.rstrip("\n") + "\n\n" + block
            report["added_to"] += 1
        else:
            parts = []
            if title_pattern:
                from .layout import render_template
                parts.append(render_template(title_pattern, d, path.stem).strip())
            parts += [_section(e) for e in todays]
            entry = Entry(date=d, meta={"date": d}, body="\n\n".join(parts), path=path)
            report["created"] += 1
        if report["sample"] is None:
            report["sample"] = {"date": d.isoformat(), "path": str(path), "text": entry.render(order=j.trackers.ids)}
        if not dry_run:
            entry.write(order=j.trackers.ids)
    if not dry_run:
        j.sync()
    return report
