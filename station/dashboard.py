"""What the dashboard shows, worked out from the index in one go."""

from __future__ import annotations

import datetime as dt
from typing import Any

from .journal import Journal
from .trackers import Tracker


def _signed(x: float) -> str:
    """A number with its sign, using a real minus: +2.0 or −1.3."""
    return f"{x:+.1f}".replace("-", "−")


def _fmt(x: float) -> str:
    """A number for display: 1,200 for big ones, 7 rather than 7.0, else one decimal place."""
    return f"{x:,.0f}" if abs(x) >= 1000 else f"{x:.10g}" if float(x).is_integer() else f"{x:.1f}"


def value_label(t: Tracker, v: Any) -> str:
    """A day's value in a few words, for the square's tooltip."""
    if v is None:
        return "nothing logged"
    if t.type == "checkbox":
        return "yes" if v is True else "no"
    if t.type == "scale":
        return f"{_fmt(v)} of {_fmt(t.max)}"
    if t.type == "number":
        return f"{_fmt(v)} {t.unit}".strip() if t.unit else _fmt(v)
    if t.type == "counter":
        return _fmt(v)
    if t.type in ("choice", "text"):
        return str(v)
    if t.type in ("list", "files"):
        n = len(v) if isinstance(v, list) else 1
        word = "file" if t.type == "files" else "item"
        return f"1 {word}" if n == 1 else f"{n} {word}s"
    if t.type == "computed":
        return "1 word" if v == 1 else f"{_fmt(v)} words"
    if t.type == "composite":
        sessions = v if isinstance(v, list) else [v]
        n = len(sessions)
        bits = [f"{n} session" + ("" if n == 1 else "s")]
        drive = t.get_field(t.square.get("field", "")) if t.square.get("field") else None
        if drive:
            total = t.summary(v) or 0
            bits.append(f"{_fmt(total)} {drive.unit or drive.id}")
        return ", ".join(bits)
    return str(v)


def _elapsed(start: dt.date, end: dt.date, today: dt.date) -> tuple[dt.date, int]:
    """The part of a range up to today: its last day and how many days it has."""
    last = min(end, today)
    return last, max(0, (last - start).days + 1)


def big_number(j: Journal, t: Tracker, start: dt.date, end: dt.date, today: dt.date) -> str:
    """The one number a tile shows for a range."""
    last, _ = _elapsed(start, end, today)
    if last < start:
        return "—"
    if start == end:  # a single day shows that day's value
        v = j.index.values(t.id, start, start).get(start)
        if t.type == "checkbox":
            return "Yes" if v is True else "No" if v is False else "—"
        if v is None:
            return "—"
        if t.type == "choice":
            return str(v)
        if t.type == "text":
            return str(v) if len(str(v)) <= 14 else str(v)[:13].rstrip() + "…"   # it has to fit the tile
        x = t.summary(v)
        return "—" if x is None else _fmt(x)
    s = j.stats(t.id, start, last)
    if t.type in ("checkbox", "composite"):
        return str(s["active"])
    if t.type == "text":
        return str(len(j.index.values(t.id, start, last)))     # days with something written
    if t.type == "choice":
        vals = list(j.index.values(t.id, start, last).values())
        return max(set(map(str, vals)), key=[str(v) for v in vals].count) if vals else "—"
    if not s["logged"]:
        return "—"
    if t.type == "scale":
        return f"{s['mean']:.1f}"
    if t.type == "number":
        return _fmt(s["last"])
    if t.type in ("list", "files"):
        return _fmt(len(s.get("items", [])))
    return _fmt(s.get("total", 0))   # counters and words


def cells(j: Journal, t: Tracker, start: dt.date, end: dt.date, today: dt.date) -> list[dict[str, Any]]:
    """One square per day between start and end for a tracker: its shade, its label, and whether
    it's still to come."""
    return [{"date": c.date.isoformat(), "level": c.level, "tone": c.tone,
             "label": value_label(t, c.value), "future": c.date > today}
            for c in j.heatmap(t.id, start, end)]


