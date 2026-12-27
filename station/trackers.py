"""Tracker definitions.

Trackers live in ``trackers.yaml`` in the journal folder. Each tracker has a
type, and the type decides how a value is entered, stored in an entry's YAML
block, summarised as a number for charts and reports, and shaded as a square.

Types:
    checkbox   true / false                     -> meditation: true
    number     a measurement, optional unit     -> weight: 182.4
    scale      a rating within min..max         -> mood: 7
    counter    a whole-number tally             -> coffee: 2
    choice     one of a fixed list of options   -> location: gym
    text       one line of free text            -> subject: Birthday dinner
    list       free-text items                  -> reading: ["The Overstory"]
    files      attached files, copied in        -> attachments: ["[[attachments/2026/12/photo.jpg]]"]
    composite  repeatable sessions of fields    -> exercise: [{type: run, duration: 30}]
    computed   derived from the entry, never typed in (word count)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

TYPES = ("checkbox", "number", "scale", "counter", "choice", "text", "list", "files", "composite", "computed")
FIELD_TYPES = ("number", "text", "choice")
SQUARE_STYLES = ("more", "zero", "limit")
COMPUTED_SOURCES = ("word_count",)
# A goal ("exercise at least 4 times a week") can be set on trackers that count something:
# checkboxes and sessions count days, counters and words add up.
GOAL_TYPES = ("checkbox", "counter", "composite", "computed")
GOAL_PERIODS = ("day", "week", "month")

# What a tracker's id (its name in notes) may look like: sleep, coffee, sleep_hours.
ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")

# Squares are shaded on levels 0..4. 0 means "nothing" (empty square).
# A tone, when present, tells the UI to use a semantic colour instead of
# the tracker's shades: "good", "warn", "bad" or "neutral".
MAX_LEVEL = 4


class TrackerError(ValueError):
    """Raised for an invalid tracker definition or an invalid value."""


@dataclass
class Field:
    """One field of a session tracker, like exercise's 'duration': its name, kind, unit and
    options."""
    id: str
    type: str = "text"
    unit: str | None = None
    options: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """The field as it's written in trackers.yaml."""
        d: dict[str, Any] = {"id": self.id, "type": self.type}
        if self.unit:
            d["unit"] = self.unit
        if self.options:
            d["options"] = list(self.options)
        return d


