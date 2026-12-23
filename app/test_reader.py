import tempfile
import time
import tkinter as tk
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import collector as c
import reader


class Tests(unittest.TestCase):
    def test_feed(self):
        xml = b"""<rss><channel>
        <item><title>Latest</title><link>https://abc.org/a?utm_source=b</link>
        <pubDate>Sat, 19 Dec 2026 18:00:00 GMT</pubDate></item>
        <item><title>Duplicate</title><link>https://abc.org/a</link></item>
        <item><title>Blocked</title><link>javascript:void(0)</link></item>
        </channel></rss>"""
        self.assertEqual(c.extract(c.SOURCES[3], xml),
                         {"https://abc.org/a": ("Latest", "2026-12-20", "pubDate")})
        with self.assertRaises(ValueError):
            c.extract(c.SOURCES[3], b"<html/>")

    def test_atom(self):
        xml = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>B</title>
        <link rel="self" href="/feed"/><link rel="alternate" href="/1"/>
        <updated>2026-12-20</updated></entry></feed>"""
        self.assertEqual(list(c.feed(xml)), [("B", "/1", "", "")])

    def test_dates(self):
        stamp = datetime(2026, 1, 1, 1, 10, tzinfo=c.BEIJING)
        self.assertEqual(c.page_day("昨天 11:00", stamp), "2025-12-31")
        self.assertEqual(c.page_day("12-30 11:00", stamp), "2025-12-30")
        self.assertEqual(c.page_day("5分钟前", stamp), "2026-01-01")
        self.assertIsNone(c.page_day("1小时前", stamp))
        self.assertIsNone(c.page_day("昨天", None))

    def test_history(self):
        db = c.connect(":memory:")
        for key, date, basis in [("a", None, ""), ("b", "2026-11-30", "pubDate"),
                                 ("c", "2026-12-01", "推算"), ("a", None, "")]:
            c.save(db, key, {"abc": ("title", date, basis)}, "2026-12-01")
        self.assertEqual(db.execute("select published from articles").fetchall(), [("2026-11-30",)])
        self.assertEqual(db.execute("select count(*) from sightings").fetchone()[0], 2)
        db.close()

    def test_failure(self):
        with tempfile.TemporaryDirectory() as tmp, patch("collector.fetch") as fetch:
            fetch.side_effect = [ValueError("bad"), {"abc": ("t", c.day_now(), "pubDate")}]
            report = c.collect(c.SOURCES[1:3], Path(tmp)/"test.db")
            self.assertEqual(sum(v.startswith("失败") for v in report.values()), 1)

    def test_manual(self):
        with tempfile.TemporaryDirectory() as tmp, patch("collector.fetch") as fetch:
            root = tk.Tk()
            root.withdraw()
            ui = reader.Reader(root, Path(tmp)/"test.db", manual=True)
            try:
                root.update()
                fetch.assert_not_called()
                fetch.return_value = {"https://example.com/": ("Title", c.day_now(), "pubDate")}
                ui.scope.set("中新网 · 财经")
                ui.show()
                ui.single.invoke()
                until = time.monotonic() + 3
                while ui.busy and time.monotonic() < until:
                    root.update()
                    time.sleep(.01)
                fetch.assert_called_once_with(next(s for s in c.SOURCES if s["id"] == "cns_finance"))
                self.assertEqual(len(ui.links), 1)
                ui.mode.current(1)
                ui.day.set(c.day_now())
                ui.show()
                self.assertEqual(len(ui.links), 1)
                ui.scope.set(reader.HOME)
                ui.show()
                self.assertEqual(len(ui.links), 0)
                fetch.assert_called_once()
            finally:
                ui.close()