def goal_progress(j: Journal, t: Tracker, today: dt.date) -> dict[str, Any] | None:
    """How a tracker is doing against its goal today, this week or this month (up to today), or
    None if it has no goal. state is "met" or "open" for an at-least goal, and "ok" or "over" for
    an at-most one."""
    if not t.goal:
        return None
    per = t.goal["per"]
    if per == "day":
        start = today
    elif per == "month":
        start = today.replace(day=1)
    else:
        names = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        ws = str(j.settings.get("week_start") or "monday").lower()
        first = names.index(ws) if ws in names else 0
        start = today - dt.timedelta(days=(today.weekday() - first) % 7)
    when = "today" if per == "day" else f"this {per}"
    s = j.stats(t.id, start, today)
    done = s["active"] if t.type in ("checkbox", "composite") else s.get("total", 0)
    least = "at_least" in t.goal
    target = t.goal["at_least" if least else "at_most"]
    if least:
        state, text = ("met" if done >= target else "open"), f"{_fmt(done)} of {_fmt(target)} {when}"
    else:
        state, text = ("over" if done > target else "ok"), f"{_fmt(done)} of {_fmt(target)} max {when}"
    return {"done": done, "target": target, "per": per, "kind": "at_least" if least else "at_most",
            "state": state, "text": text}


def tile(j: Journal, t: Tracker, start: dt.date, end: dt.date, today: dt.date) -> dict[str, Any]:
    # A single day's tile maps the week up to it, for context.
    """Everything one dashboard tile needs: its big number, its name, and its squares (or line,
    for numbers)."""
    map_start = start - dt.timedelta(days=6) if start == end else start
    out = {"id": t.id, "label": t.short, "name": t.name, "type": t.type, "color": t.color,
           "big": big_number(j, t, start, end, today),
           "cells": cells(j, t, map_start, end, today)}
    if t.type == "number":
        out["series"] = [[d.isoformat(), x] for d, x in sorted(j.index.numbers(t.id, map_start, min(end, today)).items())]
    goal = goal_progress(j, t, today)
    if goal:
        out["goal"] = goal
    return out


def _longest_run(days: set[dt.date]) -> int:
    """The longest run of consecutive days in a set of days."""
    best = run = 0
    prev = None
    for d in sorted(days):
        run = run + 1 if prev and (d - prev).days == 1 else 1
        best = max(best, run)
        prev = d
    return best


def tracker_detail(j: Journal, tid: str, start: dt.date, end: dt.date, today: dt.date | None = None) -> dict[str, Any]:
    """Everything the full view of one tracker shows for a range."""
    today = today or dt.date.today()
    t = j.tracker(tid)
    last, days = _elapsed(start, end, today)
    s = j.stats(t.id, start, last) if days else {"logged": 0, "active": 0}
    active = j.active_days(t.id, start, last) if days else set()
    stats: list[list[str]] = []
    unit = ""
    if t.type == "composite" and t.square.get("field"):
        f = t.get_field(t.square["field"])
        unit = (f.unit or f.id) if f else ""
    pct = f"{round(100 * len(active) / days)}%" if days else "—"
    if t.type == "scale" and s["logged"]:
        stats = [["Average", f"{s['mean']:.1f}"], ["Highest", _fmt(s["max"])],
                 ["Lowest", _fmt(s["min"])], ["Days logged", str(s["logged"])]]
    elif t.type == "number" and s["logged"]:
        stats = [["Latest", _fmt(s["last"])], ["Lowest", _fmt(s["min"])],
                 ["Highest", _fmt(s["max"])], ["Change", _signed(s["change"])]]
    elif t.type == "checkbox":
        stats = [["Days", str(len(active))], ["Of the days so far", pct],
                 ["Longest streak", str(_longest_run(active))], ["Current streak", str(j.streak(t.id, today))]]
    elif t.type == "composite":
        stats = [["Days", str(len(active))], ["Sessions", str(s.get("sessions", 0))]]
        if unit:
            stats.append([f"Total {unit}", _fmt(s.get("total", 0))])
        kinds = next((v for k, v in s.items() if k.startswith("by_")), {})
        if kinds:
            top = next(iter(kinds))
            stats.append(["Most often", f"{top} ({kinds[top]})"])
        else:
            stats.append(["Longest streak", str(_longest_run(active))])
    elif t.type == "counter" and s["logged"]:
        stats = [["Total", _fmt(s["total"])], ["Days with any", str(len(active))],
                 ["Most in a day", _fmt(s["max"])], ["Average a day", f"{s['total'] / days:.1f}"]]
    elif t.type in ("list", "files"):
        stats = [["Files" if t.type == "files" else "Items", str(len(s.get("items", [])))], ["Days", str(s["logged"])]]
    elif t.type == "computed":
        stats = [["Words", _fmt(s.get("total", 0))], ["Days written", str(len(active))],
                 ["Average a day written", _fmt(round(s.get("total", 0) / len(active))) if active else "—"],
                 ["Longest entry", _fmt(s.get("max", 0)) if s.get("logged") else "—"]]
    elif t.type == "text":
        stats = [["Days", str(len(j.index.values(t.id, start, last)))]]
    elif t.type == "choice":
        vals = j.index.values(t.id, start, last) if days else {}
        counts: dict[str, int] = {}
        for v in vals.values():
            counts[str(v)] = counts.get(str(v), 0) + 1
        stats = [[k, str(n)] for k, n in sorted(counts.items(), key=lambda kv: -kv[1])[:4]]

    rows = []
    values = j.index.values(t.id, start, last) if days else {}
    for d in sorted(values, reverse=True):
        v = values[d]
        if t.type == "computed" and not v:
            continue
        row: dict[str, Any] = {"date": d.isoformat(), "label": value_label(t, v)}
        if t.type in ("list", "files"):
            row["items"] = [str(i) for i in (v if isinstance(v, list) else [v])]
        if t.type == "composite":
            row["items"] = [_session_text(t, x) for x in (v if isinstance(v, list) else [v])]
        rows.append(row)

    out = {"id": t.id, "name": t.name, "label": t.short, "type": t.type, "color": t.color,
           "big": big_number(j, t, start, end, today), "stats": stats, "rows": rows,
           "cells": cells(j, t, start, end, today)}
    if t.type == "number":
        out["series"] = [[d.isoformat(), x] for d, x in sorted(j.index.numbers(t.id, start, last).items())]
        out["unit"] = t.unit
    goal = goal_progress(j, t, today)
    if goal:
        out["goal"] = goal
    return out


