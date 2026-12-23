import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import collector as c
import webdesk as w


class BatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "app" / "news.sqlite3"
        self.path.parent.mkdir()
        self.app = w.Desk(self.path, manual=True)

    def test_catalog(self):
        sites = {s["site"] for s in c.SOURCES if s["group"] != "政府机构"}
        self.assertEqual(len(sites), 24)
        for site in sites:
            items = [s for s in c.SOURCES if s["site"] == site]
            self.assertEqual(sum(s["main"] for s in items), 1)
            self.assertEqual(len(items), len({s["section"] for s in items}))
        self.assertEqual(w.DEFAULT, [])
        self.assertFalse(any(s["startup"] for s in c.SOURCES))

    @patch("collector.fetch")
    def test_save_only_and_restart(self, fetch):
        ids = ["xinhua_金融","nbd_金融"]
        self.app.execute(dict(action="settings",section="manual",ids=ids+ids))
        restored = w.Desk(self.path,manual=True)
        state = restored.execute(dict(action="start"))
        self.assertEqual(state["config"]["manualIds"],ids)
        self.assertEqual(state["config"]["startup"],w.DEFAULT)
        restored.execute(dict(action="settings",section="sources",ids=["gov"],manual=True))
        self.assertEqual(w.Desk(self.path).config["manualIds"],ids)
        restored.execute(dict(action="settings",section="manual",ids=[]))
        self.assertEqual(w.Desk(self.path).config["manualIds"],[])
        fetch.assert_not_called()

    @patch("classify.classify",return_value=["其他"])
    @patch("collector.fetch")
    def test_same_story_multiple_selected_sites(self, fetch, ai):
        self.app.key="test-only"
        ids=["nbd_金融","yicai_金融","xinhua_财经"]
        fetch.return_value={"https://example.org/1":("标题", c.day_now(),"pubDate")}
        state=self.app.execute(dict(action="fetch",ids=ids+ids,saveSelection=True))
        self.assertCountEqual([call.args[0]["id"] for call in fetch.call_args_list],ids)
        self.assertEqual(len(state["articles"]),1)
        self.assertCountEqual(state["articles"][0]["seen"],ids)
        ai.assert_not_called()
        self.assertEqual(state["articles"][0]["category"],"")
        self.app.execute(dict(action="ai",urls=["https://example.org/1"],confirmed=True))
        ai.assert_called_once()
        self.assertEqual(ai.call_args.args[0],["标题"])
        self.assertEqual(w.Desk(self.path).config["manualIds"],ids)

    @patch("collector.fetch")
    def test_invalid_selection(self, fetch):
        for ids in ([], "gov", ["bad"], ["gov", "bad"]):
            with self.assertRaises(ValueError):
                self.app.execute(dict(action="fetch",ids=ids,saveSelection=True))
        fetch.assert_not_called()

    @patch("collector.request")
    def test_shared_page_separate_channels(self, request):
        response = Mock(headers={})
        rows = [dict(NewsTitle=ch+"新闻标题",url=f"/news/{i}.html",ChannelName=ch,
                     EntityPublishDate=c.day_now()) for i,ch in enumerate(("金融","汽车","要闻"))]
        response.content = ("<script>var latestList = "+json.dumps(rows)+";</script>").encode()
        request.return_value = response
        items = c.fetch_site([w.SOURCES["yicai_"+ch] for ch in ("金融","汽车")])
        self.assertEqual(request.call_count,1)
        for key, articles in items.items():
            self.assertEqual([v[0] for v in articles.values()],[key.split("_")[1]+"新闻标题"])

    def test_ignore_sidebar_and_undated_links(self):
        data = """<div class="nrleft">
        <a href="/finance/2026-12-19/A1.html">这是一条栏目新闻</a>
        <a href="/finance/x.html">2026-12-20 标题含有日期</a>
        <a href="https://other.org/2026-12-19/a.html">这是一条外部链接</a>
        </div><a href="/foo/2026-12-20/b.html">这是一条右侧热榜</a>"""
        result=c.extract(w.SOURCES["zqrb_财经"],data.encode())
        self.assertEqual(list(result.values()),[("这是一条栏目新闻","2026-12-19","文章路径日期")])

    def test_relative_date_requires_response(self):
        self.assertIsNone(c.page_day("10:00", None))
        stamp = datetime(2026,1,1,0,12,tzinfo=c.BEIJING)
        self.assertEqual(c.page_day("12/31",stamp),"2025-12-31")
        self.assertIsNone(c.page_day("23:30",stamp))
        self.assertIsNone(c.page_day("1小时前",datetime(2026,1,1,1,12,tzinfo=c.BEIJING)))

    @patch("collector.request")
    def test_energy_empty_tail(self, request):
        request.return_value.json.return_value = {"list":[
            {"aid":"abc","title":"新闻","ext_xtime":"1797723565019"},{}]}
        res=c.fetch(w.SOURCES["energy_新能源"])
        self.assertEqual(res["https://www.cnenergynews.cn/article/abc"][1],"2026-12-20")
