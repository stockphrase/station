"""Station from the terminal.

    station                         open the app window
    station app --browser           open the app in your web browser instead
    station init ~/Journal          create a journal (and remember it)
    station today                   create today's entry and print its path
    station log mood 7              set a value for today
    station log coffee +1           adjust a counter
    station log reading "Piranesi"  add to a list
    station log exercise type=run duration=30 distance=3.1
    station show [2026-12-24]       a day's values, word count and todos
    station todos [--tag work]      open todos from every entry
    station done 2026-12-24:7       tick a todo (use the id from `todos`)
    station heatmap exercise        coloured squares in the terminal
    station summary                 streaks and this month's numbers
    station trackers                list trackers
    station rename-tracker old new  rename a tracker in every entry
    station retire coffee           hide a tracker, keep its history
    station remove-field exercise sets reps   stop showing some of a tracker's fields
    station rename-field exercise focus notes rename a field, in every logged session too
    station themes                  list themes and any problems in them
    station reindex [--full]        refresh the index
    station entries --folder ~/Vault/Daily --format YYYY/MM/YYYYMMDD
                                    keep entries in an Obsidian vault
    station import-jrnl ~/journal.md --dry-run   preview bringing in a jrnl journal
    station demo ~/StationDemo      fill a separate folder with sample data
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from .entries import EntryError
from .journal import Journal, save_journal_path, saved_journal_path
from .trackers import TrackerError

RESET = "\033[0m"


def _rgb(hex_color: str, bg: bool = False) -> str:
    """The terminal code that switches text (or the background) to a hex colour like #FAA41A."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"\033[{48 if bg else 38};2;{r};{g};{b}m"


def _date(s: str | None) -> dt.date:
    """Turn what was typed after --date (2026-12-25, 'today', 'yesterday') into a date."""
    if not s or s == "today":
        return dt.date.today()
    if s == "yesterday":
        return dt.date.today() - dt.timedelta(days=1)
    try:
        return dt.date.fromisoformat(s)
    except ValueError:
        raise SystemExit(f"{s!r} isn't a date like 2026-12-25") from None


def _open(args) -> Journal:
    """Open the journal named with --journal, or the one set up with 'station init', and bring
    its index up to date."""
    root = Path(args.journal).expanduser() if args.journal else saved_journal_path()
    if root is None:
        raise SystemExit("No journal yet. Create one with:  station init ~/Journal")
    j = Journal(root)
    res = j.sync()
    for path, msg in res.errors:
        print(f"warning: {msg}", file=sys.stderr)
    return j


def _parse_log_value(t, parts: list[str]):
    """Turn the words typed after 'station log TRACKER' into a value: field=value pairs for
    sessions, else the text."""
    if t.type == "composite":
        session = {}
        for p in parts:
            if "=" not in p:
                raise SystemExit(f"use field=value for {t.name}, e.g. type=run duration=30")
            k, v = p.split("=", 1)
            session[k.strip()] = v.strip()
        return session
    return " ".join(parts)


def _fmt(t, v) -> str:
    """Show a tracker's value the way a person would write it, for 'station show'."""
    if v is None:
        return "—"
    if t.type == "text":
        return str(v)
    if t.type == "checkbox":
        v = t.read(v)
        return "true" if v is True else "false" if v is False else repr(v)  # as written in the note
    if t.type == "list":
        return "; ".join(map(str, v))
    if t.type == "composite":
        out = []
        for s in v:
            bits = []
            for f in t.fields:
                if f.id in s:
                    v = s[f.id]
                    if f.unit:
                        bits.append(f"{v} {f.unit}")
                    elif f.type == "number":
                        bits.append(f"{v} {f.id}")
                    else:
                        bits.append(str(v))
            out.append(" · ".join(bits) or str(s))
        return "; ".join(out)
    unit = f" {t.unit}" if t.unit else ""
    return f"{v:g}{unit}" if isinstance(v, (int, float)) else f"{v}{unit}"


# ---- commands --------------------------------------------------------------

def cmd_init(args):
    """station init FOLDER: create (or open) a journal folder and remember it."""
    root = Path(args.path).expanduser()
    existed = (root / "trackers.yaml").exists()
    j = Journal.create(root, starter_trackers=not args.empty)
    save_journal_path(j.root)
    j.sync()
    print(("Opened existing" if existed else "Created") + f" journal at {j.root}")
    print(f"Entries go in {j.entries_dir}")


