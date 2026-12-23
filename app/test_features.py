import json
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

import classify
import collector
import expiry
import library
import panels
import reader


class Features(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.path = self.folder / "sample.db"
        self.db = collector.connect(self.path)
        self.addCleanup(self.db.close)

    def save(self, at, url="https://example.org/1"):
        collector.save(self.db, "cls", {url: ("甲", collector.day_now(), "pubDate")}, collector.day_now(), at)

    def test_calendar_window(self):
        self.assertEqual(expiry.window("2027-01-01"),("2027-01-01","2026-12-31"))
        self.assertIn("2024-02-29",expiry.window("2024-03-01"))
        self.assertNotIn("2024-02-29",expiry.window("2024-03-02"))
        dates = ["2026-12-17","2026-12-18","2026-12-19","2026-12-20","2026-12-21",None,"","2026-12"]
        collector.save(self.db,"cls",{str(i):("标题",d,"列表") for i,d in enumerate(dates)},"2026-12-20")
        self.assertEqual(self.db.execute("SELECT count(*) FROM articles").fetchone()[0],2)
        self.assertEqual(self.db.execute("SELECT published FROM articles ORDER BY published").fetchall(),
                         [("2026-12-19",),("2026-12-20",)])
        self.assertEqual(expiry.purge(self.db,"2026-12-21"),1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sightings").fetchone()[0],1)
        collector.save(self.db,"cls",{"1":("更新","2026-12-21","列表")},"2026-12-21")
        self.assertEqual(self.db.execute("SELECT count(*) FROM articles").fetchone()[0],2)
        self.assertIsNone(collector.day_of("2026-12"))

    def test_saved_files(self):
        html = self.folder / "甲.html"
        html.write_text('<!-- saved from url=(0021)https://example.org/1 -->'
                        '<meta charset="utf-8"><title>本地页面</title>', encoding="utf8")
        other = self.folder / "乙.mhtml"
        other.write_bytes(b"Snapshot-Content-Location: https://example.org/2\r\nSubject: ABC\r\n\r\n")
        (self.folder / "other.txt").touch()
        self.save(time.time())
        records = library.scan(self.db, self.folder)
        self.assertEqual({(t,u) for _,t,u,_ in records},
                         {("本地页面","https://example.org/1"),("ABC","https://example.org/2")})
        expiry.purge(self.db, "2099-01-01")
        self.assertEqual(len(library.scan(self.db,self.folder)), 2)
        with patch("library.send2trash", side_effect=lambda p: Path(p).rename(self.folder/"removed.test")) as recycle:
            library.remove(self.db,self.folder,html)
            recycle.assert_called_once_with(str(html))
        self.assertEqual(len(library.scan(self.db,self.folder)),1)
        other.unlink()
        self.assertFalse(library.scan(self.db,self.folder))

    @patch("library.requests.get")
    def test_text_save(self, get):
        get.return_value.content = ("<article><p>" + "test "*50 + "</p><script>bad()</script></article>").encode()
        path = library.snapshot(self.folder,"试读 <A>","https://example.org/1")
        self.assertNotIn("bad()",path.read_text("utf8"))
        self.assertEqual(library.metadata(path), ("试读 <A>","https://example.org/1"))

    @patch("classify.requests.post")
    def test_title_only(self, post):
        config = dict(model="model", endpoint="https://example.org/v1/chat/completions",
                      categories=["政策","社会"], folder="private", startup=["cls"])
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"choices":[{"message":{"content":'["政策"]'}}]}
        self.assertEqual(classify.classify(["测试"],config,"secret"),["政策"])
        payload = post.call_args.kwargs["json"]
        self.assertEqual(json.loads(payload["messages"][1]["content"]), ["测试"])
        for hidden in ("private","secret","cls"):
            self.assertNotIn(hidden,json.dumps(payload))
        with self.assertRaises(ValueError):
            classify.classify(["标题","标题2"],config)
        with self.assertRaises(ValueError):
            classify.classify(["标题"],dict(config,categories=["其他"]))

    def ui(self,manual):
        root = tk.Tk()
        root.withdraw()
        return reader.Reader(root,self.path,manual)

    def wait(self,ui):
        end = time.monotonic()+4
        while ui.busy and time.monotonic()<end:
            ui.root.update()
            time.sleep(.02)
        self.assertFalse(ui.busy)

    @patch("collector.fetch")
    def test_source_controls(self,fetch):
        ui = self.ui(True)
        ui.update_config(dict(ui.config, startup=["stats"]))
        ui.close()
        fetch.return_value={"https://example.org/2": ("乙",collector.day_now(),"pubDate")}
        ui=self.ui(False)
        try:
            self.wait(ui)
            fetch.assert_not_called()
            ui.home.invoke()
            self.wait(ui)
            self.assertEqual([v.args[0]["id"] for v in fetch.call_args_list], ["stats"])
            ui.update_config(dict(ui.config,startup=[]))
            self.assertTrue(ui.home.instate(["disabled"]))
            panels.settings(ui)
            ui.root.update()
            for window in ui.root.winfo_children():
                if isinstance(window,tk.Toplevel):
                    window.destroy()
            panels.favorites(ui)
            ui.root.update()
            self.assertTrue(ui.library_win.winfo_exists())
        finally:
            ui.close()

    def test_tag_and_filter(self):
        self.save(time.time())
        self.save(time.time(),"https://example.org/2")
        ui = self.ui(True)
        try:
            ui.update_config(dict(ui.config,endpoint="https://example.org/api",model="demo"))
            ui.table.selection_set(next(iter(ui.links)))
            ui.mark.set("政策")
            ui.tag()
            ui.table.selection_set(next(k for k,v in ui.links.items() if not v[2]))
            ui.mark.set("社会")
            ui.tag()
            for label in ("政策","社会"):
                ui.category.set(label)
                ui.show()
                self.assertEqual([v[2] for v in ui.links.values()],[label])
            ui.category.set("未分类")
            ui.show()
            self.assertFalse(ui.links)
        finally:
            ui.close()