@dataclass
class Tracker:
    """One tracker from trackers.yaml: what it's called, what type it is, and how it's shown."""
    id: str
    name: str
    type: str
    color: str | None = None
    icon: str | None = None
    unit: str | None = None
    decimals: int | None = None
    min: float | None = None
    max: float | None = None
    low_label: str | None = None
    high_label: str | None = None
    label: str | None = None   # short word for the dashboard tile; defaults to the name
    options: list[str] = field(default_factory=list)
    fields: list[Field] = field(default_factory=list)
    source: str | None = None
    square: dict[str, Any] = field(default_factory=dict)
    goal: dict[str, Any] = field(default_factory=dict)   # {"at_least": 4, "per": "week"} or {"at_most": 6, "per": "month"}
    dashboard: bool = True
    reports: bool = True
    retired: bool = False

    # ---- construction -------------------------------------------------

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Tracker":
        """Make a tracker from its entry in trackers.yaml, checking it makes sense."""
        if not isinstance(d, dict):
            raise TrackerError(f"tracker entry must be a mapping, got {d!r}")
        tid = str(d.get("id", "")).strip()
        if not ID_RE.match(tid):
            raise TrackerError(
                f"tracker id {tid!r} must start with a letter and use only "
                "lowercase letters, digits and underscores"
            )
        ttype = d.get("type")
        if ttype not in TYPES:
            raise TrackerError(f"{tid}: unknown type {ttype!r} (expected one of {', '.join(TYPES)})")
        fields = []
        seen_fields: set[str] = set()
        for f in d.get("fields") or []:
            fid = str(f.get("id", "")).strip()
            if not ID_RE.match(fid):
                raise TrackerError(f"{tid}: field id {fid!r} is not valid")
            if fid in seen_fields:
                raise TrackerError(f"{tid}: two fields are both called {fid!r}; give each a different name")
            seen_fields.add(fid)
            ftype = f.get("type", "text")
            if ftype not in FIELD_TYPES:
                raise TrackerError(f"{tid}.{fid}: unknown field type {ftype!r}")
            fields.append(Field(fid, ftype, f.get("unit"), list(f.get("options") or [])))
        color = d.get("color")
        if color is not None and not re.match(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$", str(color).strip()):
            raise TrackerError(f"{tid}: colour {color!r} should be a code like #4FA3D1")
        t = cls(
            id=tid,
            name=str(d.get("name") or tid.replace("_", " ").title()),
            type=ttype,
            color=d.get("color"),
            icon=d.get("icon"),
            unit=d.get("unit"),
            decimals=d.get("decimals"),
            min=d.get("min"),
            max=d.get("max"),
            low_label=d.get("low_label"),
            high_label=d.get("high_label"),
            label=d.get("label"),
            options=list(d.get("options") or []),
            fields=fields,
            source=d.get("source"),
            square=dict(d.get("square") or {}),
            goal=_clean_goal(tid, ttype, d.get("goal")),
            dashboard=bool(d.get("dashboard", True)),
            reports=bool(d.get("reports", True)),
            retired=bool(d.get("retired", False)),
        )
        t.validate()
        return t

    def validate(self) -> None:
        """Check the settings fit the type (a scale needs a range, a choice needs options …)."""
        if self.type == "scale":
            if self.min is None or self.max is None:
                raise TrackerError(f"{self.id}: a scale needs min and max")
            if self.min >= self.max:
                raise TrackerError(f"{self.id}: min must be lower than max")
        if self.type == "choice" and not self.options:
            raise TrackerError(f"{self.id}: a choice tracker needs options")
        if self.type == "composite" and not self.fields:
            raise TrackerError(f"{self.id}: a composite tracker needs fields")
        if self.type == "computed" and self.source not in COMPUTED_SOURCES:
            raise TrackerError(f"{self.id}: computed source must be one of {', '.join(COMPUTED_SOURCES)}")
        style = self.square.get("style")
        if style is not None and style not in SQUARE_STYLES:
            raise TrackerError(f"{self.id}: square style must be one of {', '.join(SQUARE_STYLES)}")
        drive = self.square.get("field")
        if drive is not None and drive not in {f.id for f in self.fields}:
            raise TrackerError(f"{self.id}: square field {drive!r} is not one of its fields")

    def to_dict(self) -> dict[str, Any]:
        """The tracker as it's written in trackers.yaml (leaving out settings that are at their
        default)."""
        d: dict[str, Any] = {"id": self.id, "name": self.name, "type": self.type}
        for key in ("label", "color", "icon", "unit", "decimals", "min", "max", "low_label", "high_label", "source"):
            v = getattr(self, key)
            if v is not None:
                d[key] = v
        if self.options:
            d["options"] = list(self.options)
        if self.fields:
            d["fields"] = [f.to_dict() for f in self.fields]
        if self.square:
            d["square"] = dict(self.square)
        if self.goal:
            d["goal"] = dict(self.goal)
        if not self.dashboard:
            d["dashboard"] = False
        if not self.reports:
            d["reports"] = False
        if self.retired:
            d["retired"] = True
        return d

    # ---- values ---------------------------------------------------------

    @property
    def short(self) -> str:
        """The tile's one-word name."""
        if self.label:
            return self.label
        if self.type == "computed" and self.source == "word_count":
            return "Words"
        return self.name

    @property
    def is_input(self) -> bool:
        """Whether the person types this value in (computed ones are derived)."""
        return self.type != "computed"

    def get_field(self, fid: str) -> Field | None:
        """A session tracker's field by name, or None."""
        return next((f for f in self.fields if f.id == fid), None)

    def normalize(self, raw: Any) -> Any:
        """Clean a value for storage, or raise TrackerError.

        Returns None when the value should be removed from the entry.
        """
        if raw is None or raw == "":
            return None
        t = self.type
        if t == "computed":
            raise TrackerError(f"{self.id} is computed and can't be set by hand")
        if t == "checkbox":
            if isinstance(raw, bool):
                return raw
            s = str(raw).strip().lower()
            if s in ("true", "yes", "y", "1", "on", "x"):
                return True
            if s in ("false", "no", "n", "0", "off"):
                return False
            raise TrackerError(f"{self.id}: expected yes or no, got {raw!r}")
        if t == "number":
            v = _to_float(raw, self.id)
            return round(v, self.decimals) if self.decimals is not None else _tidy(v)
        if t == "scale":
            v = _to_float(raw, self.id)
            if not (self.min <= v <= self.max):
                raise TrackerError(f"{self.id}: {v:g} is outside {self.min:g}–{self.max:g}")
            return _tidy(v)
        if t == "counter":
            v = _to_float(raw, self.id)
            if v < 0 or v != int(v):
                raise TrackerError(f"{self.id}: a counter must be a whole number of 0 or more")
            return int(v)
        if t == "choice":
            s = str(raw).strip()
            match = next((o for o in self.options if o.lower() == s.lower()), None)
            if match is None:
                raise TrackerError(f"{self.id}: {s!r} is not one of {', '.join(self.options)}")
            return match
        if t == "text":
            # One line: line breaks become spaces.
            text = " ".join(str(raw).split())
            return text or None
        if t in ("list", "files"):
            items = raw if isinstance(raw, list) else [raw]
            items = [str(i).strip() for i in items if str(i).strip()]
            return items or None
        if t == "composite":
            sessions = raw if isinstance(raw, list) else [raw]
            out = []
            # A session written as just a word, like "- walk" (an easy way to
            # write it in Obsidian), means a session of that type: it fills the
            # tracker's first choice field (or, without one, its first field).
            key_field = next((f for f in self.fields if f.type == "choice"), self.fields[0] if self.fields else None)
            for s in sessions:
                if s is None or (isinstance(s, str) and not s.strip()):
                    continue
                if isinstance(s, (str, int, float)) and not isinstance(s, bool) and key_field is not None:
                    s = {key_field.id: s}
                if not isinstance(s, dict):
                    raise TrackerError(f"{self.id}: expected sessions with fields, like 'type: walk' and 'duration: 30'")
                clean = {}
                for k, v in s.items():
                    f = self.get_field(str(k))
                    if f is None:
                        clean[str(k)] = v  # keep unknown fields rather than lose data
                        continue
                    if v is None or v == "":
                        continue
                    if f.type == "number":
                        clean[f.id] = _tidy(_to_float(v, f"{self.id}.{f.id}"))
                    elif f.type == "choice" and f.options:
                        m = next((o for o in f.options if o.lower() == str(v).strip().lower()), None)
                        clean[f.id] = m if m is not None else str(v).strip()
                    else:
                        clean[f.id] = str(v).strip()
                if clean:
                    out.append(clean)
            return out or None
        raise TrackerError(f"{self.id}: unsupported type {t}")

    def compact(self, value: Any) -> Any:
        """A value in the shortest form that means the same, for writing to a note.

        Sessions that are only a type, like [{"type": "walk"}], are written as
        plain words ("- walk"), which Obsidian's Properties panel shows nicely.
        Sessions with more in them (a duration, notes) keep their fields.
        """
        if self.type != "composite" or not isinstance(value, list):
            return value
        key = next((f for f in self.fields if f.type == "choice"), self.fields[0] if self.fields else None)
        if key and value and all(isinstance(s, dict) and list(s) == [key.id] for s in value):
            return [s[key.id] for s in value]
        return value

    def read(self, value: Any) -> Any:
        """A value as found in a note, understood generously.

        Other programs sometimes write values in another form, such as
        Obsidian saving a checkbox as the text "true" or a number as "7". Read
        those as what they mean; anything that can't be understood is left as
        it is.
        """
        if value is None or self.type == "computed":
            return value
        try:
            return self.normalize(value)
        except (TrackerError, TypeError, ValueError):
            return value

    def summary(self, value: Any) -> float | None:
        """One number for charts and reports, or None when nothing was logged."""
        if value is None:
            return None
        t = self.type
        try:
            if t == "checkbox":
                return 1.0 if value is True else 0.0
            if t in ("number", "scale", "counter", "computed"):
                return float(value)
            if t in ("choice", "text"):
                return 1.0
            if t in ("list", "files"):
                return float(len(value)) if isinstance(value, list) else 1.0
            if t == "composite":
                sessions = value if isinstance(value, list) else [value]
                drive = self.square.get("field")
                if drive:
                    total = 0.0
                    for s in sessions:
                        if isinstance(s, dict):
                            try:
                                total += float(s.get(drive) or 0)
                            except (TypeError, ValueError):
                                pass
                    return total
                return float(len(sessions))
        except (TypeError, ValueError):
            return None
        return None


# ---- square shading -------------------------------------------------------

DEFAULT_THRESHOLDS = {
    "counter": [1, 2, 3, 4],
    "list": [1, 2, 3, 4],
    "files": [1, 2, 3, 4],
    "composite": [1, 20, 40, 60],
}


def _level_from_thresholds(x: float, thresholds: list[float]) -> int:
    """Which shade (0–4) a number gets, given the numbers where each shade starts."""
    level = 0
    for i, t in enumerate(thresholds[:MAX_LEVEL]):
        if x >= t:
            level = i + 1
    return level


def square(tracker: Tracker, value: Any, *, history: list[float] | None = None) -> tuple[int, str | None]:
    """Return (level, tone) for one day's square.

    ``history`` is the tracker's non-zero summaries over a long period; it is
    used to shade computed trackers relative to the person's own habits.
    """
    if value is None:
        return 0, None
    t = tracker.type
    x = tracker.summary(value)
    if x is None:
        return 0, None
    sq = tracker.square

    if t == "checkbox":
        return (MAX_LEVEL, None) if value is True else (0, None)
    if t == "number":
        return 1, "neutral"  # logged; the trend is a line chart's job
    if t in ("choice", "text"):
        return MAX_LEVEL, None
    if t == "scale":
        span = tracker.max - tracker.min
        frac = (x - tracker.min) / span if span else 1.0
        return max(1, min(MAX_LEVEL, 1 + int(frac * MAX_LEVEL - 1e-9))), None
    if t == "computed":
        if x <= 0:
            return 0, None
        cuts = quartile_cuts(history or [])
        if not cuts:
            return 2, None
        return 1 + sum(1 for c in cuts if x > c), None

    style = sq.get("style", "more")
    if t == "counter" and style == "zero":
        return (MAX_LEVEL, "good") if x == 0 else (0, None)
    if t == "counter" and style == "limit":
        limit = float(sq.get("limit", 2))
        if x == 0:
            return MAX_LEVEL, "good"
        return (MAX_LEVEL, "warn") if x <= limit else (MAX_LEVEL, "bad")
    thresholds = sq.get("thresholds") or DEFAULT_THRESHOLDS.get(t, [1, 2, 3, 4])
    if t == "composite" and not sq.get("field"):
        thresholds = sq.get("thresholds") or [1, 2, 3, 4]
    return _level_from_thresholds(x, thresholds), None


def quartile_cuts(values: list[float]) -> list[float]:
    """Three cut points splitting non-zero values into four equal groups."""
    vals = sorted(v for v in values if v and v > 0)
    if len(vals) < 4:
        return []
    def q(p: float) -> float:
        """The value a given fraction of the way through the sorted values."""
        i = p * (len(vals) - 1)
        lo, hi = int(i), min(int(i) + 1, len(vals) - 1)
        return vals[lo] + (vals[hi] - vals[lo]) * (i - lo)
    return [q(0.25), q(0.5), q(0.75)]


# ---- the trackers file ----------------------------------------------------

DEFAULT_TRACKERS: list[dict[str, Any]] = [
    {"id": "mood", "name": "Mood", "type": "scale", "min": 1, "max": 10,
     "low_label": "Rough", "high_label": "Great", "icon": "mood-smile"},
    {"id": "weight", "name": "Weight", "type": "number", "unit": "lb", "decimals": 1, "icon": "scale"},
    {"id": "exercise", "name": "Exercise", "type": "composite", "icon": "run",
     "fields": [
         {"id": "type", "type": "choice", "options": ["walk", "run", "strength", "bike", "yoga", "swim"]},
         {"id": "duration", "type": "number", "unit": "min"},
         {"id": "distance", "type": "number", "unit": "mi"},
         {"id": "notes", "type": "text"},
     ],
     "square": {"field": "duration", "thresholds": [1, 20, 40, 60]}},
    {"id": "coffee", "name": "Coffee", "type": "counter", "icon": "coffee"},
    {"id": "alcohol", "name": "Alcohol", "type": "counter", "icon": "glass",
     "square": {"style": "more"}},
    {"id": "meditation", "name": "Meditation", "type": "checkbox", "icon": "yoga"},
    {"id": "reading", "name": "Reading", "type": "list", "icon": "book"},
    {"id": "attachments", "name": "Attachments", "label": "Files", "type": "files", "icon": "paperclip"},
    {"id": "words", "name": "Words written", "label": "Words", "type": "computed", "source": "word_count",
     "icon": "pencil"},
]


class TrackerSet:
    """All trackers from trackers.yaml, in their file order."""

    def __init__(self, trackers: list[Tracker]):
        """Keep the trackers in order, refusing two with the same id."""
        ids = [t.id for t in trackers]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise TrackerError(f"duplicate tracker ids: {', '.join(sorted(dupes))}")
        self.trackers = trackers

    def __iter__(self):
        """Lets 'for t in trackers' go through them in order."""
        return iter(self.trackers)

    def __len__(self) -> int:
        """How many trackers there are."""
        return len(self.trackers)

    def get(self, tid: str) -> Tracker | None:
        """The tracker with this id, or None."""
        return next((t for t in self.trackers if t.id == tid), None)

    def active(self) -> list[Tracker]:
        """The trackers that aren't retired."""
        return [t for t in self.trackers if not t.retired]

    def inputs(self) -> list[Tracker]:
        """The active trackers you log by hand (not ones counted from your writing)."""
        return [t for t in self.active() if t.is_input]

    @property
    def ids(self) -> list[str]:
        """Every tracker's id, in order."""
        return [t.id for t in self.trackers]

    @classmethod
    def defaults(cls) -> "TrackerSet":
        """The starting trackers a new journal gets."""
        return cls([Tracker.from_dict(d) for d in DEFAULT_TRACKERS])

    @classmethod
    def load(cls, path: Path) -> "TrackerSet":
        """Read trackers.yaml (or the starting trackers, if there isn't one)."""
        if not path.exists():
            return cls.defaults()
        from .entries import load_yaml
        data = load_yaml(path.read_text(encoding="utf-8")) or {}
        items = data.get("trackers") if isinstance(data, dict) else data
        return cls([Tracker.from_dict(d) for d in items or []])

    def save(self, path: Path) -> None:
        """Write trackers.yaml, with a short explanation at the top."""
        header = (
            "# Station trackers. Edit here or in the app's Trackers screen.\n"
            "# Types: checkbox, number, scale, counter, choice, list, composite, computed.\n"
            "# Retire a tracker with `retired: true` to hide it but keep its history.\n\n"
        )
        body = yaml.safe_dump({"trackers": [t.to_dict() for t in self.trackers]},
                              sort_keys=False, allow_unicode=True, width=100)
        _atomic_write(path, header + body)


# ---- helpers ----------------------------------------------------------------

def _clean_goal(tid: str, ttype: str, raw: Any) -> dict[str, Any]:
    """Check a tracker's goal (none is fine) and return it: a target, "at_least" or "at_most", and
    "per" day, week or month."""
    if raw in (None, {}, ""):
        return {}
    if ttype not in GOAL_TYPES:
        raise TrackerError(f"{tid}: this kind of tracker can't have a goal")
    if not isinstance(raw, dict):
        raise TrackerError(f"{tid}: a goal looks like  at_least: 4  and  per: week")
    kinds = [k for k in ("at_least", "at_most") if k in raw]
    if len(kinds) != 1:
        raise TrackerError(f"{tid}: a goal needs one of at_least or at_most")
    kind, target = kinds[0], raw[kinds[0]]
    if isinstance(target, bool) or not isinstance(target, (int, float)):
        raise TrackerError(f"{tid}: the goal's {kind} must be a number")
    if target < 0 or (kind == "at_least" and target == 0):
        raise TrackerError(f"{tid}: the goal's {kind} must be " + ("more than 0" if kind == "at_least" else "0 or more"))
    if raw.get("per") not in GOAL_PERIODS:
        raise TrackerError(f"{tid}: a goal needs per: day, per: week or per: month")
    return {kind: _tidy(float(target)), "per": raw["per"]}


def _to_float(raw: Any, label: str) -> float:
    """A number from a value, or an error saying a number was expected."""
    if isinstance(raw, bool):
        raise TrackerError(f"{label}: expected a number, got {raw!r}")
    try:
        return float(str(raw).strip())
    except ValueError:
        raise TrackerError(f"{label}: expected a number, got {raw!r}") from None


def _tidy(v: float) -> float | int:
    """Store 7.0 as 7 so the YAML stays tidy."""
    return int(v) if float(v).is_integer() else v


def _atomic_write(path: Path, text: str) -> None:
    """Write a file safely: to a temporary file first, then swapped into place, so a crash can't
    leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
