"""The local server behind Station's window.

It listens only on 127.0.0.1 and uses Python's standard library. Every API
request must carry a secret token that is written into the page when it
loads, and the Host header must match, so web pages open in a browser can't
read or change your journal through it.
"""

from __future__ import annotations

import datetime as dt
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import spelling
from .attachments import Attachments
from .dashboard import dashboard, todo_report, tracker_detail
from .search import search
from .entries import Entry, EntryError
from .journal import Journal
from .notes import find_note, obsidian_uri, search_notes
from .trackers import TrackerError

WEB = Path(__file__).parent / "web"
SETTING_KEYS = {"theme", "follow_system", "light_theme", "dark_theme", "writing_font", "spellcheck",
                "dashboard_todos", "dashboard_recent", "done_style"}
MAX_UPLOAD = 1 << 30   # 1 GB
FONTS = {"mono", "serif", "sans"}


class StationServer(ThreadingHTTPServer):
    """The local web server the app window talks to. Only this computer can reach it.

    Each request runs in its own thread, so a slow one (a big upload, the desktop clipboard)
    can't freeze the window. Requests that use the journal still take turns, using ``lock``."""
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, journal: Journal, port: int = 0):
        """Start listening on 127.0.0.1, and make the secret token the page must send."""
        super().__init__(("127.0.0.1", port), Handler)
        self.journal = journal
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self._last_sync = 0.0
        self.opener = open_link  # replaced in tests

    @property
    def url(self) -> str:
        """The address the window opens."""
        return f"http://127.0.0.1:{self.server_address[1]}/"

    def maybe_sync(self, every: float = 3.0) -> None:
        """Bring the index up to date, at most once every few seconds, so notes edited elsewhere
        show up."""
        now = time.monotonic()
        if now - self._last_sync >= every:
            self.journal.refresh_trackers()   # trackers.yaml may have been edited by hand
            self.journal.sync()
            self._last_sync = now


# ---- payloads -----------------------------------------------------------------

def _jsonable(v: Any) -> Any:
    """Turn dates (and lists and dicts holding them) into text, so they can be sent to the page."""
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_jsonable(x) for x in v]
    return v


def day_payload(j: Journal, d: dt.date) -> dict[str, Any]:
    """Everything the journal page needs for one day: the writing, the todos, the tracker values
    and more."""
    from .entries import split_todo_section
    j.refresh_trackers()   # trackers.yaml may have been edited by hand
    path = j.path_for(d)
    entry = Entry.read(path, date=d) if path.exists() else None
    # The writing area shows the note without its Todo section; the panel shows the todos.
    section = split_todo_section(entry.body if entry else j.new_body(d))
    # Tracker values only. Other properties in the note (like Obsidian's "tags")
    # aren't shown in the panel; Station leaves them in the note as they are.
    values = {}
    if entry:
        for k, v in entry.meta.items():
            t = j.trackers.get(k) if k != "date" else None
            if t:
                values[k] = _jsonable(t.read(v))
    return {
        "date": d.isoformat(),
        "exists": entry is not None,
        "future": d > dt.date.today(),
        # A day without a note yet shows its title, ready to write under.
        "body": section.writing if entry else (section.writing + "\n\n" if section.writing else ""),
        "day_todos": section.items,
        "values": values,
        "words": j.words(entry) if entry else 0,
        "cursor": None if entry else _cursor_in_writing(j, d),
        "todos": [{"line": t.line, "text": t.text, "done": t.done, "tags": t.tags}
                  for t in (entry.todos if entry else [])],
        # A string: nanosecond timestamps are too large for JavaScript numbers.
        "mtime": str(path.stat().st_mtime_ns) if entry else None,
        "trackers": tracker_payload(j),
        "trackers_error": getattr(j, "trackers_error", None),
    }


def _cursor_in_writing(j: Journal, d: dt.date) -> int | None:
    """Where the cursor starts on a new day, measured in the writing the page shows."""
    from .entries import split_todo_section
    c = j.new_cursor(d)
    if c is None:
        return None
    writing = split_todo_section(j.new_body(d)).writing
    return min(c, len(writing) + 2 if writing else 0)