def cmd_today(args):
    """station today: make sure a day's note exists and print where it is."""
    j = _open(args)
    e = j.entry(_date(args.date), create=True)
    print(e.path)


def cmd_log(args):
    """station log TRACKER VALUE: set a tracker's value for a day (or clear it with --clear)."""
    j = _open(args)
    t = j.tracker(args.tracker)
    if args.clear:
        j.unset(t.id, _date(args.date))
        print(f"{t.name}: cleared")
        return
    if not args.value:
        raise SystemExit(f"give a value for {t.name}")
    v = j.log(t.id, _parse_log_value(t, args.value), _date(args.date))
    print(f"{t.name}: {_fmt(t, v)}")


def cmd_show(args):
    """station show [DATE]: print a day's tracker values and todos."""
    j = _open(args)
    d = _date(args.date)
    e = j.entry(d)
    print(d.strftime("%A, %B %-d, %Y"))
    if e is None:
        print("No entry for this day.")
        return
    width = max(len(t.name) for t in j.trackers.active())
    for t in j.trackers.active():
        v = e.word_count if t.type == "computed" else e.get(t.id)
        print(f"  {t.name:<{width}}  {_fmt(t, v)}")
    extra = [k for k in e.meta if k != "date" and not j.trackers.get(k)]
    for k in extra:
        print(f"  {k:<{width}}  {e.meta[k]}  (no tracker)")
    for td in e.todos:
        print(f"  [{'x' if td.done else ' '}] {td.text}")


def cmd_todos(args):
    """station todos: list open todos from every entry, grouped by tag."""
    j = _open(args)
    items = j.todos(tag=args.tag, done=None if args.all else False)
    if not items:
        print("No open todos." if not args.all else "No todos.")
        return
    if args.tag:
        for t in items:
            print(f"  {t['id']:<14} [{'x' if t['done'] else ' '}] {t['text']}")
        return
    for tag, group in j.todos_by_tag().items():
        print(f"#{tag}  ({len(group)} open)")
        for t in group:
            print(f"  {t['id']:<14} [ ] {t['text']}")


def cmd_done(args):
    """station done ID: tick a todo (or untick it with --undo)."""
    j = _open(args)
    j.set_todo(args.id, not args.undo)
    print(("Reopened " if args.undo else "Done: ") + args.id)


def cmd_heatmap(args):
    """station heatmap TRACKER: draw a tracker's last weeks as coloured squares in the terminal."""
    j = _open(args)
    t = j.tracker(args.tracker)
    theme = j.themes().get(args.theme) if args.theme else j.theme()
    if theme is None:
        raise SystemExit(f"no theme called {args.theme!r}")
    c = theme.colors
    end = dt.date.today()
    start = end - dt.timedelta(days=end.weekday()) - dt.timedelta(weeks=args.weeks - 1)
    cells = j.heatmap(t.id, start, end)
    shade = {0: c["empty"], **{i + 1: s for i, s in enumerate(c["shades"])}}
    tone = c["tones"]
    grid = [[None] * args.weeks for _ in range(7)]
    for cell in cells:
        w = (cell.date - start).days // 7
        grid[cell.date.weekday()][w] = cell
    bg = _rgb(c["background"], bg=True)
    print(f"{bg}{_rgb(c['text'])} {t.name}, last {args.weeks} weeks ({theme.name}) {RESET}")
    for row, name in zip(grid, "MTWTFSS"):
        line = f"{bg}{_rgb(c['muted'])} {name} "
        for cell in row:
            if cell is None:
                line += "   "
                continue
            colour = tone.get(cell.tone) if cell.tone else shade[cell.level]
            line += f"{_rgb(colour)}██ "
        print(line + RESET)
    legend = f"{bg}{_rgb(c['muted'])}  less "
    for lvl in range(5):
        legend += f"{_rgb(shade[lvl])}██"
    print(legend + f"{_rgb(c['muted'])} more {RESET}")


