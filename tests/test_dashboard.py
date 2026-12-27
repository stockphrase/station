import datetime as dt
import tempfile
import unittest
from pathlib import Path

from station.dashboard import dashboard, tracker_detail, value_label
from station.entries import Entry
from station.journal import Journal

TODAY = dt.date(2026, 12, 26)


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.j = Journal.create(base / "Journal", cache=base / "cache")
        for i in range(5):
            d = TODAY - dt.timedelta(days=i)
            self.j.save(Entry(date=d, meta={"date": d, "mood": 6 + i % 3, "coffee": 2,
                                            "exercise": [{"type": "run", "duration": 30}],
                                            "weight": 180 - i * 0.5},
                              body=f"Day {i} writing here.\n- [ ] Task {i} #home"))
        self.j.save(Entry(date=TODAY.replace(year=2025), meta={"date": TODAY.replace(year=2025)},
                          body="Snowed in last year."))
        self.j.sync()

    def tearDown(self):
        self.j.close()
        self.tmp.cleanup()

    def test_tiles_for_each_range(self):
        month = dashboard(self.j, TODAY, TODAY.replace(day=1), TODAY.replace(day=31))
        tiles = {t["id"]: t for t in month["tiles"]}
        self.assertEqual(tiles["exercise"]["big"], "5")        # days with exercise
        self.assertEqual(tiles["coffee"]["big"], "10")          # total
        self.assertEqual(tiles["weight"]["big"], "180")         # latest
        self.assertEqual(tiles["mood"]["big"], "6.8")           # average of 6,7,8,6,7
        self.assertEqual(tiles["meditation"]["big"], "0")
        self.assertEqual(tiles["words"]["label"], "Words")
        self.assertEqual(len(tiles["mood"]["cells"]), 31)
        self.assertTrue(tiles["mood"]["cells"][-1]["future"])   # Dec 31 is still to come
        self.assertEqual(month["streak"], 5)

        day = {t["id"]: t for t in dashboard(self.j, TODAY, TODAY, TODAY)["tiles"]}
        self.assertEqual(day["mood"]["big"], "6")
        self.assertEqual(day["exercise"]["big"], "30")          # that day's minutes
        self.assertEqual(day["meditation"]["big"], "—")
        self.assertEqual(len(day["mood"]["cells"]), 7)          # the week up to that day

        empty = {t["id"]: t for t in dashboard(self.j, TODAY, dt.date(2020, 1, 1), dt.date(2020, 1, 31))["tiles"]}
        self.assertEqual(empty["mood"]["big"], "—")

    def test_recent_on_this_day_and_todos(self):
        d = dashboard(self.j, TODAY)
        self.assertEqual(d["recent"][0]["date"], TODAY.isoformat())
        self.assertGreater(d["recent"][0]["mood_level"], 0)
        self.assertEqual(d["on_this_day"][0]["years"], 1)
        self.assertEqual(d["open_todos"], 5)
        self.assertEqual([t["title"] for t in d["todo_peek"]][:2], ["Task 4", "Task 3"])   # longest waiting first

    def test_detail(self):
        x = tracker_detail(self.j, "exercise", TODAY.replace(day=1), TODAY, TODAY)
        stats = dict(x["stats"])
        self.assertEqual(stats["Days"], "5")
        self.assertEqual(stats["Total min"], "150")
        self.assertEqual(stats["Most often"], "run (5)")
        self.assertEqual(x["rows"][0]["items"], ["run · 30 min"])
        w = tracker_detail(self.j, "weight", TODAY.replace(day=1), TODAY, TODAY)
        self.assertEqual(dict(w["stats"])["Change"], "+2.0")
        self.assertEqual(len(w["series"]), 5)

    def test_labels(self):
        t = self.j.tracker
        self.assertEqual(value_label(t("mood"), 7), "7 of 10")
        self.assertEqual(value_label(t("meditation"), True), "yes")
        self.assertEqual(value_label(t("words"), 1200), "1,200 words")
        self.assertEqual(value_label(t("reading"), ["a", "b"]), "2 items")
        self.assertEqual(value_label(t("coffee"), None), "nothing logged")


if __name__ == "__main__":
    unittest.main()
