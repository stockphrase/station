"""Where each day's entry lives, and what it's called.

The pattern uses the same date tokens as Obsidian's Daily Notes setting, so a
journal can share daily notes with an Obsidian vault:

    YYYY/MM/YYYY-MM-DD ->  2026/12/2026-12-26.md   (Station's default)
    YYYY/YYYY-MM-DD   ->  2026/2026-12-26.md
    YYYY/MM/YYYYMMDD  ->  2026/12/20261226.md
    YYYY-MM-DD        ->  2026-12-26.md

Tokens: YYYY YY  MMMM MMM MM M  DD D  dddd ddd. Text in [brackets] is kept as
written, as in Obsidian. Folders are separated with /.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
from pathlib import Path

DEFAULT_FOLDER = "entries"
DEFAULT_FORMAT = "YYYY/MM/YYYY-MM-DD"

MONTHS = list(calendar.month_name)[1:]
MONTHS_SHORT = list(calendar.month_abbr)[1:]
DAYS = list(calendar.day_name)
DAYS_SHORT = list(calendar.day_abbr)

# Longest first, so MMMM is read before MM and M.
TOKENS = ["YYYY", "MMMM", "dddd", "MMM", "ddd", "YY", "MM", "DD", "M", "D"]


class LayoutError(ValueError):
    """A file-name pattern that can't work, such as one without a day in it."""
    pass


def _tokenize(fmt: str) -> list[tuple[str, str]]:
    """Split a pattern into ("token", "YYYY") and ("text", "-") parts."""
    parts, i = [], 0
    while i < len(fmt):
        if fmt[i] == "[":
            j = fmt.find("]", i)
            if j < 0:
                raise LayoutError(f"pattern {fmt!r} has a [ without a ]")
            parts.append(("text", fmt[i + 1:j]))
            i = j + 1
            continue
        tok = next((t for t in TOKENS if fmt.startswith(t, i)), None)
        if tok:
            parts.append(("token", tok))
            i += len(tok)
        else:
            parts.append(("text", fmt[i]))
            i += 1
    return parts


# For reading dates back out of file names: what each token looks like in a
# name, with the part it stands for captured (Y year, m month, d day …).
_RE = {
    "YYYY": r"(?P<Y>\d{4})", "YY": r"(?P<y>\d{2})",
    "MMMM": "(?P<B>" + "|".join(MONTHS) + ")", "MMM": "(?P<b>" + "|".join(MONTHS_SHORT) + ")",
    "MM": r"(?P<m>\d{2})", "M": r"(?P<m>\d{1,2})",
    "DD": r"(?P<d>\d{2})", "D": r"(?P<d>\d{1,2})",
    "dddd": "(?:" + "|".join(DAYS) + ")", "ddd": "(?:" + "|".join(DAYS_SHORT) + ")",
}


def format_date(pattern: str, d: dt.date) -> str:
    """Fill a pattern's date tokens, e.g. "# YYYYMMDD" -> "# 20261226"."""
    out = []
    for kind, v in _tokenize(pattern):
        out.append(v if kind == "text" else _token_value(v, d))
    return "".join(out)


_TEMPLATE_RE = re.compile(r"\{\{\s*(date|time|title)\s*(?::\s*([^}]*?))?\s*\}\}")


def render_template(text: str, d: dt.date, title: str, now: dt.datetime | None = None) -> str:
    """Fill a note template the way Obsidian's Templates do:

        {{date}}            2026-12-26
        {{date:YYYYMMDD}}   20261226   (any of the date tokens above)
        {{title}}           the note's file name, e.g. 20261226
        {{time}}            14:05, or {{time:HH:mm:ss}}
    """
    now = now or dt.datetime.now()

    def fill(m: re.Match) -> str:
        """Replace one {{…}} placeholder with its value."""
        kind, fmt = m.group(1), m.group(2)
        if kind == "title":
            return title
        if kind == "date":
            return format_date(fmt, d) if fmt else d.isoformat()
        fmt = fmt or "HH:mm"
        return (fmt.replace("HH", f"{now.hour:02d}").replace("mm", f"{now.minute:02d}")
                   .replace("ss", f"{now.second:02d}"))

    return _TEMPLATE_RE.sub(fill, text)


