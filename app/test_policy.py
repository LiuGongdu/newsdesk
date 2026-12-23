import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import policy_store as p
import policy_sync as sync

URL = "https://www.gov.cn/zhengce/zhengceku/202612/content_123456.htm"
ITEM = dict(title="关于印发人形机器人标准体系建设指南的通知", channel="部门文件",
            agency="工业和信息化部", published="2026-12-22", url=URL, number="文号1", topic="工业")
HTML = """<td>成文日期：</td><td>2026年12月1日</td><div id="UCAP-CONTENT"><p>人形机器人标准体系建设指南</p>
<p>各省、自治区、直辖市交通运输、文化和旅游主管部门：</p>
<p>本通知自2027年1月1日起施行。</p><script>private</script>
<a href="./doc.pdf">附件</a><a href="https://example.org/a.pdf">第三方</a></div>""".encode()


class PolicyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "policies.sqlite3"
        self.db = p.connect(self.path)
        self.addCleanup(self.db.close)
        deny = patch("requests.Session.request", side_effect=AssertionError("network"))
        deny.start()
        self.addCleanup(deny.stop)

    def add(self, html=HTML):
        with patch.object(p, "download", return_value=html):
            return p.ingest(self.db, None, ITEM)

    def test_versions_filters_and_attachments(self):
        self.assertEqual(self.add(), 1)
        self.assertEqual(self.add(), 0)
        self.assertEqual(self.add(HTML.replace(b"2027", b"2028")), 1)
        self.assertEqual(p.query(self.path, {"q": "2027"})["total"], 0)
        self.assertEqual(p.query(self.path, {"until":"2026-12-21"})["total"], 0)
        self.assertEqual(p.query(self.path, {"tag":"交通物流"})["total"], 0)
        result = p.query(self.path, {"tag":"机器人", "agency":ITEM["agency"], "q":"2028"})
        self.assertEqual(result["total"], 1)
        r = p.query(self.path, {"doc":result["items"][0]["id"]})
        self.assertEqual(r["validity"],["本通知自2028年1月1日起施行。"])
        self.assertEqual(r["category"], "标准与监管")
        self.assertEqual(len(r["versions"]), 2)
        self.assertEqual(len(r["files"]), 1)
        self.assertNotIn("private", r["body"])
        with patch.object(p, "download", return_value=b"%PDF-1.4"):
            p.attachments(self.db, None, [])
        self.assertEqual(p.attachment(self.path, r["files"][0]["fid"]), (b"%PDF-1.4",".pdf"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM blobs").fetchone()[0], 1)
        self.assertEqual(self.add(), 1)
        self.assertEqual(p.query(self.path, {})["total"], 1)

    def test_sources(self):
        x = dict(title=ITEM["title"], url=URL, pubtimeStr="2026.12.23")
        feed = {"searchVO":{"catMap":{k:{"listVO":[x]} for k in ("gongwen","bumenfile","otherfile")}}}
        with patch.object(p, "download", return_value=json.dumps(feed)):
            self.assertEqual({r["channel"] for r in p.listing(None)}, set(p.CHANNELS.values()))
        for u in ("file:///a.pdf","https://www.gov.cn.example.org/a","https://127.0.0.1/a", "https://a@www.gov.cn/a"):
            with self.assertRaises(ValueError):
                p.official(u,True)
        with self.assertRaises(ValueError):
            self.add(b"<html>error</html>")

    def test_gateway_paused(self):
        self.add()
        errors = []
        with patch.object(sync, "bridge", return_value={"configured":True,"paused":True}) as api:
            self.assertEqual(sync.classify(self.db,errors),0)
            api.assert_called_once_with("bridge_status")
        self.assertTrue(errors)
        self.assertEqual(p.query(self.path,{})["pending"],1)

    def test_verified_api_only(self):
        self.add()
        job = "f"*24
        folder = self.root/"state"/"jobs"/job
        folder.mkdir(parents=True)
        fact = {"field": sync.FIELDS[2], "value": "机器人", "quote":"虚假引文"}
        def gateway(tool, **args):
            if tool == "bridge_status":
                return {"configured":True,"paused":False}
            if tool == "extract_public":
                name = args["files"][0]
                text = (self.root/name).read_text("utf8")
                self.assertNotIn("private",text)
                self.assertNotIn(URL,text)
                (folder/"results.jsonl").write_text(json.dumps(dict(file=name, facts=[fact])), "utf8")
                return {"job":job}
            return {"state":"review"}
        with patch.object(sync, "bridge", gateway), patch.object(sync,"BRIDGE",self.root), patch.object(p,"ROOT",self.root):
            self.assertEqual(sync.classify(self.db,[]),0)
            self.assertEqual(p.query(self.path,{})["pending"],1)
            fact["quote"] = "人形机器人"
            self.assertEqual(sync.classify(self.db,[]),1)
            self.assertEqual(sync.classify(self.db,[]),0)
            self.assertEqual(p.query(self.path,{"doc":1})["evidence"],[fact])

    def test_sync_failure_keeps_prior_documents(self):
        self.add()
        with patch.object(p, "listing", side_effect=ValueError()), patch.object(p, "attachments"), \
                patch.object(sync,"bridge",return_value={"configured":False}):
            self.assertTrue(sync.collect(self.path)["errors"])
        self.assertEqual(p.query(self.path,{})["total"],1)
        self.assertFalse((self.root/"news.sqlite3").exists())


    def test_catch_up_until_overlap_per_channel(self):
        self.add()
        new = dict(ITEM, url=URL+"2")
        errors = []
        with patch.object(p, "listing", side_effect=[[new], [ITEM]]) as listing:
            items = p.recent(self.db, None, errors)
        self.assertEqual(len(items), 2)
        self.assertEqual(listing.call_count, 2)
        self.assertFalse(errors)