def _session_text(t: Tracker, s: Any) -> str:
    """One session of a session tracker as a line of text, like 'run · 30 min · 3 mi'."""
    if not isinstance(s, dict):
        return str(s)
    bits = []
    for f in t.fields:
        if f.id in s:
            v = s[f.id]
            bits.append(f"{_fmt(v) if isinstance(v, (int, float)) else v}{' ' + f.unit if f.unit else ''}")
    return " · ".join(bits) or ", ".join(f"{k}: {v}" for k, v in s.items())


def dashboard(j: Journal, today: dt.date | None = None, start: dt.date | None = None,
              end: dt.date | None = None) -> dict[str, Any]:
    """Everything the dashboard shows for a range: the tiles, recent entries, this day in past
    years and the newest todos."""
    today = today or dt.date.today()
    start = start or today.replace(day=1)
    end = end or today
    if end < start:
        start, end = end, start
    trackers = [t for t in j.trackers.active() if t.dashboard]

    # The mood bar beside each recent entry comes from the first scale tracker.
    mood = next((t for t in j.trackers.active() if t.type == "scale"), None)
    settings = j.settings
    recent_rows = j.index.recent(_count(settings.get("dashboard_recent"), 6), until=today)
    mood_cells = {}
    if mood and recent_rows:
        first = dt.date.fromisoformat(recent_rows[-1]["date"])
        last = dt.date.fromisoformat(recent_rows[0]["date"])
        mood_cells = {c.date: c for c in j.heatmap(mood.id, first, last)}
    recent = []
    for r in recent_rows:
        d = dt.date.fromisoformat(r["date"])
        c = mood_cells.get(d)
        recent.append({"date": r["date"], "words": r["words"], "excerpt": r["excerpt"] or "",
                       "mood_level": c.level if c else 0,
                       "mood_label": value_label(mood, c.value) if (mood and c and c.value is not None) else None})

    on_this_day = []
    for years in range(1, 11):
        try:
            d = today.replace(year=today.year - years)
        except ValueError:      # 29 February
            continue
        e = j.entry(d)
        if e and (e.body.strip() or len(e.meta) > 1):
            on_this_day.append({"date": d.isoformat(), "years": years,
                                "excerpt": e.excerpt(200) or "No writing that day, but you logged some trackers."})

    # Highest priority first; within a priority, the todo that has waited longest comes first.
    open_todos = sorted(j.todos(), key=lambda t: (-t["priority"], t["date"], t["line"]))
    peek = [{"id": t["id"], "date": t["date"].isoformat(), "title": t["title"], "tags": t["tags"],
             "priority": t["priority"]}
            for t in open_todos[:_count(settings.get("dashboard_todos"), 5)]]

    return {
        "today": today.isoformat(),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "today_written": j.path_for(today).exists(),
        "recent": recent,
        "on_this_day": on_this_day,
        "mood_name": mood.name if mood else None,
        "tiles": [tile(j, t, start, end, today) for t in trackers],
        "streak": j.streak(next((t.id for t in j.trackers.active() if t.type == "computed"), ""), today)
                  if any(t.type == "computed" for t in j.trackers.active()) else 0,
        "todo_peek": peek,
        # Values in notes that couldn't be used (see Index.index_entry), for a notice.
        "problems": [{"date": r["date"], "tracker": (j.trackers.get(r["tracker"]).name if j.trackers.get(r["tracker"]) else r["tracker"]),
                      "message": r["message"]} for r in j.index.problems()[:20]],
        "problem_count": len(j.index.problems()),
        "open_todos": len(open_todos),
    }


