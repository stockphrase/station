import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from station import notes
from station.journal import Journal
from station.server import make_server


class NotesTests(unittest.TestCase):
    def setUp(self):
        notes._cache.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.vault = self.base / "My Vault"
        (self.vault / ".obsidian").mkdir(parents=True)
        for rel in ["Garden plan.md", "Projects/Garden plan.md", "Projects/Roof repair.md",
                    "Ideas/Plant a tree.md", ".trash/Deleted.md", "Journal/2026/2026-12-26.md"]:
            f = self.vault / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("x")
        self.j = Journal.create(self.base / "Station", cache=self.base / "cache")
        self.j.set_layout(str(self.vault / "Journal"), "YYYY/YYYY-MM-DD")

    def tearDown(self):
        self.j.close()
        self.tmp.cleanup()

    def names(self, q):
        return [n["name"] for n in notes.search_notes(self.j, q)]

    def test_lists_notes_but_not_trash_or_daily_entries(self):
        self.assertEqual(sorted(self.names("")), ["Garden plan", "Garden plan", "Plant a tree", "Roof repair"])
        self.assertEqual(self.names("2026"), ["2026-12-26"])          # starting with a number shows days

    def test_search_puts_names_starting_with_the_text_first(self):
        self.assertEqual(self.names("pla")[0], "Plant a tree")          # the name starts with it
        self.assertEqual(self.names("pla")[1:], ["Garden plan", "Garden plan"])   # a later word does
        self.assertEqual(self.names("zzz"), [])

    def test_link_text_is_the_name_unless_two_notes_share_it(self):
        links = {n["path"]: n["link"] for n in notes.search_notes(self.j, "")}
        self.assertEqual(links["Projects/Roof repair"], "Roof repair")
        self.assertEqual(links["Garden plan"], "Garden plan")                 # both Garden plans: use paths
        self.assertEqual(links["Projects/Garden plan"], "Projects/Garden plan")
        self.assertEqual(links["Ideas/Plant a tree"], "Plant a tree")

    def test_finding_the_note_a_link_points_to(self):
        find = lambda ref: notes.find_note(self.j, ref)
        self.assertEqual(find("[[Roof repair]]").path, "Projects/Roof repair")
        self.assertEqual(find("[[roof repair#Costs|the roof]]").path, "Projects/Roof repair")   # heading, alias, case
        self.assertEqual(find("![[Projects/Garden plan]]").path, "Projects/Garden plan")
        self.assertEqual(find("[[Garden plan]]").path, "Garden plan")         # the shallowest of two
        self.assertEqual(find("[[Plant a tree.md]]").name, "Plant a tree")
        self.assertIsNone(find("[[No such note]]"))
        self.assertEqual(find("[[2026-12-26]]").path, "Journal/2026/2026-12-26")   # days open too

    def test_obsidian_address(self):
        note = notes.find_note(self.j, "[[Roof repair]]")
        self.assertEqual(notes.obsidian_uri(self.j, note),
                         "obsidian://open?vault=My%20Vault&file=Projects%2FRoof%20repair")

    def test_outside_a_vault_there_are_no_notes(self):
        j = Journal.create(self.base / "Other", cache=self.base / "cache2")
        try:
            self.assertEqual(notes.search_notes(j, ""), [])
        finally:
            j.close()


class NotesServerTests(NotesTests):
    def setUp(self):
        super().setUp()
        self.opened = []
        self.srv = make_server(self.j)
        self.srv.opener = lambda url, schemes=(): self.opened.append(url) or {"opened": "link"}
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def req(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(method, path, body=json.dumps(body) if body is not None else None,
                  headers={"X-Station-Token": self.srv.token, "Content-Type": "application/json"})
        r = c.getresponse()
        data = json.loads(r.read())
        c.close()
        return r.status, data

    def test_the_page_can_search_and_open_notes(self):
        s, r = self.req("GET", "/api/notes?q=roof")
        self.assertEqual((s, [n["link"] for n in r["notes"]]), (200, ["Roof repair"]))
        s, r = self.req("POST", "/api/open", {"url": "[[Roof repair|the roof]]"})
        self.assertEqual(s, 200)
        self.assertEqual(self.opened, ["obsidian://open?vault=My%20Vault&file=Projects%2FRoof%20repair"])

    def test_a_link_to_nothing_says_so(self):
        s, r = self.req("POST", "/api/open", {"url": "[[No such thing]]"})
        self.assertEqual(s, 400)
        self.assertIn("doesn't match a note or file", r["error"])
        self.assertEqual(self.opened, [])


if __name__ == "__main__":
    unittest.main()