def cmd_summary(args):
    """station summary: this month at a glance, one line per tracker."""
    j = _open(args)
    today = dt.date.today()
    start = today.replace(day=1)
    print(today.strftime("%A, %B %-d") + f"  ·  this month so far ({(today - start).days + 1} days)")
    for t in j.trackers.active():
        s = j.stats(t.id, start, today)
        if t.type in ("checkbox", "composite") or t.type == "computed":
            detail = f"{s['active']} active days"
            if t.type == "composite":
                drive = t.get_field(t.square.get("field", "")) if t.square.get("field") else None
                detail += f", {s.get('sessions', 0)} sessions"
                if drive:
                    detail += f", {s.get('total', 0):g} {drive.unit or drive.id}"
            if t.type == "computed":
                detail += f", {s.get('total', 0):,.0f} words"
            streak = j.streak(t.id, today)
            if streak > 1:
                detail += f", {streak}-day streak"
        elif t.type == "counter":
            detail = f"{s.get('total', 0):g} total over {s['active']} days" if s["logged"] else "none logged"
        elif t.type == "list":
            detail = f"{len(s.get('items', []))} items on {s['logged']} days"
        elif t.type == "scale":
            detail = f"{s['mean']:.1f} average" if s["logged"] else "not logged"
        elif t.type == "number":
            unit = f" {t.unit}" if t.unit else ""
            detail = (f"{s['last']:g}{unit} now, {s['change']:+.1f} this month" if s["logged"] else "not logged")
        else:
            detail = f"{s['logged']} days"
        print(f"  {t.name:<14} {detail}")
    groups = j.todos_by_tag()
    if groups:
        print("  Open todos     " + ", ".join(f"{len(v)} #{k}" for k, v in groups.items()))


def cmd_trackers(args):
    """station trackers: list the trackers, and any values in notes that no tracker owns."""
    j = _open(args)
    for t in j.trackers:
        flag = "  (retired)" if t.retired else ""
        print(f"  {t.id:<12} {t.type:<10} {t.name}{flag}")
    unknown = j.index.unknown_keys()
    if unknown:
        print("\nValues in entries with no tracker: " + ", ".join(f"{k} ({n})" for k, n in unknown.items()))


def cmd_rename(args):
    """station rename-tracker OLD NEW: rename a tracker here and in every entry."""
    j = _open(args)
    n = j.rename_tracker(args.old, args.new)
    print(f"Renamed {args.old} → {args.new} in trackers.yaml and {n} entries")


def cmd_remove_field(args):
    """station remove-field TRACKER FIELD…: stop showing fields of a session tracker (logged
    values stay)."""
    j = _open(args)
    removed = j.remove_fields(args.tracker, args.fields)
    t = j.tracker(args.tracker)
    if removed:
        print(f"Removed {', '.join(removed)} from {t.name}.")
        print("Values already logged for them are kept in your entries.")
    else:
        print(f"{t.name} didn't have {', '.join(args.fields)}, so nothing changed.")
    print(f"Its fields are now: {', '.join(f.id for f in t.fields)}.")


def cmd_rename_field(args):
    """station rename-field TRACKER OLD NEW: rename a session tracker's field, in every logged
    session too."""
    j = _open(args)
    n = j.rename_field(args.tracker, args.old, args.new)
    t = j.tracker(args.tracker)
    print(f"Renamed {args.old} to {args.new} in {t.name}, and in sessions on {n} day" + ("" if n == 1 else "s") + ".")
    print(f"Its fields are now: {', '.join(f.id for f in t.fields)}.")


def cmd_retire(args):
    """station retire TRACKER: hide a tracker but keep its history (or bring it back with
    --restore)."""
    j = _open(args)
    j.retire_tracker(args.tracker, retired=not args.restore)
    print(("Restored " if args.restore else "Retired ") + args.tracker)


def cmd_themes(args):
    """station themes: list the colour themes and any problems in them; --use NAME switches
    theme."""
    j = _open(args)
    current = j.theme().slug
    for slug, th in j.themes().items():
        mark = "*" if slug == current else " "
        swatch = "".join(f"{_rgb(s)}██" for s in th.colors["shades"]) + RESET
        print(f" {mark} {slug:<10} {th.mode:<5} {swatch}  {th.name}")
        for w in th.warnings:
            print(f"      ! {w}")
    if args.use:
        if args.use not in j.themes():
            raise SystemExit(f"no theme called {args.use!r}")
        j.set_setting("theme", args.use)
        print(f"Theme set to {args.use}")


def cmd_reindex(args):
    """station reindex: bring the index up to date with the notes (--full rebuilds it from
    scratch)."""
    j = _open(args)
    res = j.sync(full=args.full)
    print(f"Indexed {res.read} files, removed {res.removed}" + (" (full rebuild)" if res.rebuilt else ""))
    for path, msg in res.errors:
        print(f"  ! {msg}")


