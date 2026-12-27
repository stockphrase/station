import datetime as dt
import os
import tempfile
import time
import unittest
from pathlib import Path

from station.entries import Entry, EntryError, count_words
from station.journal import Journal
from station.themes import load_themes
from station.trackers import Tracker, TrackerError, TrackerSet, square

D = dt.date(2026, 12, 25)


class TempJournal(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.j = Journal.create(base / "Journal", cache=base / "cache")
        self.j.sync()

    def tearDown(self):
        self.j.close()
        self.tmp.cleanup()


class EntryTests(unittest.TestCase):
    def test_round_trip_keeps_unknown_keys_and_body(self):
        text = "---\ndate: 2026-12-25\nmood: 7\nold_thing: 3\n---\n\nHello there.\n\n- [ ] Buy milk #home\n"
        e = Entry.parse(text)
        self.assertEqual(e.meta["old_thing"], 3)
        out = e.render(order=["mood"])
        self.assertIn("old_thing: 3", out)
        self.assertTrue(out.endswith("- [ ] Buy milk #home\n"))
        self.assertEqual(Entry.parse(out).body.strip(), e.body.strip())

    def test_multiline_values_are_written_as_blocks(self):
        e = Entry(date=D, meta={"date": D, "reading": ["One line", "Two\nlines https://x.org"]})
        out = e.render()
        self.assertIn("- |-\n  Two\n  lines https://x.org", out)
        self.assertEqual(Entry.parse(out).meta["reading"], ["One line", "Two\nlines https://x.org"])

    def test_entry_without_yaml_block(self):
        e = Entry.parse("Just writing.", date=D)
        self.assertEqual(e.date, D)
        self.assertEqual(e.body, "Just writing.")

    def test_unclosed_yaml_is_an_error(self):
        with self.assertRaises(EntryError):
            Entry.parse("---\nmood: 7\nno closing fence", date=D)

    def test_word_count_skips_markdown(self):
        body = ("# Heading\nQuiet morning, cold but clear.\n\n- [ ] Renew registration #home\n"
                "See [the article](https://example.com/x) and https://foo.bar\n```\ncode here\n```")
        # Heading(1) + 5 + Renew registration(2) + See the article and(4) = 12
        self.assertEqual(count_words(body), 12)

    def test_word_count_and_obsidian_links(self):
        self.assertEqual(count_words("Walked up the ridge. ![[attachments/2027/01/Snowy ridge.jpg]]"), 4)
        self.assertEqual(count_words("See [[Projects/Garden plan]] and [[x|the list]]."), 6)

    def test_todo_section(self):
        from station.entries import split_todo_section, join_todo_section
        body = "Intro.\n\n## To-do\n- [ ] One #home\n- [x] Two ✅ 2026-12-20\n- [ ] \nA note under it\n\n## Later\nMore writing."
        s = split_todo_section(body)
        self.assertEqual(s.heading, "## To-do")
        self.assertEqual(s.items, [{"text": "One #home", "done": False, "done_on": None},
                                   {"text": "Two", "done": True, "done_on": "2026-12-20"}])
        self.assertEqual(s.other, ["A note under it"])
        self.assertEqual(s.writing, "Intro.\n\n## Later\nMore writing.")
        again = join_todo_section(s.writing, s.heading, s.items, s.other)
        # Read as ✅, written back in the default plain style.
        self.assertEqual(again, "Intro.\n\n## Later\nMore writing.\n\n## To-do\n- [ ] One #home\n- [x] Two (done 2026-12-20)\nA note under it")
        self.assertEqual(split_todo_section("No todos here.").heading, None)

    def test_todos_and_tags(self):
        e = Entry.parse("---\ndate: 2026-12-25\n---\n\n- [ ] Send draft to Mark #work\n- [x] Call Mom #home #family\n")
        self.assertEqual([t.done for t in e.todos], [False, True])
        self.assertEqual(e.todos[1].tags, ["home", "family"])
        self.assertEqual(e.todos[0].title, "Send draft to Mark")

    def test_excerpt_skips_headings_and_todos(self):
        e = Entry.parse("# Day\n- [ ] thing\nFirst real sentence here.", date=D)
        self.assertEqual(e.excerpt(), "First real sentence here.")


class TrackerTests(unittest.TestCase):
    def test_validation(self):
        with self.assertRaises(TrackerError):
            Tracker.from_dict({"id": "Mood", "type": "scale", "min": 1, "max": 10})
        with self.assertRaises(TrackerError):
            Tracker.from_dict({"id": "mood", "type": "scale"})
        with self.assertRaises(TrackerError):
            TrackerSet([Tracker.from_dict({"id": "a", "type": "checkbox"})] * 2)

    def test_normalize(self):
        ts = TrackerSet.defaults()
        self.assertEqual(ts.get("mood").normalize("7"), 7)
        with self.assertRaises(TrackerError):
            ts.get("mood").normalize(11)
        self.assertEqual(ts.get("weight").normalize("182.44"), 182.4)
        self.assertTrue(ts.get("meditation").normalize("yes"))
        with self.assertRaises(TrackerError):
            ts.get("coffee").normalize(1.5)
        self.assertEqual(ts.get("exercise").normalize({"type": "RUN", "duration": "30"}),
                         [{"type": "run", "duration": 30}])

    def test_squares(self):
        ts = TrackerSet.defaults()
        self.assertEqual(square(ts.get("alcohol"), 0), (0, None))
        self.assertEqual(square(ts.get("alcohol"), 2), (2, None))
        self.assertEqual(square(ts.get("alcohol"), 9), (4, None))
        self.assertEqual(square(ts.get("mood"), 1)[0], 1)
        self.assertEqual(square(ts.get("mood"), 10)[0], 4)
        self.assertEqual(square(ts.get("exercise"), [{"duration": 45}])[0], 3)
        self.assertEqual(square(ts.get("meditation"), True), (4, None))
        hist = [100, 200, 300, 400, 500, 600, 700, 800]
        self.assertEqual(square(ts.get("words"), 0)[0], 0)
        self.assertEqual(square(ts.get("words"), 50, history=hist)[0], 1)
        self.assertEqual(square(ts.get("words"), 900, history=hist)[0], 4)

    def test_values_written_by_other_programs(self):
        ts = TrackerSet.defaults()
        self.assertIs(ts.get("meditation").read("true"), True)
        self.assertIs(ts.get("meditation").read("Yes"), True)
        self.assertEqual(ts.get("mood").read("7"), 7)
        self.assertEqual(ts.get("coffee").read("2"), 2)
        self.assertEqual(ts.get("mood").read("great"), "great")   # can't be understood: left alone

    def test_counter_styles(self):
        zero = Tracker.from_dict({"id": "a", "type": "counter", "square": {"style": "zero"}})
        self.assertEqual(square(zero, 0), (4, "good"))
        limit = Tracker.from_dict({"id": "a", "type": "counter", "square": {"style": "limit", "limit": 2}})
        self.assertEqual(square(limit, 2)[1], "warn")
        self.assertEqual(square(limit, 3)[1], "bad")


class JournalTests(TempJournal):
    def test_log_values(self):
        self.j.log("mood", "7", D)
        self.assertEqual(self.j.log("coffee", "+1", D), 1)
        self.assertEqual(self.j.log("coffee", "+1", D), 2)
        self.assertEqual(self.j.log("coffee", "-5", D), 0)
        self.j.log("reading", "Piranesi", D)
        self.j.log("reading", "The Overstory", D)
        self.j.log("exercise", {"type": "walk", "duration": "45"}, D)
        self.j.log("exercise", {"type": "strength", "sets": 3}, D)
        e = self.j.entry(D)
        self.assertEqual(e.get("reading"), ["Piranesi", "The Overstory"])
        self.assertEqual(len(e.get("exercise")), 2)
        text = e.path.read_text()
        self.assertTrue(text.index("mood") < text.index("exercise") < text.index("coffee"))
        self.assertEqual(self.j.index.numbers("exercise")[D], 45)

    def test_global_todo_writes_back(self):
        e = self.j.entry(D, create=True)
        e.body = "Notes\n\n- [ ] Renew car registration #home\n- [ ] Send draft #work"
        self.j.save(e)
        todos = self.j.todos()
        self.assertEqual(len(todos), 2)
        self.assertEqual(list(self.j.todos_by_tag()), ["home", "work"])
        self.j.set_todo(todos[0]["id"], True)
        self.assertIn("- [x] Renew car registration #home", self.j.entry(D).body)
        self.assertEqual(len(self.j.todos()), 1)

    def test_todo_changed_on_disk_is_refused(self):
        e = self.j.entry(D, create=True)
        e.body = "- [ ] Original"
        self.j.save(e)
        tid = self.j.todos()[0]["id"]
        p = self.j.path_for(D)
        p.write_text(p.read_text().replace("Original", "Edited elsewhere"))
        with self.assertRaises(EntryError):
            self.j.set_todo(tid, True)

    def test_external_edits_and_deletes_are_picked_up(self):
        self.j.log("mood", 5, D)
        p = self.j.path_for(D)
        time.sleep(0.01)
        p.write_text(p.read_text().replace("mood: 5", "mood: 9"))
        os.utime(p, None)
        self.j.sync()
        self.assertEqual(self.j.index.numbers("mood")[D], 9)
        p.unlink()
        res = self.j.sync()
        self.assertEqual(res.removed, 1)
        self.assertEqual(self.j.index.numbers("mood"), {})

    def test_broken_file_is_reported_not_fatal(self):
        bad = self.j.path_for(D)
        bad.parent.mkdir(parents=True, exist_ok=True)
        bad.write_text("---\nmood: [unclosed\n---\n")
        self.j.log("mood", 6, D - dt.timedelta(days=1))
        res = self.j.sync(full=True)
        self.assertEqual(len(res.errors), 1)
        self.assertEqual(len(self.j.index.errors()), 1)

    def test_rename_tracker_updates_every_entry(self):
        for i in range(3):
            self.j.log("coffee", 2, D - dt.timedelta(days=i))
        n = self.j.rename_tracker("coffee", "caffeine")
        self.assertEqual(n, 3)
        self.assertEqual(self.j.entry(D).get("caffeine"), 2)
        self.assertNotIn("coffee", self.j.entry(D).meta)
        self.assertEqual(len(self.j.index.numbers("caffeine")), 3)
        self.assertIn("caffeine", self.j.trackers_file.read_text())

    def test_remove_fields_keeps_logged_values(self):
        t = self.j.tracker("exercise")
        t.fields.append(type(t.fields[0])("sets", "number"))
        self.j.trackers.save(self.j.trackers_file); self.j.reload_trackers()
        self.j.log("exercise", {"type": "strength", "sets": 3, "duration": 30}, D)
        self.assertEqual(self.j.remove_fields("exercise", ["sets"]), ["sets"])
        self.assertNotIn("sets", [f.id for f in self.j.tracker("exercise").fields])
        self.assertEqual(self.j.entry(D).get("exercise")[0]["sets"], 3)
        with self.assertRaises(TrackerError):
            self.j.remove_fields("exercise", ["duration"])   # drives the squares
        self.assertEqual(self.j.remove_fields("exercise", ["nope"]), [])

    def test_rename_field_everywhere(self):
        from station.trackers import Field
        t = self.j.tracker("exercise")
        t.fields = [f for f in t.fields if f.id != "notes"] + [Field("focus", "text"), Field("sets", "number")]
        self.j.trackers.save(self.j.trackers_file); self.j.reload_trackers()
        self.j.log("exercise", {"type": "strength", "focus": "legs", "sets": 3, "duration": 30}, D)
        self.assertEqual(self.j.remove_fields("exercise", ["sets", "reps"]), ["sets"])   # reps wasn't there
        self.assertEqual(self.j.rename_field("exercise", "focus", "notes"), 1)
        self.assertEqual([f.id for f in self.j.tracker("exercise").fields], ["type", "duration", "distance", "notes"])
        s = self.j.entry(D).get("exercise")[0]
        self.assertEqual(list(s), ["type", "notes", "sets", "duration"])
        self.assertEqual(s["notes"], "legs")
        # Already renamed: running it again adds nothing and changes nothing.
        self.assertEqual(self.j.rename_field("exercise", "focus", "notes"), 0)
        self.assertEqual([f.id for f in self.j.tracker("exercise").fields], ["type", "duration", "distance", "notes"])

    def test_retire_keeps_history(self):
        self.j.log("meditation", True, D)
        self.j.retire_tracker("meditation")
        self.assertNotIn("meditation", [t.id for t in self.j.trackers.active()])
        self.assertEqual(self.j.index.numbers("meditation")[D], 1.0)

    def test_heatmap_streak_and_stats(self):
        for i in range(5):
            self.j.log("exercise", {"type": "run", "duration": 30}, D - dt.timedelta(days=i))
        cells = self.j.heatmap("exercise", D - dt.timedelta(days=6), D)
        self.assertEqual([c.level for c in cells], [0, 0, 2, 2, 2, 2, 2])
        self.assertEqual(self.j.streak("exercise", D), 5)
        self.assertEqual(self.j.streak("exercise", D + dt.timedelta(days=1)), 5)  # today not yet logged
        s = self.j.stats("exercise", D - dt.timedelta(days=6), D)
        self.assertEqual((s["active"], s["sessions"], s["total"]), (5, 5, 150))

    def test_sessions_written_as_words(self):
        ex = TrackerSet.defaults().get("exercise")
        self.assertEqual(ex.normalize(["walk"]), [{"type": "walk"}])
        self.assertEqual(ex.normalize("run"), [{"type": "run"}])
        self.assertEqual(ex.normalize(["walk", {"type": "run", "duration": 30}]),
                         [{"type": "walk"}, {"type": "run", "duration": 30}])
        self.assertEqual(ex.normalize([None, ""]), None)
        p = self.j.path_for(D)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("---\ntags:\nsubject: birthday\ntodo:\nexercise:\n  - walk\n---\n")
        self.j.sync()
        self.assertEqual(self.j.index.problems(), [])
        self.assertEqual([s["type"] for _, s in self.j.index.sessions("exercise")], ["walk"])
        self.assertEqual(TrackerSet.defaults().get("exercise").normalize("pilates"), [{"type": "pilates"}])  # new types are fine

    def test_unusable_values_are_noted_not_fatal(self):
        p = self.j.path_for(D)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("---\nexercise:\n- [walk, run]\nmood: good\ncoffee: 2\n---\n\nHand-written.\n")
        self.j.sync()
        problems = {r["tracker"]: r["message"] for r in self.j.index.problems()}
        self.assertEqual(set(problems), {"exercise", "mood"})
        self.assertIn("type: walk", problems["exercise"])
        self.assertEqual(self.j.index.numbers("coffee")[D], 2)              # the good value still counts
        self.assertEqual(list(self.j.index.sessions("exercise")), [])
        self.j.stats("exercise", D, D)                                     # and nothing breaks
        self.assertIn("- [walk, run]", p.read_text())                       # the note is left as it was
        p.write_text("---\nmood: 6\n---\n")
        self.j.sync()
        self.assertEqual(self.j.index.problems(), [])                      # fixed, so the notice goes

    def test_text_tracker_and_empty_properties(self):
        self.j.save_tracker({"id": "subject", "name": "Subject", "type": "text"})
        t = self.j.tracker("subject")
        self.assertEqual(t.normalize("  Birthday\n dinner "), "Birthday dinner")
        self.assertIsNone(t.normalize("   "))
        self.j.log("subject", "Birthday dinner", D)
        self.assertEqual(self.j.index.values("subject")[D], "Birthday dinner")
        self.assertIn(D, self.j.active_days("subject"))
        # Empty properties, like Obsidian's "tags:", are kept when Station saves.
        p = self.j.path_for(D)
        p.write_text(p.read_text().replace("subject: Birthday dinner", "subject: Birthday dinner\ntags:"))
        self.j.sync()
        self.j.log("mood", 7, D)
        self.assertIn("\ntags:\n", p.read_text())
        self.assertNotIn("null", p.read_text())

    def test_quoted_values_count(self):
        self.j.log("mood", 5, D)
        p = self.j.path_for(D)
        p.write_text(p.read_text().replace("mood: 5", 'mood: "8"\nmeditation: "true"'))
        self.j.sync()
        self.assertEqual(self.j.index.numbers("mood")[D], 8)
        self.assertEqual(self.j.index.numbers("meditation")[D], 1.0)
        self.assertEqual(self.j.streak("meditation", D), 1)

    def test_word_count_is_computed(self):
        e = self.j.entry(D, create=True)
        e.body = "One two three four five."
        self.j.save(e)
        self.assertEqual(self.j.index.numbers("words")[D], 5)
        self.assertNotIn("words", self.j.entry(D).meta)
        with self.assertRaises(TrackerError):
            self.j.log("words", 10, D)


class ThemeTests(unittest.TestCase):
    def test_extends_fallbacks_and_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "mine.yaml").write_text('name: Mine\nextends: meadow\naccent: "#336633"\n')
            (d / "broken.yaml").write_text('name: Broken\nmode: light\ntext: "#F6F1E4"\nshades: [red]\n')
            (d / "loop.yaml").write_text("extends: loop\n")
            themes = load_themes(d)
            mine = themes["mine"]
            self.assertEqual(mine.colors["accent"], "#336633")
            self.assertEqual(mine.colors["background"], themes["meadow"].colors["background"])
            self.assertEqual(mine.mode, "light")
            self.assertEqual(mine.warnings, [])
            broken = themes["broken"]
            self.assertTrue(any("shades" in w for w in broken.warnings))
            self.assertTrue(any("contrast" in w for w in broken.warnings))
            self.assertTrue(any("loops" in w for w in themes["loop"].warnings))
            for slug in ("ember", "meadow", "slate", "paper", "al-dark"):
                self.assertEqual(themes[slug].warnings, [], slug)
            self.assertIn("--shade-4:", themes["ember"].css_variables())

    def test_syntax_colours(self):
        from station.themes import SYNTAX_KEYS
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "mine.yaml").write_text('extends: al-dark\nsyntax:\n  heading: "#123456"\n  sparkle: "#FFFFFF"\n')
            (d / "plain.yaml").write_text('name: Plain\nmode: dark\naccent: "#00AA88"\n')
            themes = load_themes(d)
            for th in themes.values():
                self.assertEqual(set(th.colors["syntax"]), set(SYNTAX_KEYS), th.slug)
            mine = themes["mine"]
            self.assertEqual(mine.colors["syntax"]["heading"], "#123456")
            self.assertEqual(mine.colors["syntax"]["code"], "#F15D22")   # inherited from Al Dark
            self.assertTrue(any("sparkle" in w for w in mine.warnings))
            self.assertEqual(themes["plain"].colors["syntax"]["heading"], "#00AA88")  # follows its accent
            self.assertIn("--md-list-marker: #39939E;", themes["al-dark"].css_variables())


if __name__ == "__main__":
    unittest.main()