def tracker_payload(j: Journal, retired: bool = False) -> list[dict[str, Any]]:
    """The trackers, as the page needs them (with extra details for the tracker editor)."""
    out = []
    counts = j.index.counts() if retired else {}
    for t in (j.trackers if retired else j.trackers.active()):
        d = t.to_dict()
        d["input"] = t.is_input
        d["short"] = t.short
        if retired:
            d["days"] = counts.get("__entries__", 0) if t.type == "computed" else counts.get(t.id, 0)
            if t.type == "composite":
                listed = {f.id for f in t.fields}
                found: dict[str, int] = {}
                for _, sess in j.index.sessions(t.id):
                    if isinstance(sess, dict):
                        for k in sess:
                            if k not in listed:
                                found[k] = found.get(k, 0) + 1
                d["unlisted_fields"] = found
        out.append(d)
    return out


def save_day(j: Journal, d: dt.date, data: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Save a day from the page: check nobody else changed the file, apply the values, rebuild
    the note, save it."""
    path = j.path_for(d)
    exists = path.exists()
    if exists and not data.get("force") and data.get("mtime") is not None:
        if str(path.stat().st_mtime_ns) != str(data["mtime"]):
            return HTTPStatus.CONFLICT, {"conflict": True, "current": day_payload(j, d)}
    if not exists:
        from .journal import check_not_future
        check_not_future(d)
    entry = Entry.read(path, date=d) if exists else j.new_entry(d)

    errors: dict[str, str] = {}
    changed_values = False
    j.refresh_trackers()
    for tid, raw in (data.get("values") or {}).items():
        t = j.trackers.get(tid)
        if t is None:
            # A tracker this copy of Station doesn't know (yet): keep the value
            # as it was sent rather than losing it.
            if re.match(r"^[a-z][a-z0-9_]*$", str(tid)) and raw not in (None, "", []):
                if entry.get(tid) != raw:
                    entry.set(tid, raw)
                    changed_values = True
            continue
        if not t.is_input:
            continue
        try:
            value = t.normalize(raw)
        except TrackerError as e:
            errors[tid] = str(e).split(": ", 1)[-1]
            continue
        # Only rewrite a value whose meaning changed, so a value written another
        # way in Obsidian (like "- walk" for a walk session) is left as it is.
        if t.read(entry.get(tid)) != value:
            entry.set(tid, t.compact(value))
            changed_values = True
    from .entries import split_todo_section, join_todo_section
    body = data.get("body")
    if body is not None and "todos" in data:
        # The page sends the writing and the todos apart; put the note back together,
        # keeping the Todo section's heading (or the template's) and any other lines in it.
        current = split_todo_section(entry.body)
        heading = current.heading or split_todo_section(j.new_body(d)).heading
        todos = [t for t in (data.get("todos") or []) if isinstance(t, dict)]
        body = join_todo_section(body, heading, todos, current.other, style=j.done_style)
    changed_body = body is not None and body != entry.body
    if changed_body:
        entry.body = body

    # A new day is only saved once it has something of yours in it: writing
    # beyond the template, a todo, or a value. (What the template itself adds,
    # like its title or its properties, doesn't count.)
    fresh = j.new_entry(d)
    now = split_todo_section(entry.body)
    has_content = (now.writing.strip() not in ("", split_todo_section(fresh.body).writing.strip())
                   or bool(now.items)
                   or any(k != "date" and fresh.meta.get(k) != v for k, v in entry.meta.items()))
    if (changed_values or changed_body) and (exists or has_content):
        j.save(entry)       # this also makes the year and month folders, if needed
    payload = day_payload(j, d)
    payload["errors"] = errors
    return HTTPStatus.OK, payload


def calendar(j: Journal) -> dict[str, Any]:
    """Every day with an entry, by year and month, newest first."""
    mood = next((t for t in j.trackers.active() if t.type == "scale"), None)
    moods = {}
    if mood:
        from .trackers import square
        for d, v in j.index.values(mood.id).items():
            moods[d.isoformat()] = square(mood, v)[0]
    years: dict[int, dict[int, list]] = {}
    for r in j.index.db.execute("SELECT date, words, excerpt FROM entries WHERE error IS NULL ORDER BY date DESC"):
        d = dt.date.fromisoformat(r["date"])
        years.setdefault(d.year, {}).setdefault(d.month, []).append(
            {"date": r["date"], "words": r["words"], "excerpt": (r["excerpt"] or "")[:120],
             "mood": moods.get(r["date"], 0)})
    return {"years": [{"year": y, "count": sum(len(v) for v in months.values()),
                       "months": [{"month": m, "count": len(days), "days": days} for m, days in months.items()]}
                      for y, months in years.items()]}


def theme_css(j: Journal) -> str:
    """The colour theme as CSS variables (with a dark version if following the desktop)."""
    s = j.settings
    themes = j.themes()
    if s.get("follow_system"):
        light = themes.get(str(s.get("light_theme")).lower()) or themes["meadow"]
        dark = themes.get(str(s.get("dark_theme")).lower()) or themes["ember"]
        return (light.css_variables() + "\n@media (prefers-color-scheme: dark) {\n"
                + dark.css_variables() + "\n}\n")
    return j.theme().css_variables() + "\n"


# ---- request handling -----------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    """Answers one request from the page: a file, a theme, or an /api/ question."""
    server: StationServer
    server_version = "Station"

    def log_message(self, fmt, *args):  # keep the terminal quiet
        """Normally Python prints every request; Station keeps the terminal quiet instead."""
        pass

    # helpers
    def _send(self, status: int, body: bytes, ctype: str, extra: dict[str, str] | None = None):
        """Send an answer: a status, its type, and its contents."""
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, data: Any):
        """Send an answer as JSON (data the page's script can read)."""
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _error(self, status: int, message: str):
        """Send an error, with a message the page can show."""
        self._json(status, {"error": message})

    def _host_ok(self) -> bool:
        """True if the request was addressed to this server (a guard against tricks by other web
        pages)."""
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _token_ok(self) -> bool:
        """True if the request carries the secret token from the page (so other web pages can't
        use the API)."""
        return secrets.compare_digest(self.headers.get("X-Station-Token", ""), self.server.token)

    def _body(self) -> dict[str, Any]:
        """Read the JSON the page sent with its request."""
        n = int(self.headers.get("Content-Length") or 0)
        if n > 10_000_000:
            raise ValueError("request too large")
        raw = self.rfile.read(n) if n else b"{}"
        data = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data

    def _range(self) -> tuple[dt.date, dt.date]:
        """The start and end dates the page asked for (?start=…&end=…), defaulting to this
        month."""
        from urllib.parse import parse_qs
        q = parse_qs(urlparse(self.path).query)
        today = dt.date.today()
        start = dt.date.fromisoformat(q["start"][0]) if "start" in q else today.replace(day=1)
        end = dt.date.fromisoformat(q["end"][0]) if "end" in q else today
        if end < start:
            start, end = end, start
        if (end - start).days > 3700:
            raise ValueError("a range can be at most ten years")
        return start, end

    @staticmethod
    def _date(s: str) -> dt.date:
        """A date from the address, like /api/day/2026-12-25 ('today' works too)."""
        if s == "today":
            return dt.date.today()
        return dt.date.fromisoformat(s)

    # routing
    def do_GET(self):
        """Python calls this for requests that read something."""
        self._route("GET")

    def do_PUT(self):
        """Python calls this for requests that change something."""
        self._route("PUT")

    def do_POST(self):
        """Python calls this for requests that send something new (such as a file)."""
        self._route("POST")

    def _route(self, method: str):
        """Decide what a request is for and answer it, turning any problem into a clear error
        message."""
        if not self._host_ok():
            return self._error(HTTPStatus.FORBIDDEN, "wrong host")
        path = urlparse(self.path).path  # the query string is read by _range
        try:
            if method == "GET" and path in ("/", "/index.html"):
                html = (WEB / "index.html").read_text(encoding="utf-8")
                html = html.replace("{{TOKEN}}", self.server.token)
                # The window library (pywebview) runs its own connecting code with
                # eval, so the page allows eval but still loads scripts only
                # from Station itself.
                return self._send(200, html.encode(), "text/html; charset=utf-8",
                                  {"Content-Security-Policy": "default-src 'self'; img-src 'self' data:; "
                                   "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-eval'"})
            if method == "GET" and path == "/theme.css":
                with self.server.lock:
                    css = theme_css(self.server.journal)
                return self._send(200, css.encode(), "text/css; charset=utf-8")
            if path.startswith("/static/") and method == "GET":
                return self._static(path[len("/static/"):])
            if path == "/files" and method == "GET":
                return self._attachment_file()
            if path.startswith("/api/"):
                if not self._token_ok():
                    return self._error(HTTPStatus.FORBIDDEN, "missing token")
                if path == "/api/clipboard":      # only talks to the desktop, never the journal
                    return self._api(method, path[len("/api/"):])
                with self.server.lock:
                    return self._api(method, path[len("/api/"):])
            return self._error(HTTPStatus.NOT_FOUND, "not found")
        # The most specific kinds of problem come first: tracker and entry
        # problems are also ValueErrors, so they must be caught before those.
        except (TrackerError, EntryError) as e:
            return self._error(HTTPStatus.UNPROCESSABLE_ENTITY, str(e))
        except (ValueError, json.JSONDecodeError) as e:
            return self._error(HTTPStatus.BAD_REQUEST, str(e))
        except OSError as e:
            # A file couldn't be read or written: permissions, a full disk, a missing folder.
            self._report(e)
            return self._error(HTTPStatus.INTERNAL_SERVER_ERROR, f"a file couldn't be read or written ({e.strerror or e})")
        except Exception as e:  # anything unexpected: say so, rather than leaving the page with no answer
            self._report(e)
            return self._error(HTTPStatus.INTERNAL_SERVER_ERROR, f"something went wrong: {e}")

    def _report(self, e: Exception) -> None:
        """Print the full details of an unexpected problem in the terminal, for diagnosing it."""
        import sys
        import traceback
        print(f"Station: problem answering {self.command} {self.path.split('?')[0]}:", file=sys.stderr)
        traceback.print_exception(e, file=sys.stderr)

    def _attachment_file(self):
        """Send an attached file (for thumbnails), if it's inside the journal or vault."""
        from urllib.parse import parse_qs
        q = parse_qs(urlparse(self.path).query)
        if not secrets.compare_digest((q.get("t") or [""])[0], self.server.token):
            return self._error(HTTPStatus.FORBIDDEN, "missing token")
        with self.server.lock:
            p = Attachments(self.server.journal).resolve((q.get("ref") or [""])[0])
        if p is None or not p.is_file():
            return self._error(HTTPStatus.NOT_FOUND, "no such attachment")
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        # Pictures show in the page; anything else is only offered as a download.
        extra = {} if ctype.startswith("image/") and ctype != "image/svg+xml" else {"Content-Disposition": "attachment"}
        if ctype == "image/svg+xml":
            extra = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"}
        return self._send(200, p.read_bytes(), ctype, extra)

    def _static(self, rel: str):
        """Send one of the page's own files (scripts, styles, fonts) from station/web."""
        target = (WEB / rel).resolve()
        if WEB.resolve() not in target.parents or not target.is_file():
            return self._error(HTTPStatus.NOT_FOUND, "not found")
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if target.suffix == ".ttf":
            ctype = "font/ttf"
        if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
            ctype += "; charset=utf-8"
        return self._send(200, target.read_bytes(), ctype)

    def _api(self, method: str, route: str):
        """Answer the page's /api/ requests; each 'if' below is one of them."""
        j = self.server.journal
        parts = route.strip("/").split("/")
        if method == "GET" and parts == ["bootstrap"]:
            self.server.maybe_sync(0)
            return self._json(200, {"trackers": tracker_payload(j), "settings": j.settings,
                                    "tracker_colors": j.theme().colors["tracker-colors"],
                                    "trackers_error": getattr(j, "trackers_error", None),
                                    "themes": {k: {"name": t.name, "mode": t.mode} for k, t in j.themes().items()},
                                    "dictionaries": sorted(spelling.available()),
                                    "priority_tags": j.priority_tags,
                                    "today": dt.date.today().isoformat(), "journal": str(j.root)})
        if parts[0] == "day" and len(parts) == 2:
            d = self._date(parts[1])
            if method == "GET":
                return self._json(200, day_payload(j, d))
            if method == "PUT":
                status, payload = save_day(j, d, self._body())
                return self._json(status, payload)
        if parts == ["dashboard"] and method == "GET":
            self.server.maybe_sync(0)  # pick up files changed in other programs
            start, end = self._range()
            out = dashboard(j, start=start, end=end)
            out["trackers_error"] = getattr(j, "trackers_error", None)
            return self._json(200, out)
        if parts[0] == "tracker" and len(parts) == 2 and method == "GET":
            self.server.maybe_sync(0)
            start, end = self._range()
            return self._json(200, tracker_detail(j, parts[1], start, end))
        if parts == ["spell"] and method == "GET":
            lang = j.settings.get("spellcheck") or ""
            d = spelling.load(lang) if lang else None
            return self._json(200, {"language": lang if d else "", "available": sorted(spelling.available()),
                                    "words": "\n".join(sorted(d.words)) if d else "",
                                    "personal": sorted(spelling.personal_words(j.root))})
        if parts == ["spell", "suggest"] and method == "GET":
            from urllib.parse import parse_qs
            word = (parse_qs(urlparse(self.path).query).get("w") or [""])[0][:60]
            d = spelling.load(j.settings.get("spellcheck") or "")
            return self._json(200, {"suggestions": d.suggest(word, spelling.personal_words(j.root), limit=5) if d and word else []})
        if parts == ["spell", "add"] and method == "POST":
            spelling.add_personal(j.root, str(self._body().get("word", "")))
            return self._json(200, {"ok": True})
        if parts == ["trackers"] and method == "GET":
            self.server.maybe_sync(0)
            return self._json(200, {"trackers": tracker_payload(j, retired=True),
                                    "tracker_colors": j.theme().colors["tracker-colors"],
                                    "trackers_error": getattr(j, "trackers_error", None)})
        if parts == ["trackers", "order"] and method == "PUT":
            j.reorder_trackers([str(x) for x in self._body().get("ids", [])])
            return self._json(200, {"trackers": tracker_payload(j, retired=True)})
        if parts == ["trackers", "save"] and method == "PUT":
            data = self._body()
            result = j.save_tracker(data.get("tracker") or {}, data.get("original_id"),
                                    data.get("field_renames") or {})
            return self._json(200, {"trackers": tracker_payload(j, retired=True),
                                    "id": result["tracker"].id, "changed": result["changed"]})
        if parts == ["clipboard"] and method == "GET":
            text = clipboard_read()
            return self._json(200, {"available": text is not None, "text": text or ""})
        if parts == ["clipboard"] and method == "PUT":
            return self._json(200, {"ok": clipboard_write(str(self._body().get("text", ""))[:5_000_000])})
        if parts == ["calendar"] and method == "GET":
            return self._json(200, calendar(j))
        if parts == ["search"] and method == "GET":
            from urllib.parse import parse_qs
            self.server.maybe_sync(0)
            q = (parse_qs(urlparse(self.path).query).get("q") or [""])[0][:300]
            return self._json(200, search(j, q))
        if parts == ["todos"] and method == "GET":
            self.server.maybe_sync(0)
            start, end = self._range()
            return self._json(200, todo_report(j, start, end))
        if parts == ["todo"] and method == "POST":
            return self._json(200, {"ok": True, "text": j.add_todo(str(self._body().get("text", ""))[:2000])})
        if parts == ["todo", "priority"] and method == "PUT":
            data = self._body()
            j.set_todo_priority(str(data.get("id", "")), int(data.get("level", 0)),
                                data.get("text") if isinstance(data.get("text"), str) else None)
            return self._json(200, {"ok": True})
        if parts == ["todo"] and method == "PUT":
            data = self._body()
            j.set_todo(str(data.get("id", "")), bool(data.get("done", True)),
                       data.get("text") if isinstance(data.get("text"), str) else None)
            return self._json(200, {"ok": True})
        if parts[0] == "attach" and len(parts) == 2 and method == "POST":
            from urllib.parse import unquote
            from .journal import check_not_future
            d = self._date(parts[1])
            if not j.path_for(d).exists():
                check_not_future(d)
            name = unquote(self.headers.get("X-Filename", "") or "file")
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_UPLOAD:
                raise ValueError("that file is larger than 1 GB")
            def chunks(left=n):
                """Read an uploaded file a megabyte at a time, so big files don't fill the
                memory."""
                while left > 0:
                    b = self.rfile.read(min(left, 1 << 20))
                    if not b:
                        break
                    left -= len(b)
                    yield b
            a = Attachments(j)
            ref = a.add_bytes(d, name, chunks())
            return self._json(200, {"ref": ref, "info": a.info(ref), "link": a.link_text(ref)})
        if parts == ["attach-path"] and method == "POST":
            data = self._body()
            src = local_target(str(data.get("path", ""))) or Path(str(data.get("path", "")))
            a = Attachments(j)
            ref = a.add_path(self._date(str(data.get("date", ""))), src)
            return self._json(200, {"ref": ref, "info": a.info(ref), "link": a.link_text(ref)})
        if parts == ["attachments", "info"] and method == "POST":
            a = Attachments(j)
            refs = [str(r) for r in (self._body().get("refs") or [])][:500]
            return self._json(200, {"items": [a.info(r) for r in refs],
                                    "links": {r: a.link_text(r) for r in refs}})
        if parts == ["notes"] and method == "GET":
            from urllib.parse import parse_qs
            q = (parse_qs(urlparse(self.path).query).get("q") or [""])[0][:100]
            return self._json(200, {"notes": search_notes(j, q)})
        if parts == ["open"] and method == "POST":
            url = str(self._body().get("url", ""))
            if url.startswith("[[") or url.startswith("![["):
                note = find_note(j, url)
                if note is not None:                       # a note: Obsidian opens it
                    url = obsidian_uri(j, note)
                    if url is None:
                        raise ValueError("Station can't find an Obsidian vault for your entries")
                else:
                    target = Attachments(j).resolve(url)
                    if target is None or not target.exists():
                        raise ValueError("that link doesn't match a note or file in your vault")
                    url = str(target)
            result = self.server.opener(url, j.settings.get("link_schemes") or [])
            return self._json(200, {"ok": True, **(result or {})})
        if parts == ["settings"] and method == "PUT":
            data = self._body()
            for k, v in data.items():
                if k not in SETTING_KEYS:
                    raise ValueError(f"unknown setting {k}")
                if k == "writing_font" and v not in FONTS:
                    raise ValueError("writing_font must be mono, serif or sans")
                if k == "done_style" and v not in ("plain", "tasks", "dataview"):
                    raise ValueError("done_style must be plain, tasks or dataview")
                if k in ("dashboard_todos", "dashboard_recent"):
                    if not isinstance(v, int) or not 0 <= v <= 50:
                        raise ValueError("choose a number from 0 to 50")
                if k == "spellcheck" and v and v not in spelling.available():
                    raise ValueError(f"there's no {v} dictionary on this computer")
                if k in ("theme", "light_theme", "dark_theme") and v not in j.themes():
                    raise ValueError(f"no theme called {v}")
                j.set_setting(k, v)
            return self._json(200, {"settings": j.settings})
        return self._error(HTTPStatus.NOT_FOUND, "no such API route")


ALWAYS_ALLOWED = {"http", "https", "mailto", "zotero", "obsidian"}
SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):")


# Files that run something when opened. A link to one opens its folder instead.
RUNNABLE = {".desktop", ".sh", ".bash", ".zsh", ".fish", ".py", ".pl", ".rb", ".appimage", ".run",
            ".bin", ".exe", ".msi", ".jar", ".deb", ".rpm", ".flatpakref", ".flatpak", ".snap", ".command"}


def local_target(url: str) -> Path | None:
    """The file or folder a link points at, for file:// links and plain paths."""
    from urllib.parse import unquote
    if url.lower().startswith("file://"):
        path = unquote(urlparse(url).path)
    elif url.startswith("/") or url.startswith("~/") or url == "~":
        path = url
    else:
        return None
    return Path(path).expanduser()


def _xdg_open(target: str) -> None:
    """Open a file, folder or link with the desktop's usual program for it."""
    if shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", target], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    else:
        import webbrowser
        webbrowser.open(target)


# The desktop's clipboard, for when the window won't let the page read it.
CLIPBOARD_READ = [["wl-paste", "--no-newline"], ["xclip", "-o", "-selection", "clipboard"], ["xsel", "-bo"]]
CLIPBOARD_WRITE = [["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "-bi"]]


def clipboard_read() -> str | None:
    """The desktop clipboard's text, using wl-paste (or xclip / xsel), or None if none is
    installed."""
    for cmd in CLIPBOARD_READ:
        if shutil.which(cmd[0]):
            try:
                out = subprocess.run(cmd, capture_output=True, timeout=3)
            except (OSError, subprocess.SubprocessError):
                continue
            if out.returncode == 0:
                return out.stdout.decode("utf-8", errors="replace")
    return None


def clipboard_write(text: str) -> bool:
    """Put text on the desktop clipboard; False if no clipboard tool is installed."""
    for cmd in CLIPBOARD_WRITE:
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, input=text.encode("utf-8"), timeout=3, check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
            except (OSError, subprocess.SubprocessError):
                continue
    return False


def open_link(url: str, extra_schemes=()) -> dict[str, Any]:
    """Open a link with the desktop's handler for it (browser, Zotero, a PDF viewer, Files…).

    Web, email, Zotero and Obsidian links open, as do links to files and
    folders, and kinds listed in settings.yaml under link_schemes. A link to a
    program or script opens the folder it's in rather than running it.
    """
    if any(c in url for c in "\n\r\0") or url.startswith("-"):
        raise ValueError("that link can't be opened")
    target = local_target(url)
    if target is not None:
        if not target.exists():
            raise ValueError(f"there's no file at {target}")
        if target.is_dir():
            _xdg_open(str(target))
            return {"opened": "folder"}
        if target.suffix.lower() in RUNNABLE or os.access(target, os.X_OK):
            _xdg_open(str(target.parent))
            return {"opened": "containing-folder", "name": target.name}
        _xdg_open(str(target))
        return {"opened": "file"}
    m = SCHEME_RE.match(url)
    scheme = m.group(1).lower() if m else ""
    allowed = ALWAYS_ALLOWED | {str(x).lower().rstrip(":/") for x in extra_schemes}
    if scheme not in allowed:
        shown = scheme or "this"
        raise ValueError(f"{shown}: links aren't on the list Station may open; "
                         f"add {shown} under link_schemes in settings.yaml")
    _xdg_open(url)
    return {"opened": "link"}


def make_server(journal: Journal, port: int = 0) -> StationServer:
    """Bring the index up to date, then make the server."""
    journal.sync()
    return StationServer(journal, port)
