import datetime as dt
import http.client
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from station.journal import Journal
from station.server import make_server

D = "2026-12-25"


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.j = Journal.create(base / "Journal", cache=base / "cache")
        self.srv = make_server(self.j)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.j.close()
        self.tmp.cleanup()

    def req(self, method, path, body=None, token=True, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Content-Type": "application/json",
                   "Host": host or f"127.0.0.1:{self.port}"}
        if token:
            headers["X-Station-Token"] = self.srv.token
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        try:
            return r.status, json.loads(data)
        except ValueError:
            return r.status, data

    def test_a_slow_request_does_not_block_others(self):
        from unittest import mock
        started = threading.Event()

        def slow_clipboard():
            started.set()
            time.sleep(1.5)
            return "text"
        results = {}
        with mock.patch("station.server.clipboard_read", slow_clipboard):
            t = threading.Thread(target=lambda: results.update(clip=self.req("GET", "/api/clipboard")))
            t.start()
            self.assertTrue(started.wait(3))
            began = time.monotonic()
            self.assertEqual(self.req("GET", "/api/bootstrap")[0], 200)       # answered while it waits
            self.assertLess(time.monotonic() - began, 1.0)
            t.join()
        self.assertEqual(results["clip"][1]["text"], "text")

    def test_todo_changes_refuse_a_changed_line(self):
        self.req("PUT", f"/api/day/{D}", {"body": "", "todos": [{"text": "Plant garlic", "done": False}]})
        self.j.sync()
        tid = f"{D}:{self.j.todos()[0]['line']}"
        s, r = self.req("PUT", "/api/todo/priority", {"id": tid, "level": 3, "text": "Something else"})
        self.assertEqual(s, 422)
        self.assertEqual(self.req("PUT", "/api/todo/priority", {"id": tid, "level": 3})[0], 200)
        self.assertIn("#high", self.j.entry(dt.date.fromisoformat(D)).body)

    def test_token_and_host_are_required(self):
        self.assertEqual(self.req("GET", "/api/bootstrap", token=False)[0], 403)
        self.assertEqual(self.req("GET", "/api/bootstrap", host="evil.example")[0], 403)
        status, page = self.req("GET", "/", token=False)
        self.assertEqual(status, 200)
        self.assertIn(self.srv.token.encode(), page)

    def test_static_files_stay_inside_web_folder(self):
        self.assertEqual(self.req("GET", "/static/../server.py")[0], 404)
        self.assertEqual(self.req("GET", "/static/app.js")[0], 200)

    def test_save_and_reload(self):
        s, day = self.req("GET", f"/api/day/{D}")
        self.assertFalse(day["exists"])
        s, saved = self.req("PUT", f"/api/day/{D}", {
            "body": "Hello world.\n- [ ] Call Sam #home", "mtime": None,
            "values": {"mood": 7, "coffee": 2, "exercise": [{"type": "walk", "duration": "30"}],
                       "words": 999, "nonsense": 1}})
        self.assertEqual(s, 200)
        self.assertTrue(saved["exists"])
        self.assertEqual(saved["values"]["exercise"], [{"type": "walk", "duration": 30}])
        self.assertNotIn("words", saved["values"])
        self.assertEqual(saved["words"], 4)
        self.assertEqual(len(saved["todos"]), 1)
        text = self.j.path_for(dt.date.fromisoformat(D)).read_text()
        self.assertIn("mood: 7", text)
        self.assertIn("nonsense: 1", text)      # kept, not lost, though no tracker has that name

    def test_hand_added_tracker_is_followed_and_never_dropped(self):
        import time
        self.j.refresh_trackers()
        f = self.j.trackers_file
        time.sleep(0.01)
        f.write_text(f.read_text() + "- id: x\n  name: X\n  type: checkbox\n  label: X\n  color: '#FF3077'\n")
        s, day = self.req("GET", f"/api/day/{D}")
        self.assertIn("x", [t["id"] for t in day["trackers"]])
        s, saved = self.req("PUT", f"/api/day/{D}", {"body": "hi", "mtime": None, "values": {"x": True, "zz": 3}})
        text = self.j.path_for(dt.date.fromisoformat(D)).read_text()
        self.assertIn("x: true", text)
        self.assertIn("zz: 3", text)          # unknown to Station, kept rather than lost

    def test_invalid_value_is_reported_and_rest_saved(self):
        s, saved = self.req("PUT", f"/api/day/{D}", {"body": "x", "mtime": None, "values": {"mood": 42, "coffee": 1}})
        self.assertEqual(s, 200)
        self.assertIn("mood", saved["errors"])
        self.assertEqual(saved["values"], {"coffee": 1})

    def test_title_is_offered_but_not_saved_alone(self):
        self.j.set_setting("entry_template", "")
        self.j.set_setting("entry_title", "# YYYYMMDD")
        s, day = self.req("GET", f"/api/day/{D}")
        self.assertEqual(day["body"], "# 20261225\n\n")       # with room to write under it
        self.assertFalse(day["exists"])
        self.req("PUT", f"/api/day/{D}", {"body": "# 20261225\n\n", "mtime": None, "values": {"mood": None}})
        self.assertFalse(self.j.path_for(dt.date.fromisoformat(D)).exists())
        s, saved = self.req("PUT", f"/api/day/{D}", {"body": "# 20261225\n\n", "mtime": None, "values": {"mood": 6}})
        self.assertTrue(saved["exists"])
        self.assertIn("# 20261225", self.j.path_for(dt.date.fromisoformat(D)).read_text())

    def test_template_offered_with_cursor(self):
        s, day = self.req("GET", f"/api/day/{D}")
        self.assertEqual(day["body"], "# 20261225\n\n")      # the Todo section goes to the panel
        self.assertEqual(day["day_todos"], [])
        self.assertEqual(day["cursor"], 12)
        self.req("PUT", f"/api/day/{D}", {"body": day["body"], "mtime": None, "values": {}})
        self.assertFalse(self.j.path_for(dt.date.fromisoformat(D)).exists())   # untouched template: no file

    def test_no_entries_for_days_still_to_come(self):
        future = (dt.date.today() + dt.timedelta(days=3)).isoformat()
        s, day = self.req("GET", f"/api/day/{future}")
        self.assertTrue(day["future"])
        s, res = self.req("PUT", f"/api/day/{future}", {"body": "Not yet", "mtime": None, "values": {"mood": 5}})
        self.assertEqual(s, 422)
        self.assertIn("hasn't happened yet", res["error"])
        self.assertFalse(self.j.path_for(dt.date.fromisoformat(future)).exists())
        # A note already there (made in another program) can still be edited.
        p = self.j.path_for(dt.date.fromisoformat(future))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("Planned elsewhere.")
        s, res = self.req("PUT", f"/api/day/{future}", {"body": "Planned elsewhere. More.", "mtime": None, "values": {}})
        self.assertEqual(s, 200)
        from station.entries import EntryError
        with self.assertRaises(EntryError):
            self.j.log("mood", 5, dt.date.today() + dt.timedelta(days=10))

    def test_todos_kept_in_their_section(self):
        path = self.j.path_for(dt.date.fromisoformat(D))
        s, day = self.req("PUT", f"/api/day/{D}", {"body": "# 20261225\n\nA quiet day.", "mtime": None, "values": {},
            "todos": [{"text": "Call Sam #home #high", "done": False}, {"text": "Rake leaves", "done": True}]})
        text = path.read_text()
        today = dt.date.today().isoformat()
        self.assertTrue(text.endswith(f"A quiet day.\n\n# Todo\n- [ ] Call Sam #home #high\n- [x] Rake leaves (done {today})\n"), text)
        self.assertEqual(day["body"], "# 20261225\n\nA quiet day.")
        self.assertEqual([t["text"] for t in day["day_todos"]], ["Call Sam #home #high", "Rake leaves"])
        self.assertEqual(day["words"], 3)                         # todos aren't writing
        # Editing the writing alone leaves the todos as they were.
        s, day = self.req("PUT", f"/api/day/{D}", {"body": "# 20261225\n\nA quiet day. More.", "mtime": day["mtime"], "values": {},
                                                   "todos": day["day_todos"]})
        self.assertIn(f"- [x] Rake leaves (done {today})", path.read_text())
        # Removing every todo removes the section.
        self.req("PUT", f"/api/day/{D}", {"body": day["body"], "mtime": day["mtime"], "values": {}, "todos": []})
        self.assertNotIn("# Todo", path.read_text())

    def test_untouched_template_with_properties_isnt_saved(self):
        tpl = self.j.root / "templates" / "daily.md"
        tpl.write_text("---\ntags:\n- daily\n---\n# {{date:YYYYMMDD}}\n\n{{cursor}}")
        s, day = self.req("GET", f"/api/day/{D}")
        self.req("PUT", f"/api/day/{D}", {"body": day["body"], "mtime": None, "values": {}, "todos": []})
        p = self.j.path_for(dt.date.fromisoformat(D))
        self.assertFalse(p.exists())
        self.assertFalse(p.parent.exists())                       # and no empty folder left behind
        self.req("PUT", f"/api/day/{D}", {"body": day["body"] + "Something.", "mtime": None, "values": {}, "todos": []})
        self.assertIn("tags:\n- daily", p.read_text())

    def test_short_sessions_are_kept_short(self):
        p = self.j.path_for(dt.date.fromisoformat(D))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("---\nsubject: birthday\nexercise:\n- walk\n---\n\nDinner out.\n")
        self.j.sync()
        s, day = self.req("GET", f"/api/day/{D}")
        self.assertEqual(day["values"]["exercise"], [{"type": "walk"}])
        # Saving other changes leaves "- walk" as it was written.
        self.req("PUT", f"/api/day/{D}", {"body": day["body"] + " More.", "mtime": day["mtime"],
                                           "values": {**day["values"]}, "todos": day["day_todos"]})
        self.assertIn("exercise:\n- walk\n", p.read_text())
        # Adding a run with no details writes it the short way too; one with a duration needs fields.
        s, day = self.req("GET", f"/api/day/{D}")
        self.req("PUT", f"/api/day/{D}", {"body": day["body"], "mtime": day["mtime"], "todos": day["day_todos"],
                                           "values": {"exercise": [{"type": "walk"}, {"type": "run"}]}})
        self.assertIn("exercise:\n- walk\n- run\n", p.read_text())
        s, day = self.req("GET", f"/api/day/{D}")
        self.req("PUT", f"/api/day/{D}", {"body": day["body"], "mtime": day["mtime"], "todos": day["day_todos"],
                                           "values": {"exercise": [{"type": "walk"}, {"type": "run", "duration": 20}]}})
        self.assertIn("- type: run\n  duration: 20", p.read_text())

    def test_empty_day_creates_no_file(self):
        s, saved = self.req("PUT", f"/api/day/{D}", {"body": "", "mtime": None, "values": {"mood": None}})
        self.assertEqual(s, 200)
        self.assertFalse(self.j.path_for(dt.date.fromisoformat(D)).exists())

    def test_conflict_when_file_changed_elsewhere(self):
        s, saved = self.req("PUT", f"/api/day/{D}", {"body": "first", "mtime": None, "values": {}})
        p = self.j.path_for(dt.date.fromisoformat(D))
        time.sleep(0.01)
        p.write_text(p.read_text().replace("first", "edited in vim"))
        s, res = self.req("PUT", f"/api/day/{D}", {"body": "second", "mtime": saved["mtime"], "values": {}})
        self.assertEqual(s, 409)
        self.assertIn("edited in vim", res["current"]["body"])
        s, res = self.req("PUT", f"/api/day/{D}", {"body": "second", "mtime": saved["mtime"], "values": {}, "force": True})
        self.assertEqual(s, 200)
        self.assertIn("second", p.read_text())

    def test_open_link(self):
        opened = []
        self.srv.opener = lambda url, extra: opened.append((url, list(extra)))  # record, don't open
        self.assertEqual(self.req("POST", "/api/open", {"url": "https://example.com/a"})[0], 200)
        self.assertEqual(opened, [("https://example.com/a", [])])
        self.assertEqual(self.req("POST", "/api/open", {"url": "https://x"}, token=False)[0], 403)
        from station.server import open_link
        for bad in ("javascript:alert(1)", "-x", "https://a\nb", "onenote://x"):
            with self.assertRaises(ValueError):
                open_link(bad)   # onenote is refused because no extra kinds are passed
        import station.server as srvmod
        calls = []
        real = srvmod.subprocess.Popen
        srvmod.subprocess.Popen = lambda args, **kw: calls.append(args)
        try:
            open_link("zotero://select/library/items/UT7VNRKA")
            open_link("obsidian://open?vault=Notes&file=Ideas")
            open_link("onenote://page", ["onenote"])
            open_link("mailto:sam@example.com")
        finally:
            srvmod.subprocess.Popen = real
        if calls:  # xdg-open exists on this machine
            self.assertEqual(calls[0], ["xdg-open", "zotero://select/library/items/UT7VNRKA"])

    def test_open_files_and_folders(self):
        import os
        import station.server as srvmod
        from station.server import open_link
        base = Path(self.tmp.name)
        (base / "My Docs").mkdir()
        pdf = base / "My Docs" / "report.pdf"; pdf.write_text("%PDF")
        script = base / "run-me.sh"; script.write_text("echo hi"); os.chmod(script, 0o755)
        launcher = base / "app.desktop"; launcher.write_text("[Desktop Entry]")
        calls = []
        real_popen, real_which = srvmod.subprocess.Popen, srvmod.shutil.which
        srvmod.subprocess.Popen = lambda args, **kw: calls.append(args[1])
        srvmod.shutil.which = lambda name: "/usr/bin/xdg-open"
        try:
            self.assertEqual(open_link(pdf.as_uri())["opened"], "file")              # file:///…/My%20Docs/report.pdf
            self.assertEqual(open_link(str(pdf))["opened"], "file")                  # a plain path
            self.assertEqual(open_link(str(base / "My Docs"))["opened"], "folder")
            self.assertEqual(open_link(script.as_uri())["opened"], "containing-folder")
            self.assertEqual(open_link(str(launcher))["opened"], "containing-folder")
            with self.assertRaises(ValueError):
                open_link(str(base / "missing.pdf"))
        finally:
            srvmod.subprocess.Popen, srvmod.shutil.which = real_popen, real_which
        self.assertEqual(calls, [str(pdf), str(pdf), str(base / "My Docs"), str(base), str(base)])

    def test_unexpected_problems_get_an_answer(self):
        import contextlib, io
        from station import server as srv
        real = srv.day_payload
        srv.day_payload = lambda j, d: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                s, res = self.req("GET", f"/api/day/{D}")
        finally:
            srv.day_payload = real
        self.assertEqual(s, 500)
        self.assertIn("something went wrong: boom", res["error"])

    def test_settings_and_theme_css(self):
        s, res = self.req("PUT", "/api/settings", {"theme": "meadow", "writing_font": "serif"})
        self.assertEqual(s, 200)
        self.assertEqual(self.req("PUT", "/api/settings", {"theme": "nope"})[0], 400)
        self.assertEqual(self.req("PUT", "/api/settings", {"rm_rf": True})[0], 400)
        s, css = self.req("GET", "/theme.css")
        self.assertIn(b"#F6F1E4", css)
        self.req("PUT", "/api/settings", {"follow_system": True})
        s, css = self.req("GET", "/theme.css")
        self.assertIn(b"prefers-color-scheme: dark", css)


if __name__ == "__main__":
    unittest.main()
