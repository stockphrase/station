"""A SQLite index over the entry files.

The index is a cache: it can be deleted at any time and is rebuilt from the
markdown. It lives in ~/.cache/station so it never lands in a synced journal
folder. On each sync only files whose size or modification time changed are
read again, and the whole index is rebuilt when trackers.yaml changes.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from .entries import Entry, EntryError
from .layout import Layout
from .trackers import TrackerError, TrackerSet

SCHEMA_VERSION = 4

SCHEMA = """
CREATE TABLE IF NOT EXISTS info (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS entries (
    date TEXT PRIMARY KEY, path TEXT NOT NULL, mtime REAL, size INTEGER,
    words INTEGER DEFAULT 0, excerpt TEXT, error TEXT, body TEXT
);
CREATE TABLE IF NOT EXISTS vals (
    date TEXT NOT NULL, tracker TEXT NOT NULL, value TEXT, num REAL,
    PRIMARY KEY (date, tracker)
);
CREATE INDEX IF NOT EXISTS vals_tracker ON vals (tracker, date);
CREATE TABLE IF NOT EXISTS problems (
    date TEXT NOT NULL, tracker TEXT NOT NULL, message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    date TEXT NOT NULL, tracker TEXT NOT NULL, idx INTEGER NOT NULL, data TEXT,
    PRIMARY KEY (date, tracker, idx)
);
CREATE TABLE IF NOT EXISTS todos (
    date TEXT NOT NULL, line INTEGER NOT NULL, text TEXT NOT NULL,
    done INTEGER NOT NULL, tags TEXT NOT NULL, done_on TEXT,
    PRIMARY KEY (date, line)
);
CREATE INDEX IF NOT EXISTS todos_open ON todos (done, date);
"""


@dataclass
class SyncResult:
    """What happened when the index was brought up to date: files read, files gone, and problems
    found."""
    read: int = 0
    removed: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)  # (file, message)
    rebuilt: bool = False


class Index:
    """A fast-to-search copy of what's in the notes, kept in a small database in ~/.cache."""
    def __init__(self, db_path: Path, layout: Layout, trackers: TrackerSet, trackers_file: Path):
        """Open (or create) the index database and make sure its tables exist."""
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self.layout = layout
        self.trackers = trackers
        self.trackers_file = trackers_file
        # The server uses this from its own thread; it serialises access with a lock.
        self.db = sqlite3.connect(str(db_path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        # An index made by an older version is simply rebuilt.
        todo_cols = [r[1] for r in self.db.execute("PRAGMA table_info(todos)")]
        entry_cols = [r[1] for r in self.db.execute("PRAGMA table_info(entries)")]
        if (todo_cols and "done_on" not in todo_cols) or (entry_cols and "body" not in entry_cols):
            self.db.executescript("DROP TABLE IF EXISTS todos; DROP TABLE IF EXISTS entries; "
                                  "DROP TABLE IF EXISTS vals; DROP TABLE IF EXISTS sessions; DROP TABLE IF EXISTS info;")
        self.db.executescript(SCHEMA)
        # How words are counted; the journal leaves out its template's text.
        self.count_words = lambda entry: entry.word_count

    def close(self) -> None:
        """Close the database."""
        self.db.close()

    # ---- syncing ---------------------------------------------------------

    def _info(self, key: str) -> str | None:
        """Read one of the index's own notes to itself, such as which trackers it was built
        with."""
        row = self.db.execute("SELECT value FROM info WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def _set_info(self, key: str, value: str) -> None:
        """Save one of the index's own notes to itself."""
        self.db.execute("INSERT OR REPLACE INTO info (key, value) VALUES (?, ?)", (key, value))

    def _trackers_hash(self) -> str:
        """A fingerprint of trackers.yaml and the entry layout; when it changes, the index is
        rebuilt."""
        data = self.trackers_file.read_bytes() if self.trackers_file.exists() else b"defaults"
        extra = f"v{SCHEMA_VERSION}|{self.layout.signature}".encode()
        return hashlib.sha256(data + extra).hexdigest()

    def iter_files(self) -> Iterator[tuple[dt.date, Path]]:
        """Every note file in the entries folder, with its date."""
        yield from self.layout.files()

    def sync(self, full: bool = False) -> SyncResult:
        """Bring the index up to date: read new and changed notes, forget deleted ones (or
        rebuild everything)."""
        result = SyncResult()
        h = self._trackers_hash()
        if full or self._info("trackers_hash") != h:
            with self.db:
                for table in ("entries", "vals", "sessions", "todos", "problems"):
                    self.db.execute(f"DELETE FROM {table}")
            result.rebuilt = True

        known = {r["date"]: (r["mtime"], r["size"], r["path"])
                 for r in self.db.execute("SELECT date, mtime, size, path FROM entries")}
        seen: set[str] = set()
        with self.db:
            for d, path in self.iter_files():
                key = d.isoformat()
                if key in seen:
                    result.errors.append((str(path), f"a second file for {key}; this one is ignored"))
                    continue
                seen.add(key)
                st = path.stat()
                prev = known.get(key)
                if prev and prev[0] == st.st_mtime and prev[1] == st.st_size and prev[2] == str(path):
                    continue
                self._index_file(d, path, st.st_mtime, st.st_size, result)
                result.read += 1
            for key in set(known) - seen:
                self._remove(key)
                result.removed += 1
            self._set_info("trackers_hash", h)
        return result

    def _remove(self, key: str) -> None:
        """Forget everything the index knows about one day."""
        for table in ("entries", "vals", "sessions", "todos", "problems"):
            self.db.execute(f"DELETE FROM {table} WHERE date=?", (key,))

    def _index_file(self, d: dt.date, path: Path, mtime: float, size: int, result: SyncResult) -> None:
        """Read one note file into the index, noting a problem if the file can't be read."""
        key = d.isoformat()
        self._remove(key)
        try:
            entry = Entry.read(path, date=d)
        except (EntryError, OSError, UnicodeDecodeError) as e:
            self.db.execute("INSERT INTO entries (date, path, mtime, size, error) VALUES (?,?,?,?,?)",
                            (key, str(path), mtime, size, str(e)))
            result.errors.append((str(path), str(e)))
            return
        self.index_entry(entry, mtime=mtime, size=size)

    def index_entry(self, entry: Entry, *, mtime: float | None = None, size: int | None = None) -> None:
        """(Re)index one entry, for example straight after the app saves it."""
        key = entry.date.isoformat()
        if mtime is None and entry.path and entry.path.exists():
            st = entry.path.stat()
            mtime, size = st.st_mtime, st.st_size
        with self.db:
            self._remove(key)
            self.db.execute(
                "INSERT INTO entries (date, path, mtime, size, words, excerpt, body) VALUES (?,?,?,?,?,?,?)",
                (key, str(entry.path or ""), mtime, size, self.count_words(entry), entry.excerpt(), entry.body))
            for k, v in entry.meta.items():
                if k == "date" or v is None:
                    continue
                tracker = self.trackers.get(k)
                if tracker and tracker.type != "computed":
                    # Check the value is one this tracker can use (a number for
                    # a scale, sessions for exercise …). One that isn't, such as
                    # "exercise: walk" written by hand, is left out of charts and
                    # totals rather than breaking them, and noted as a problem so
                    # it can be fixed. The note itself is never changed.
                    try:
                        v = tracker.normalize(tracker.read(v))
                    except (TrackerError, TypeError, ValueError, AttributeError) as e:
                        self.db.execute("INSERT INTO problems (date, tracker, message) VALUES (?,?,?)",
                                        (key, k, str(e).split(": ", 1)[-1]))
                        continue
                    if v is None:
                        continue
                num = tracker.summary(v) if tracker and tracker.type != "computed" else None
                self.db.execute("INSERT INTO vals (date, tracker, value, num) VALUES (?,?,?,?)",
                                (key, k, json.dumps(v, default=str), num))
                if tracker and tracker.type == "composite":
                    sessions = v if isinstance(v, list) else [v]
                    for i, s in enumerate(sessions):
                        self.db.execute("INSERT INTO sessions (date, tracker, idx, data) VALUES (?,?,?,?)",
                                        (key, k, i, json.dumps(s, default=str)))
            for t in entry.todos:
                self.db.execute("INSERT INTO todos (date, line, text, done, tags, done_on) VALUES (?,?,?,?,?,?)",
                                (key, t.line, t.text, int(t.done), "," + ",".join(t.tags) + ",",
                                 t.done_on.isoformat() if t.done_on else None))

    # ---- queries ---------------------------------------------------------

    def dates(self, start: dt.date | None = None, end: dt.date | None = None) -> list[dt.date]:
        """Every day that has a readable note, optionally between two dates."""
        q, args = _range("SELECT date FROM entries WHERE error IS NULL", start, end)
        return [dt.date.fromisoformat(r["date"]) for r in self.db.execute(q + " ORDER BY date", args)]

    def values(self, tracker_id: str, start: dt.date | None = None,
               end: dt.date | None = None) -> dict[dt.date, Any]:
        """Raw logged values by date. Computed trackers come from the entries."""
        t = self.trackers.get(tracker_id)
        if t and t.type == "computed":
            q, args = _range("SELECT date, words AS v FROM entries WHERE error IS NULL", start, end)
            return {dt.date.fromisoformat(r["date"]): r["v"] for r in self.db.execute(q, args)}
        q, args = _range("SELECT date, value AS v FROM vals WHERE tracker=?", start, end)
        return {dt.date.fromisoformat(r["date"]): json.loads(r["v"])
                for r in self.db.execute(q, (tracker_id, *args))}

    def numbers(self, tracker_id: str, start: dt.date | None = None,
                end: dt.date | None = None) -> dict[dt.date, float]:
        """A tracker's values as numbers (the ones charts and averages use), by date."""
        t = self.trackers.get(tracker_id)
        if t and t.type == "computed":
            return {d: float(v) for d, v in self.values(tracker_id, start, end).items()}
        q, args = _range("SELECT date, num FROM vals WHERE tracker=? AND num IS NOT NULL", start, end)
        return {dt.date.fromisoformat(r["date"]): r["num"]
                for r in self.db.execute(q, (tracker_id, *args))}

    def sessions(self, tracker_id: str, start: dt.date | None = None,
                 end: dt.date | None = None) -> list[tuple[dt.date, dict]]:
        """Every logged session of a session tracker, in date order."""
        q, args = _range("SELECT date, data FROM sessions WHERE tracker=?", start, end)
        return [(dt.date.fromisoformat(r["date"]), json.loads(r["data"]))
                for r in self.db.execute(q + " ORDER BY date, idx", (tracker_id, *args))]

    def todos(self, *, done: bool | None = False, tag: str | None = None) -> list[sqlite3.Row]:
        """Todos from every note, optionally only open (or only done) ones, or only one tag's."""
        q, args = "SELECT * FROM todos WHERE 1=1", []
        if done is not None:
            q += " AND done=?"
            args.append(int(done))
        if tag:
            q += " AND tags LIKE ?"
            args.append(f"%,{tag.lower().lstrip('#')},%")
        return list(self.db.execute(q + " ORDER BY date, line", args))

    def todo_at(self, d: dt.date, line: int) -> sqlite3.Row | None:
        """The todo the index last read on a line of a day's note, or None."""
        return self.db.execute("SELECT * FROM todos WHERE date=? AND line=?", (d.isoformat(), line)).fetchone()

    def recent(self, limit: int = 5, until: dt.date | None = None) -> list[sqlite3.Row]:
        """The latest entries, up to today (notes for days still to come aren't recent)."""
        until = until or dt.date.today()
        return list(self.db.execute(
            "SELECT date, words, excerpt FROM entries WHERE error IS NULL AND date <= ? ORDER BY date DESC LIMIT ?",
            (until.isoformat(), limit)))

    def problems(self) -> list[sqlite3.Row]:
        """Tracker values in notes that couldn't be used, with the reason, newest first."""
        return list(self.db.execute("SELECT date, tracker, message FROM problems ORDER BY date DESC"))

    def errors(self) -> list[sqlite3.Row]:
        """Notes that couldn't be read, with the reason."""
        return list(self.db.execute("SELECT date, path, error FROM entries WHERE error IS NOT NULL"))

    def counts(self) -> dict[str, int]:
        """How many days each YAML key has a value on."""
        out = {r["tracker"]: r["n"] for r in self.db.execute("SELECT tracker, COUNT(*) AS n FROM vals GROUP BY tracker")}
        out["__entries__"] = self.db.execute("SELECT COUNT(*) FROM entries WHERE error IS NULL").fetchone()[0]
        return out

    def unknown_keys(self) -> dict[str, int]:
        """YAML keys found in entries that match no tracker, with how often."""
        ids = set(self.trackers.ids)
        out = {}
        for r in self.db.execute("SELECT tracker, COUNT(*) AS n FROM vals GROUP BY tracker"):
            if r["tracker"] not in ids:
                out[r["tracker"]] = r["n"]
        return out


def _range(q: str, start: dt.date | None, end: dt.date | None) -> tuple[str, list[str]]:
    """Add 'from this date' and 'to this date' conditions to a database query."""
    args = []
    if start:
        q += " AND date >= ?"
        args.append(start.isoformat())
    if end:
        q += " AND date <= ?"
        args.append(end.isoformat())
    return q, args
