import datetime as dt
import tempfile
import unittest
from pathlib import Path

from station.entries import Entry
from station.journal import Journal
from station.search import Query, search

D = dt.date(2026, 12, 20)


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.j = Journal.create(base / "J", cache=base / "cache")
        self.j.set_setting("entry_template", "")
        add = lambda i, body, **meta: self.j.save(Entry(date=D - dt.timedelta(days=i), meta={"date": D - dt.timedelta(days=i), **meta}, body=body))
        add(0, "Coffee with @Sam, planned the raised beds. #garden\n- [ ] Order compost #garden #high")
        add(1, "Wrote to sam@example.com about the budget. #work")
        add(2, "Walked with @sam and @Mom. Gardening books.", reading=["The Overstory, ch. 3"])
        self.j.sync()

    def tearDown(self):
        self.j.close()
        self.tmp.cleanup()

    def dates(self, q):
        return [e["date"] for e in search(self.j, q)["entries"]]

    def test_queries(self):
        self.assertEqual(self.dates("@sam"), ["2026-12-20", "2026-12-18"])        # not the e-mail address
        self.assertEqual(self.dates("#garden"), ["2026-12-20"])
        self.assertEqual(self.dates("garden"), ["2026-12-20", "2026-12-18"])     # word start: Gardening too
        self.assertEqual(self.dates('"raised beds"'), ["2026-12-20"])
        self.assertEqual(self.dates("@sam -@mom"), ["2026-12-20"])
        self.assertEqual(self.dates("overstory"), ["2026-12-18"])                # tracker text is searched
        r = search(self.j, "compost")
        self.assertEqual([t["title"] for t in r["todos"]], ["Order compost"])
        self.assertEqual(r["todos"][0]["priority"], 3)
        snip = search(self.j, "overstory")["entries"][0]["snippets"][0]
        self.assertEqual(snip["field"], "Reading")

    def test_highlights_and_browse(self):
        s = search(self.j, "raised")["entries"][0]["snippets"][0]
        a, b = s["marks"][0]
        self.assertEqual(s["text"][a:b], "raised")
        browse = search(self.j, "")
        self.assertTrue(browse["empty"])
        self.assertEqual({m["name"].lower(): m["days"] for m in browse["mentions"]}, {"sam": 2, "mom": 1})
        self.assertIn("garden", [t["name"] for t in browse["tags"]])

    def test_parse(self):
        q = Query.parse('#a -"b c" @d e')
        self.assertEqual([(w, shown) for w, _, shown in q.terms], [(True, "#a"), (False, '"b c"'), (True, "@d"), (True, "e")])


if __name__ == "__main__":
    unittest.main()
