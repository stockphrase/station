"""Fill a separate folder with months of made-up entries, for trying the app.

Never run this on your real journal: ``station demo`` refuses any folder that
already has entries in it.
"""

from __future__ import annotations

import datetime as dt
import random
from pathlib import Path

from .entries import Entry
from .journal import Journal

SENTENCES = [
    "Quiet morning, coffee on the porch before anyone else was up.",
    "Work was a slog today, too many meetings and not enough focus.",
    "Long walk after dinner, the light was beautiful on the ridge.",
    "Had an idea for the garden: raised beds along the south fence.",
    "Called @Mom and caught up on the family news.",
    "Coffee with @Sam at the bakery, talked about the garden plans.",
    "Long call with @Priya about the project; she had good ideas.",
    "Felt tired most of the day, went to bed early.",
    "Finished a big piece of the project and it felt good to ship it.",
    "Rain all afternoon, so I read for a couple of hours.",
    "Tried a new recipe, a lentil soup with lots of lemon.",
    "Couldn't settle into anything, kept drifting between tasks.",
    "Good conversation with @Sam about where we each want to be next year.",
    "Spent the evening cleaning out the garage, found old letters.",
]
BOOKS = ["The Overstory", "Braiding Sweetgrass", "A Psalm for the Wild-Built",
         "The Remains of the Day", "Four Thousand Weeks", "Piranesi"]
TODOS = [("Renew car registration", "home"), ("Send draft to Mark", "work"),
         ("Review Q1 budget", "work"), ("Fix bathroom faucet", "home"),
         ("Book dentist appointment", "home"), ("Prepare slides for Monday", "work"),
         ("Order birthday gift", "home"), ("Reply to the vendor", "work"),
         ("Plant garlic", "garden"), ("Turn the compost", "garden"), ("Order seed catalogue", "garden")]


def make_demo(root: Path, days: int = 200, seed: int = 7) -> Journal:
    """Fill a new folder with months of made-up but realistic entries (refuses a folder that has
    entries)."""
    root = Path(root).expanduser()
    if (root / "entries").exists() and any((root / "entries").rglob("*.md")):
        raise SystemExit(f"{root} already has entries; demo data only goes into an empty folder")
    j = Journal.create(root)
    rng = random.Random(seed)
    today = dt.date.today()
    weight = 188.0
    chapter = {b: 1 for b in BOOKS}
    book = rng.choice(BOOKS)
    for i in range(days, -1, -1):
        d = today - dt.timedelta(days=i)
        if rng.random() < 0.08 and i:
            continue  # some days have no entry at all
        weekend = d.weekday() >= 4
        meta: dict = {"date": d}
        mood = rng.choice([5, 6, 6, 7, 7, 7, 8, 8, 9]) + (1 if weekend and rng.random() < 0.3 else 0)
        meta["mood"] = max(1, min(10, mood - (2 if rng.random() < 0.08 else 0)))
        if rng.random() < 0.55:
            weight += rng.uniform(-0.5, 0.35)
            meta["weight"] = round(weight, 1)
        if rng.random() < 0.6:
            kind = rng.choice(["walk", "walk", "run", "strength", "bike", "yoga"])
            s = {"type": kind, "duration": rng.choice([20, 30, 30, 45, 60])}
            if kind in ("walk", "run", "bike"):
                s["distance"] = round(s["duration"] / rng.choice([20, 10, 4]) * (3 if kind == "bike" else 1), 1)
            if rng.random() < 0.3:
                s["notes"] = rng.choice(["felt strong", "hilly route", "easy pace", "legs tired", "with Sam"])
            meta["exercise"] = [s]
        meta["coffee"] = rng.choice([1, 2, 2, 2, 3])
        drinks = rng.choice([0, 0, 1, 2, 3, 4]) if weekend else rng.choice([0, 0, 0, 0, 1, 2])
        if drinks:
            meta["alcohol"] = drinks
        if rng.random() < 0.45:
            meta["meditation"] = True
        if rng.random() < 0.6:
            if rng.random() < 0.15:
                book = rng.choice(BOOKS)
            c = chapter[book]
            chapter[book] = c + rng.choice([1, 2, 3])
            meta["reading"] = [f"{book}, ch. {c}–{chapter[book] - 1}" if chapter[book] - 1 > c else f"{book}, ch. {c}"]
        lines = rng.sample(SENTENCES, rng.choice([1, 2, 3, 4, 5]))
        body = " ".join(lines) if rng.random() < 0.9 else ""
        if rng.random() < 0.55:
            body += "\n\n## Todo"
            for _ in range(rng.choice([1, 1, 2, 3])):
                text, tag = rng.choice(TODOS)
                done = i > 3 and rng.random() < 0.75
                when = ""
                if done:
                    finished = d + dt.timedelta(days=rng.choice([0, 0, 1, 2, 3, 6]))
                    when = f" (done {min(finished, today).isoformat()})"
                body += f"\n- [{'x' if done else ' '}] {text} #{tag}{when}"
        j.save(Entry(date=d, meta=meta, body=body))
    j.sync()
    return j