def cmd_app(args):
    """station (or station app): open the app window."""
    from .app import run
    root = Path(args.journal).expanduser() if args.journal else saved_journal_path()
    if root is None:
        raise SystemExit("No journal yet. Create one first with:  station init ~/Journal")
    run(root, browser=getattr(args, "browser", False), port=getattr(args, "port", 0))


def cmd_entries(args):
    """station entries: show, or change, where entries are kept and how their files are named."""
    j = _open(args)
    if not args.folder and not args.format:
        print(f"Entries are in {j.entries_dir}")
        print(f"named {j.layout.format}  (today: {j.path_for(dt.date.today()).relative_to(j.entries_dir)})")
        print(f"{len(j.index.dates())} entries found")
        return
    folder = args.folder or j.settings["entries_folder"]
    fmt = args.format or j.layout.format
    if args.folder:
        folder = str(Path(args.folder).expanduser().resolve())
    try:
        r = j.set_layout(folder, fmt, move=args.move)
    except Exception as e:  # LayoutError and friends
        raise SystemExit(f"error: {e}")
    print(f"Entries are now in {j.entries_dir}")
    print(f"named {j.layout.format}  (today: {j.path_for(dt.date.today()).relative_to(j.entries_dir)})")
    if args.move:
        print(f"Moved {r['moved']} entries from the old place.")
        for k in r["kept"]:
            print(f"  left in place, because that day already has a file there: {k}")
    print(f"{r['found']} entries found.")
    n, examples = r["others"]
    if n:
        print(f"{n} other markdown files there don't follow the pattern, and Station leaves them alone, e.g.:")
        for e in examples:
            print(f"  {e}")


def cmd_import_jrnl(args):
    """station import-jrnl FILE: turn a jrnl export into daily notes (preview first with --dry-
    run)."""
    from .importers import import_jrnl
    j = _open(args)
    r = import_jrnl(j, Path(args.file), dry_run=args.dry_run)
    if not r["entries"]:
        raise SystemExit("No jrnl entries were found in that file. Each should start like [2024/09/29 08:39 AM] Title.")
    print(f"Found {r['entries']} entries on {r['days']} days, from {r['first']} to {r['last']}.")
    verb = "Would create" if args.dry_run else "Created"
    notes = lambda n: f"{n} note" if n == 1 else f"{n} notes"
    print(f"{verb} {notes(r['created']).replace('note', 'daily note')}", end="")
    print(f", and {'would add' if args.dry_run else 'added'} entries to {notes(r['added_to'])} that already existed" if r["added_to"] else "", end="")
    print(f"; {r['skipped']} entries were already imported" if r["skipped"] else "", end="")
    print(".")
    for p in r["problems"][:20]:
        print("  note:", p)
    if len(r["problems"]) > 20:
        print(f"  … and {len(r['problems']) - 20} more notes")
    if args.dry_run and r["sample"]:
        print(f"\nFor example, {r['sample']['path']} would be:\n")
        print("    " + r["sample"]["text"].rstrip().replace("\n", "\n    "))
        print("\nNothing was written. Run it again without --dry-run to import.")


def cmd_convert_done_dates(args):
    """station convert-done-dates: rewrite every done date in the style chosen in Settings."""
    j = _open(args)
    r = j.convert_done_dates(dry_run=args.dry_run)
    example = {"plain": "(done 2026-12-26)", "tasks": "✅ 2026-12-26", "dataview": "[completion:: 2026-12-26]"}[r["style"]]
    many = lambda n, word: f"{n} {word}" + ("" if n == 1 else "s")
    if not r["todos"]:
        print(f"Every done date is already written like {example}. Nothing to change.")
    elif args.dry_run:
        print(f"Would rewrite {many(r['todos'], 'done date')} in {many(r['notes'], 'note')}, like {example}. Nothing was changed.")
    else:
        print(f"Rewrote {many(r['todos'], 'done date')} in {many(r['notes'], 'note')}, like {example}.")


def cmd_demo(args):
    """station demo FOLDER: fill an empty folder with made-up entries, for trying Station out."""
    from .demo import make_demo
    j = make_demo(Path(args.path), days=args.days)
    print(f"Demo journal with {len(j.index.dates())} entries at {j.root}")
    print(f"Try:  station --journal {j.root} heatmap exercise")