def _count(v: Any, default: int) -> int:
    """A setting that should be a whole number from 0 to 50, falling back to a default if it
    isn't."""
    try:
        return max(0, min(50, int(v)))
    except (TypeError, ValueError):
        return default


# ---- the Todos page -------------------------------------------------------------

def _buckets(start: dt.date, end: dt.date, week_start: int) -> tuple[str, list[tuple[dt.date, dt.date]]]:
    """Split a range into days, weeks or months, whichever reads best for its length."""
    days = (end - start).days + 1
    out: list[tuple[dt.date, dt.date]] = []
    if days <= 31:
        return "day", [(start + dt.timedelta(days=i),) * 2 for i in range(days)]
    if days <= 120:
        d = start - dt.timedelta(days=(start.weekday() - week_start) % 7)
        while d <= end:
            out.append((max(d, start), min(d + dt.timedelta(days=6), end)))
            d += dt.timedelta(days=7)
        return "week", out
    d = start.replace(day=1)
    while d <= end:
        nxt = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        out.append((max(d, start), min(nxt - dt.timedelta(days=1), end)))
        d = nxt
    return "month", out


def todo_report(j: Journal, start: dt.date, end: dt.date, today: dt.date | None = None) -> dict[str, Any]:
    """Everything the Todos page shows for a range: counts by tag, finished todos over time, and
    the lists."""
    today = today or dt.date.today()
    names = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    ws = str(j.settings.get("week_start") or "monday").lower()
    week_start = names.index(ws) if ws in names else 0
    todos = j.todos(done=None)
    tags: dict[str, dict[str, Any]] = {}
    for t in todos:
        for tag in t["tags"] or ["untagged"]:
            g = tags.setdefault(tag, {"tag": tag, "open": 0, "added": 0, "done": 0})
            if not t["done"]:
                g["open"] += 1
            if start <= t["date"] <= end:
                g["added"] += 1
            if t["done"] and t["done_on"] and start <= t["done_on"] <= end:
                g["done"] += 1
    order = sorted(tags.values(), key=lambda g: (g["tag"] == "untagged", -g["done"], -g["open"], g["tag"]))
    unit, spans = _buckets(start, end, week_start)
    series = []
    for a, b in spans:
        counts: dict[str, int] = {}
        for t in todos:
            if t["done"] and t["done_on"] and a <= t["done_on"] <= b:
                for tag in t["tags"] or ["untagged"]:
                    counts[tag] = counts.get(tag, 0) + 1
        series.append({"start": a.isoformat(), "end": b.isoformat(), "counts": counts, "future": a > today})
    item = lambda t: {"id": t["id"], "date": t["date"].isoformat(), "title": t["title"], "tags": t["tags"],
                      "done_on": t["done_on"].isoformat() if t["done_on"] else None, "dated": t["dated"],
                      "priority": t["priority"]}
    open_by_tag = []
    for g in order:
        items = [t for t in todos if not t["done"] and g["tag"] in (t["tags"] or ["untagged"])]
        items.sort(key=lambda t: (t["priority"], t["date"], -t["line"]), reverse=True)
        if items:
            open_by_tag.append({"tag": g["tag"], "todos": [item(t) for t in items]})
    done = [t for t in todos if t["done"] and t["done_on"] and start <= t["done_on"] <= end]
    done.sort(key=lambda t: (t["done_on"], t["date"]), reverse=True)
    return {
        "start": start.isoformat(), "end": end.isoformat(), "unit": unit,
        "tags": order, "series": series,
        "totals": {"open": sum(1 for t in todos if not t["done"]), "done": len(done),
                   "added": sum(1 for t in todos if start <= t["date"] <= end)},
        "open": open_by_tag, "done": [item(t) for t in done],
        "priorities": {"names": j.priority_tags,
                       "open": {str(lv): sum(1 for t in todos if not t["done"] and t["priority"] == lv) for lv in (3, 2, 1)}},
    }