def _token_value(v: str, d: dt.date) -> str:
    """The text one date token stands for on a day: YYYY → 2026, MMM → Dec, dddd → Saturday …"""
    return {
        "YYYY": f"{d.year:04d}", "YY": f"{d.year % 100:02d}",
        "MMMM": MONTHS[d.month - 1], "MMM": MONTHS_SHORT[d.month - 1],
        "MM": f"{d.month:02d}", "M": str(d.month),
        "DD": f"{d.day:02d}", "D": str(d.day),
        "dddd": DAYS[d.weekday()], "ddd": DAYS_SHORT[d.weekday()],
    }[v]


class Layout:
    """Where a journal's notes live, and how their files are named, using Obsidian's date
    tokens."""
    def __init__(self, folder: Path, fmt: str = DEFAULT_FORMAT):
        """Check the pattern makes sense and prepare to read dates back out of file names."""
        self.folder = Path(folder)
        self.format = fmt.strip().strip("/")
        if not self.format:
            raise LayoutError("the entry pattern is empty")
        self.parts = _tokenize(self.format)
        toks = {v for k, v in self.parts if k == "token"}
        if not (toks & {"YYYY", "YY"}) or not (toks & {"MMMM", "MMM", "MM", "M"}) or not (toks & {"DD", "D"}):
            raise LayoutError(f"pattern {fmt!r} needs a year, a month and a day, e.g. YYYY/MM/YYYYMMDD")
        # Each folder level must be a real name, so entries can't land outside the folder.
        if "\\" in self.format or any(seg in ("", ".", "..") for seg in self.format.split("/")):
            raise LayoutError(f"pattern {fmt!r} can't contain \\, .. or empty folder names")
        # A token used twice (YYYY in the folder and the name) must match the same value.
        seen: set[str] = set()
        rx = []
        for kind, v in self.parts:
            if kind == "text":
                rx.append(re.escape(v))
                continue
            group = re.search(r"\?P<(\w)>", _RE[v])
            if group and group.group(1) in seen:
                rx.append(f"(?P={group.group(1)})")
            else:
                rx.append(_RE[v])
                if group:
                    seen.add(group.group(1))
        self._re = re.compile("^" + "".join(rx) + r"\.md$")

    def name(self, d: dt.date) -> str:
        """A day's file name, from the folder down: 2026/12/20261226.md."""
        return "".join(v if k == "text" else _token_value(v, d) for k, v in self.parts) + ".md"

    def path_for(self, d: dt.date) -> Path:
        """The full path of a day's note."""
        return self.folder / self.name(d)

    def date_of(self, path: Path) -> dt.date | None:
        """The day a file belongs to, or None if it doesn't follow the pattern."""
        try:
            rel = path.relative_to(self.folder).as_posix()
        except ValueError:
            return None
        m = self._re.match(rel)
        if not m:
            return None
        g = m.groupdict()
        try:
            year = int(g["Y"]) if g.get("Y") else 2000 + int(g["y"])
            if g.get("m"):
                month = int(g["m"])
            elif g.get("B"):
                month = MONTHS.index(g["B"]) + 1
            else:
                month = MONTHS_SHORT.index(g["b"]) + 1
            d = dt.date(year, month, int(g["d"]))
        except (ValueError, TypeError, KeyError):
            return None
        # Weekday names and similar must agree with the date they sit beside.
        return d if self.name(d) == rel else None

    def files(self):
        """Every entry file under the folder, with its date."""
        if not self.folder.is_dir():
            return
        for path in self.folder.rglob("*.md"):
            if any(p.startswith(".") for p in path.relative_to(self.folder).parts):
                continue  # .obsidian, .trash and other hidden folders
            d = self.date_of(path)
            if d is not None:
                yield d, path

    def other_files(self, limit: int = 5) -> tuple[int, list[str]]:
        """Markdown files in the folder that don't follow the pattern."""
        n, examples = 0, []
        if self.folder.is_dir():
            for path in self.folder.rglob("*.md"):
                rel = path.relative_to(self.folder)
                if any(p.startswith(".") for p in rel.parts) or self.date_of(path):
                    continue
                n += 1
                if len(examples) < limit:
                    examples.append(rel.as_posix())
        return n, examples

    @property
    def signature(self) -> str:
        """The folder and pattern together; when this changes, the index is rebuilt."""
        return f"{self.folder.resolve()}|{self.format}"
