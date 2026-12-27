import datetime as dt
import tempfile
import unittest
from pathlib import Path

from station.dashboard import todo_report
from station.entries import (Entry, EntryError, count_words, parse_todo_text, parse_todos,
                             with_priority)
from station.journal import Journal

D = dt.date(2026, 12, 14)   # a Monday


class TodoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.j = Journal.create(base / "J", cache=base / "cache")
        self.j.set_setting("entry_template", "")
        self.j.save(Entry(date=D, meta={"date": D}, body=(
            "- [ ] Plant garlic #garden\n- [x] Rake leaves #garden ✅ 2026-12-16\n"
            "- [x] Send draft #work\n- [ ] Call Sam")))
        self.j.save(Entry(date=D + dt.timedelta(days=20), meta={"date": D + dt.timedelta(days=20)},
                          body="- [x] Budget #work ✅ 2027-01-04"))
        self.j.sync()

    def tearDown(self):
        self.j.close()
        self.tmp.cleanup()

    def test_done_dates(self):
        t = parse_todos("- [x] Rake leaves #garden ✅ 2026-12-16", D)[0]
        self.assertEqual((t.done_on, t.title, t.tags), (dt.date(2026, 12, 16), "Rake leaves", ["garden"]))
        self.assertEqual(count_words("- [x] Rake leaves ✅ 2026-12-16"), 2)

    def test_three_ways_of_writing_done_dates(self):
        for text in ["- [x] Rake leaves (done 2026-12-16)", "- [x] Rake leaves ✅ 2026-12-16",
                     "- [x] Rake leaves [completion:: 2026-12-16]"]:
            t = parse_todos(text, D)[0]
            self.assertEqual((t.done_on, t.title), (dt.date(2026, 12, 16), "Rake leaves"), text)
        self.j.set_setting("done_style", "dataview")
        tid = next(t["id"] for t in self.j.todos() if t["title"] == "Plant garlic")
        self.j.set_todo(tid, True)
        self.assertIn(f"- [x] Plant garlic #garden [completion:: {dt.date.today().isoformat()}]", self.j.entry(D).body)

    def test_convert_done_dates(self):
        p = self.j.path_for(D)
        before = p.read_text()
        self.assertIn("✅ 2026-12-16", before)
        dry = self.j.convert_done_dates(dry_run=True)
        self.assertEqual((dry["todos"], dry["notes"]), (2, 2))
        self.assertEqual(p.read_text(), before)                         # a preview changes nothing
        r = self.j.convert_done_dates()
        self.assertEqual(r["todos"], 2)
        after = p.read_text()
        self.assertIn("- [x] Rake leaves #garden (done 2026-12-16)", after)
        self.assertEqual(after.replace("(done 2026-12-16)", "✅ 2026-12-16"), before)   # nothing else touched
        self.assertEqual(self.j.convert_done_dates()["todos"], 0)       # already done
        done = [t for t in self.j.todos(done=None) if t["title"] == "Rake leaves"][0]
        self.assertEqual(done["done_on"], dt.date(2026, 12, 16))

    def test_ticking_adds_and_removes_the_date(self):
        tid = next(t["id"] for t in self.j.todos() if t["title"] == "Plant garlic")
        self.j.set_todo(tid, True)
        body = self.j.entry(D).body
        self.assertIn(f"- [x] Plant garlic #garden (done {dt.date.today().isoformat()})", body)
        self.j.set_todo(tid, False)
        self.assertIn("- [ ] Plant garlic #garden\n", self.j.entry(D).body + "\n")

    def test_priorities(self):
        d2 = D + dt.timedelta(days=1)
        self.j.save(Entry(date=d2, meta={"date": d2}, body=(
            "- [ ] Pay the plumber #home #high\n- [ ] Order bulbs #garden ⏬\n- [ ] Book flights #work 🔼")))
        self.j.sync()
        by = {t["title"]: t for t in self.j.todos()}
        self.assertEqual(by["Pay the plumber"]["priority"], 3)
        self.assertEqual(by["Pay the plumber"]["tags"], ["home"])            # #high isn't a category
        self.assertEqual(by["Order bulbs"]["priority"], 1)                    # Obsidian Tasks symbol
        self.assertEqual(by["Book flights"]["priority"], 2)
        self.assertEqual(by["Plant garlic"]["priority"], 0)
        r = todo_report(self.j, dt.date(2026, 12, 1), dt.date(2026, 12, 31), dt.date(2026, 12, 31))
        self.assertNotIn("high", [g["tag"] for g in r["tags"]])
        self.assertEqual(r["priorities"]["open"], {"3": 1, "2": 1, "1": 1})
        # Changing a priority rewrites the tag, keeping the done date in place.
        tid = by["Plant garlic"]["id"]
        self.j.set_todo_priority(tid, 2)
        self.assertIn("- [ ] Plant garlic #garden #medium", self.j.entry(D).body)
        self.j.set_todo_priority(by["Order bulbs"]["id"], 3)
        self.assertIn("- [ ] Order bulbs #garden #high", self.j.entry(d2).body)
        self.j.set_todo_priority(by["Pay the plumber"]["id"], 0)
        self.assertIn("- [ ] Pay the plumber #home\n", self.j.entry(d2).body)
        rake = next(t for t in self.j.todos(done=None) if t["title"] == "Rake leaves")
        self.j.set_todo_priority(rake["id"], 1)
        self.assertIn("- [x] Rake leaves #garden #low (done 2026-12-16)", self.j.entry(D).body)

    def test_one_parser_for_todo_text(self):
        p = parse_todo_text("Pay plumber #Home #high (done 2026-12-16)", ["high", "medium", "low"])
        self.assertEqual((p.title, p.tags, p.priority, p.done_on),
                         ("Pay plumber", ["home", "high"], 3, "2026-12-16"))
        self.assertEqual(parse_todo_text("Order bulbs ⏬").priority, 1)       # Tasks symbol, no tags needed
        self.assertEqual(parse_todo_text("Party \U0001F389 #fun").title, "Party \U0001F389")   # other emoji stay
        self.assertEqual(parse_todo_text("Call Sam").priority, 0)

    def test_with_priority(self):
        names = ["high", "medium", "low"]
        self.assertEqual(with_priority("Plant #garden", 2, names), "Plant #garden #medium")
        self.assertEqual(with_priority("Plant #garden #low", 3, names), "Plant #garden #high")
        self.assertEqual(with_priority("Plant #high", 0, names), "Plant")
        self.assertEqual(with_priority("Rake #garden (done 2026-12-16)", 1, names, "tasks"),
                         "Rake #garden #low \u2705 2026-12-16")

    def test_edit_todo_checks_the_text_first(self):
        tid = next(t["id"] for t in self.j.todos() if t["title"] == "Plant garlic")
        self.j.edit_todo(tid, lambda text, done: (text + " soon", done), expect_text="Plant garlic #garden")
        self.assertIn("- [ ] Plant garlic #garden soon", self.j.entry(D).body)
        # The caller saw the old text, so the edit is refused rather than landing on a changed line.
        with self.assertRaises(EntryError):
            self.j.edit_todo(tid, lambda text, done: (text, True), expect_text="Plant garlic #garden")
        self.assertIn("- [ ] Plant garlic #garden soon", self.j.entry(D).body)

    def test_priority_change_refuses_a_line_edited_elsewhere(self):
        tid = next(t["id"] for t in self.j.todos() if t["title"] == "Call Sam")
        path = self.j.path_for(D)
        path.write_text(path.read_text().replace("Call Sam", "Call Pat"))   # changed in Obsidian; index not synced
        with self.assertRaises(EntryError):
            self.j.set_todo_priority(tid, 3)
        self.assertNotIn("#high", path.read_text())

    def test_report(self):
        r = todo_report(self.j, dt.date(2026, 12, 1), dt.date(2026, 12, 31), dt.date(2026, 12, 31))
        tags = {g["tag"]: g for g in r["tags"]}
        self.assertEqual(tags["garden"], {"tag": "garden", "open": 1, "added": 2, "done": 1})
        self.assertEqual(tags["work"]["done"], 1)        # undated: counted on its note's day, Dec 14
        self.assertEqual(tags["untagged"]["open"], 1)
        self.assertEqual(r["unit"], "day")
        self.assertEqual(r["series"][15]["counts"], {"garden": 1})   # Dec 16
        self.assertEqual(r["totals"], {"open": 2, "done": 2, "added": 4})
        self.assertEqual([x["title"] for x in r["done"]], ["Rake leaves", "Send draft"])
        y = todo_report(self.j, dt.date(2026, 1, 1), dt.date(2027, 12, 31))
        self.assertEqual(y["unit"], "month")
        q = todo_report(self.j, dt.date(2026, 12, 1), dt.date(2027, 2, 28))
        self.assertEqual(q["unit"], "week")
        self.assertEqual(q["series"][0]["start"], "2026-12-01")      # weeks are cut to the range


if __name__ == "__main__":
    unittest.main()
