import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import classify
import webdesk as w


class DeskTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "app"
        self.root.mkdir()
        self.path = self.root / 'news.sqlite3'
        self.settings = self.root / "settings.json"
        self.settings.write_text(json.dumps(dict(endpoint='https://api.deepseek.com',model='deepseek-flash',
                                      categories=['政策','其他'],startup=['cls','gov','yicai'])), 'utf8')
        self.app = w.Desk(self.path)

    @patch("classify.classify", return_value=["政策"])
    @patch("collector.fetch")
    def test_local_dedup(self, fetch, ai):
        self.app.key = "fake"
        title = "国务院发布促进服务业高质量发展若干措施"
        urls = [f"https://example.org/{i}" for i in range(5)]
        fetch.return_value = {u:(t,w.c.day_now(),"pubDate") for u,t in zip(
            urls,[title,"【快讯】"+title,"视频丨"+title,title,title])}
        self.app.execute(dict(action="fetch",ids=["gov"]))
        state = self.app.execute(dict(action="ai",confirmed=True,urls=urls[:3]))
        self.assertEqual(ai.call_args.args[0],[title])
        rows = {a["url"]:a for a in state["articles"]}
        self.assertEqual(len({rows[u]["story"] for u in urls[:3]}),1)
        self.assertEqual(rows[urls[3]]["category"],"")
        ai.reset_mock()
        state = self.app.execute(dict(action="ai",confirmed=True,urls=urls[3:4]))
        ai.assert_not_called()
        self.assertIn("少发 1 条",state["message"])
        self.app.execute(dict(action="tag",urls=urls[:1],label="其他"))
        self.app.execute(dict(action="ai",confirmed=True,urls=urls[4:]))
        ai.assert_called_once()

    def test_distinct_events(self):
        titles = [f"{name}发布前三季度业绩预告预计净利润增长{n}%"
                  for name,n in [("甲公司",10),("乙公司",10),("甲公司",11)]]
        self.assertEqual(len(set(w.dedup.representatives(titles).values())),3)

    @patch("collector.fetch")
    def test_once_and_manual(self,fetch):
        fetch.return_value={"https://example.org/article":("标题",w.c.day_now(),"pubDate")}
        self.app.execute(dict(action="state"))
        fetch.assert_not_called()
        self.app.execute(dict(action="start"))
        self.app.execute(dict(action="start"))
        fetch.assert_not_called()
        self.app.execute(dict(action="fetch",ids=["cls"]))
        self.assertEqual(fetch.call_args.args[0]["id"],"cls")
        self.app.execute(dict(action="settings",section="sources",ids=["cls"],manual=True))
        reloaded=w.Desk(self.path)
        self.assertEqual(reloaded.config["startup"],[])
        reloaded.execute(dict(action="start"))
        self.assertEqual(fetch.call_count,1)

    @patch("classify.requests.post")
    def test_deepseek(self,post):
        post.return_value.status_code=200
        post.return_value.json.return_value={"choices":[{"message":{"content":'{"labels":["政策"]}'}}]}
        cfg=self.app.config
        self.assertEqual(cfg["endpoint"],classify.DEEPSEEK)
        self.assertEqual(classify.classify(["标题"],dict(cfg,endpoint="https://api.deepseek.com/"),"fake-token"),["政策"])
        self.assertEqual(post.call_args.args[0],"https://api.deepseek.com/chat/completions")
        body=post.call_args.kwargs["json"]
        self.assertEqual(body["model"],"deepseek-flash")
        self.assertEqual(json.loads(body["messages"][1]["content"]),["标题"])
        self.assertEqual(body["response_format"]["type"],"json_object")
        post.return_value.status_code=401
        with self.assertRaisesRegex(ValueError,"401"):
            classify.classify(["标题"],cfg,"fake-token")

    def test_api_secret(self):
        response=self.app.execute(dict(action="settings",section="api",endpoint=classify.DEEPSEEK,
                                       model=classify.MODEL,key="fake-key"))
        self.assertTrue(response["hasKey"])
        self.assertNotIn('fake-key',json.dumps(response))
        self.assertNotIn('fake-key',self.settings.read_text('utf8'))
        self.app.update(dict(section="api",endpoint="https://example.org/chat",model="x"))
        self.assertEqual(self.app.key,"")

    @patch("collector.fetch")
    @patch("classify.classify")
    def test_existing_news(self,ai,fetch):
        urls = ["https://example.org/"+str(i) for i in range(3)]
        fetch.return_value={u:("标题"+str(i),w.c.day_now(),"pubDate") for i,u in enumerate(urls)}
        with patch.object(self.app, "has_key", return_value=False):
            self.app.execute(dict(action="fetch",ids=["cls"]))
        self.app.execute(dict(action="tag",urls=urls[:1],label="政策"))
        request=dict(action="ai",urls=urls[:2]+[urls[1],"missing"],confirmed=True)
        with self.assertRaises(ValueError):
            self.app.execute(dict(request,confirmed=False))
        self.app.key="fake"
        ai.side_effect=ValueError("接口异常")
        with self.assertRaisesRegex(ValueError,"接口异常"):
            self.app.execute(request)
        ai.side_effect=None
        ai.return_value=["其他"]
        data=self.app.execute(request)
        self.assertEqual(ai.call_args.args[0],["标题1"])
        self.assertEqual({a["url"]:a["category"] for a in data["articles"]},dict(zip(urls,["政策","其他",""])))
        ai.reset_mock()
        self.app.execute(request)
        ai.assert_not_called()

    @patch("collector.fetch")
    def test_tag_and_confirm(self,fetch):
        url="https://example.org/news"
        fetch.return_value={url:("新闻标题",w.c.day_now(),"pubDate")}
        self.app.execute(dict(action="fetch",ids=["cls"]))
        data=self.app.execute(dict(action="tag",urls=[url],label="政策"))
        self.assertEqual(data["articles"][0]["category"],"政策")
        with self.assertRaises(ValueError):
            self.app.execute(dict(action="ai",urls=[url],endpoint="https://example.com"))
        self.assertEqual(data["config"]["categories"],["政策","其他"])

    @patch("classify.classify")
    @patch("collector.fetch")
    def test_fetch_never_classifies(self,fetch,ai):
        today = w.c.day_now()
        good = ("合格", today, "pubDate")
        def sample(s):
            return {
                "gov":{"https://a/1":("首页条目",None,""),"https://a/old":("旧闻","2001-01-01","pubDate")},
                "gov_news":{"https://a/1":("官网",today,"DOCRELPUBTIME"),"https://a/2":good},
                "stats":{"https://a/3":good,"https://a/4":("未知",None,"")},
                "cls":{"https://a/5":("手动来源",today,"pubDate")}
            }[s["id"]]
        fetch.side_effect=sample
        self.app.key="fake"
        data=self.app.execute(dict(action="fetch",ids=["gov","stats"]))
        self.assertEqual(len(data["articles"]),2)
        self.assertTrue(all(not a["category"] for a in data["articles"]))
        self.app.execute(dict(action="tag",urls=["https://a/3"],label="政策"))
        self.app.execute(dict(action="fetch",ids=["cls"]))
        self.app.execute(dict(action="fetch"))
        self.app.execute(dict(action="settings",section="sources",ids=["cls"],manual=False))
        data=self.app.execute(dict(action="fetch"))
        ai.assert_not_called()
        self.assertEqual({a["url"]:a["category"] for a in data["articles"]},
                         {"https://a/1":"","https://a/3":"政策","https://a/5":""})

    def test_saved_key(self):
        self.app.update(dict(section="api",endpoint=classify.DEEPSEEK,model=classify.MODEL,
                             key="temporary-test-value",remember=True))
        self.assertNotIn(b"temporary-test-value",self.app.keyfile.read_bytes())
        other=w.Desk(self.path)
        self.assertEqual(other.key,"temporary-test-value")
        other.update(dict(section="api",endpoint=classify.DEEPSEEK,model=classify.MODEL,clear=True))
        self.assertFalse(other.keyfile.exists())
        self.assertFalse(other.key)

    def test_migrate_old(self):
        with w.closing(w.c.connect(self.path)) as db, db:
            db.execute("create table expired(digest blob primary key)")
            db.execute("insert into expired values (X'01')")
            for i,d in enumerate((None,"2021-12-20","2080-12-20",w.c.day_now())):
                db.execute("insert into articles(url,published,category,captured) values(?,?,?,0)",(str(i),d,"政策"))
                db.execute("insert into sightings values(?,?,?)",(w.c.day_now(),"cls",str(i)))
        with w.closing(w.c.connect(self.path)) as db:
            self.assertEqual(db.execute("select url,category from articles").fetchall(),[("3","政策")])
            self.assertEqual(db.execute("select url from sightings").fetchall(),[("3",)])
            self.assertFalse(db.execute("select name from sqlite_master where name='expired'").fetchall())

    @patch("classify.classify",return_value=["其他"])
    @patch("collector.fetch")
    def test_classify_only_after_confirmation(self,fetch,ai):
        self.app.key="fake"
        self.app.execute(dict(action="settings",section="sources",ids=[],manual=True))
        self.app.execute(dict(action="start"))
        fetch.assert_not_called()
        fetch.return_value={"https://a/1":("有效标题",w.c.day_now(),"pubDate"),
                            "https://a/2":("旧闻","2000-01-01","pubDate"),
                            "https://a/3":("未知",None,"")}
        data=self.app.execute(dict(action="fetch",ids=["cls"]))
        self.assertEqual(data["articles"][0]["category"],"")
        request=dict(action="ai",urls=["https://a/1"])
        with self.assertRaises(ValueError):
            self.app.execute(request)
        ai.assert_not_called()
        data=self.app.execute(dict(request,confirmed=True))
        self.assertEqual(ai.call_args.args[0],["有效标题"])
        self.assertEqual(data["articles"][0]["category"],"其他")
        self.app.execute(dict(action="state"))
        self.app.execute(dict(action="fetch",ids=["cls"]))
        ai.assert_called_once()
        self.assertEqual(self.app.config["startup"],[])