def main(argv: list[str] | None = None) -> int:
    """Read the command typed in the terminal and run the matching cmd_ function."""
    p = argparse.ArgumentParser(prog="station", description="A markdown journal with trackers.")
    p.add_argument("--journal", help="journal folder (default: the one from `station init`)")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("app", help="open the app window (the default)")
    s.add_argument("--browser", action="store_true", help="open in the web browser instead")
    s.add_argument("--port", type=int, default=0, help="port for the local server (default: any free one)")
    s.set_defaults(fn=cmd_app)

    s = sub.add_parser("init", help="create or open a journal folder"); s.add_argument("path")
    s.add_argument("--empty", action="store_true", help="start with no trackers"); s.set_defaults(fn=cmd_init)
    s = sub.add_parser("today", help="create a day's entry and print its path")
    s.add_argument("date", nargs="?"); s.set_defaults(fn=cmd_today)
    s = sub.add_parser("log", help="log a tracker value"); s.add_argument("tracker")
    s.add_argument("value", nargs="*"); s.add_argument("--date"); s.add_argument("--clear", action="store_true")
    s.set_defaults(fn=cmd_log)
    s = sub.add_parser("show", help="show a day"); s.add_argument("date", nargs="?"); s.set_defaults(fn=cmd_show)
    s = sub.add_parser("todos", help="todos from all entries"); s.add_argument("--tag")
    s.add_argument("--all", action="store_true", help="include done todos"); s.set_defaults(fn=cmd_todos)
    s = sub.add_parser("done", help="tick a todo"); s.add_argument("id")
    s.add_argument("--undo", action="store_true"); s.set_defaults(fn=cmd_done)
    s = sub.add_parser("heatmap", help="coloured squares for a tracker"); s.add_argument("tracker")
    s.add_argument("--weeks", type=int, default=26); s.add_argument("--theme"); s.set_defaults(fn=cmd_heatmap)
    s = sub.add_parser("summary", help="this month at a glance"); s.set_defaults(fn=cmd_summary)
    s = sub.add_parser("trackers", help="list trackers"); s.set_defaults(fn=cmd_trackers)
    s = sub.add_parser("rename-tracker", help="rename a tracker everywhere"); s.add_argument("old")
    s.add_argument("new"); s.set_defaults(fn=cmd_rename)
    s = sub.add_parser("remove-field", help="remove fields from a composite tracker")
    s.add_argument("tracker"); s.add_argument("fields", nargs="+"); s.set_defaults(fn=cmd_remove_field)
    s = sub.add_parser("rename-field", help="rename a composite tracker's field everywhere")
    s.add_argument("tracker"); s.add_argument("old"); s.add_argument("new"); s.set_defaults(fn=cmd_rename_field)
    s = sub.add_parser("retire", help="retire a tracker"); s.add_argument("tracker")
    s.add_argument("--restore", action="store_true"); s.set_defaults(fn=cmd_retire)
    s = sub.add_parser("themes", help="list themes"); s.add_argument("--use"); s.set_defaults(fn=cmd_themes)
    s = sub.add_parser("reindex", help="refresh the index"); s.add_argument("--full", action="store_true")
    s.set_defaults(fn=cmd_reindex)
    s = sub.add_parser("entries", help="show or change where entries are kept and how they're named")
    s.add_argument("--folder", help="folder for entries, e.g. inside an Obsidian vault")
    s.add_argument("--format", help="name pattern with Obsidian date tokens, e.g. YYYY/MM/YYYYMMDD")
    s.add_argument("--move", action="store_true", help="move existing entries to the new place")
    s.set_defaults(fn=cmd_entries)
    s = sub.add_parser("import-jrnl", help="bring in entries from a jrnl export")
    s.add_argument("file"); s.add_argument("--dry-run", action="store_true", help="show what would happen, write nothing")
    s.set_defaults(fn=cmd_import_jrnl)
    s = sub.add_parser("convert-done-dates", help="rewrite done dates in the style chosen in Settings")
    s.add_argument("--dry-run", action="store_true", help="show how many would change, change nothing")
    s.set_defaults(fn=cmd_convert_done_dates)
    s = sub.add_parser("demo", help="make a sample journal"); s.add_argument("path")
    s.add_argument("--days", type=int, default=200); s.set_defaults(fn=cmd_demo)

    args = p.parse_args(argv)
    if args.cmd is None:
        args.fn, args.browser, args.port = cmd_app, False, 0
    try:
        args.fn(args)
    except (TrackerError, EntryError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
