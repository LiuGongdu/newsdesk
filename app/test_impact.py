import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import webdesk as w


class ImpactTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/"app"/"news.sqlite3"
        self.path.parent.mkdir()
        self.app = w.Desk(self.path,manual=True)
        self.app.key = "demo"
        self.urls = ["https://example.org/"+str(i) for i in range(3)]
        day = w.c.day_now()
        with closing(w.c.connect(self.path)) as db, db:
            w.c.save(db,"cls",{u:(t,day,"列表") for u,t in zip(self.urls,["央行降准","会议预告","央行降准"])},day)
            db.execute("UPDATE articles SET category='政策'")
        self.req = dict(action="impact",confirmed=True,urls=self.urls)

    @patch("classify.requests.post")
    def test_explicit_titles_only(self, post):
        self.app.execute(dict(action="start"))
        with self.assertRaises(ValueError):
            self.app.execute(dict(self.req,confirmed=False))
        post.assert_not_called()
        post.return_value.status_code=200
        post.return_value.json.return_value={"choices":[{"message":{"content":'{"labels":["入选","排除"]}'}}]}
        result=self.app.execute(self.req)
        messages=post.call_args.kwargs["json"]["messages"]
        self.assertEqual(json.loads(messages[1]["content"]),["央行降准","会议预告"])
        self.assertNotIn("example.org",str(messages))
        self.assertTrue(all(a["category"]=="政策" for a in result["articles"]))
        self.assertEqual(sum(a["market"] for a in result["articles"]),2)
        with closing(w.c.connect(self.path)) as db, db:
            db.execute("UPDATE articles SET title='新标题' WHERE url=?",(self.urls[0],))
        state=w.Desk(self.path,manual=True).execute(dict(action="state"))
        self.assertEqual({a["url"]:a["market"] for a in state["articles"]},dict(zip(self.urls,[None,0,1])))

    @patch("classify.requests.post")
    def test_bad_result_preserves_previous(self,post):
        with closing(w.c.connect(self.path)) as db, db:
            db.execute("UPDATE articles SET market_impact=1")
        post.return_value.status_code=200
        post.return_value.json.return_value={"choices":[{"message":{"content":'{"labels":["其他"]}'}}]}
        with self.assertRaises(ValueError):
            self.app.execute(self.req)
        self.assertTrue(all(a["market"]==1 for a in self.app.execute(dict(action="state"))["articles"]))
