"""只监听本机。普通新闻仅手动抓取，阅读、刷新和切换页面都不访问新闻源。"""
import json
import os
import secrets
import sys
import threading
import time
import webbrowser
from contextlib import closing
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import requests

import classify
import collector as c
import dedup
import expiry
import impact
import library
import local_key
import policy_store

ROOT = Path(__file__).resolve().parent
SOURCES = {s["id"]: s for s in c.SOURCES}
DEFAULT = []
PORT = 18736


class Desk:
    def __init__(self, path=expiry.DB, manual=False):
        self.path = Path(path)
        self.settings = self.path.with_name("settings.json")
        self.policy_path = self.path.with_name("policies.sqlite3")
        self.key = ""
        self.lock = threading.Lock()
        self.config = dict(categories=classify.DEFAULTS, startup=DEFAULT, manualIds=[], endpoint=classify.DEEPSEEK,
                           model=classify.MODEL, folder=str(self.path.parent.parent / "收藏"))
        if self.settings.exists():
            old = json.loads(self.settings.read_text("utf-8-sig"))
            self.config.update({k:old[k] for k in self.config if k in old})
            if old.get("version", 1) < 2:
                self.config["startup"] = DEFAULT
                endpoint = classify.normalize(old.get("endpoint", "")) or classify.DEEPSEEK
                self.config["endpoint"] = endpoint
                if endpoint == classify.DEEPSEEK:
                    self.config["model"] = classify.MODEL
        for name in ("startup", "manualIds"):
            self.config[name] = list(dict.fromkeys(k for k in self.config[name] if k in SOURCES))
        self.config.update(version=2, startup=[])
        self.persist()
        self.keyfile = self.path.with_name("local-key.bin")
        if self.keyfile.exists():
            try:
                self.key = local_key.read(self.keyfile,self.config["endpoint"])
            except (OSError, UnicodeError):
                self.key = ""
        self.sync = ""
        with closing(c.connect(self.path)):
            pass

    def persist(self):
        temp = self.settings.with_suffix(".new")
        temp.write_text(json.dumps(self.config, ensure_ascii=False, indent=2), "utf8")
        temp.replace(self.settings)

    @staticmethod
    def valid_ids(ids):
        if not isinstance(ids, list) or not all(isinstance(k, str) and k in SOURCES for k in ids):
            raise ValueError("来源无效，请刷新后重新选择")
        return list(dict.fromkeys(ids))

    def update(self, data):
        section = data["section"]
        if section == "manual":
            self.config["manualIds"] = self.valid_ids(data["ids"])
        elif section == "sources":
            self.config["startup"] = []  # Older clients cannot restore automatic fetch.
        elif section == "categories":
            labels = list(dict.fromkeys(v.strip() for v in data["categories"] if v.strip()))
            if not labels or len(labels)>50 or any(len(v)>24 or v in ("未分类","全部","全部分类") for v in labels):
                raise ValueError("请填写 1 至 50 个分类，最多 24 字，不能使用全部、全部分类或未分类。")
            self.config["categories"] = labels
        elif section == "api":
            endpoint = classify.normalize(data["endpoint"])
            classify.check_endpoint(endpoint)
            if not data["model"].strip():
                raise ValueError("请填写模型名")
            key = self.key if endpoint == self.config["endpoint"] else ""
            key = "" if data.get("clear") else data.get("key","").strip() or key
            if data.get("remember") and key:
                local_key.store(self.keyfile,endpoint,key)
            else:
                self.keyfile.unlink(missing_ok=True)
            self.key = key
            self.config.update(endpoint=endpoint,model=data["model"].strip())
        elif section == "folder":
            folder = Path(data["folder"].strip())
            if not folder.is_absolute() or str(folder).startswith("\\\\") or not folder.is_dir():
                raise ValueError("请填写已存在的本机目录完整路径。")
            self.config["folder"] = str(folder.resolve())
        else:
            raise ValueError("未知设置")
        self.persist()

    def state(self, db):
        expiry.purge(db)
        articles = []
        due = expiry.next_due(db) or 0
        for url, title, pub, basis, category, captured, market in db.execute(
                "SELECT url,title,published,basis,category,captured,market_impact FROM articles ORDER BY captured DESC,rowid"):
            if urlsplit(url).scheme not in ("http", "https"):
                continue
            articles.append(dict(url=url,title=title,pub=pub,basis=basis,category=category,
                                 market=market, expires=due*1000, seen={}))
        classified = tuple((a["category"],a["title"]) for a in articles if a["category"])
        groups = dedup.display_groups(classified)
        for a in articles:
            if a["category"]:
                a["story"] = groups[a["category"],a["title"]]
        byurl = {a["url"]:a for a in articles}
        for day, source, url in db.execute("SELECT day,source,url FROM sightings ORDER BY day DESC"):
            if url in byurl:
                byurl[url]["seen"].setdefault(source,[]).append(day)
        files, warning = [], ""
        try:
            for p,title,url,ns in library.scan(db,self.config["folder"]):
                files.append(dict(name=Path(p).name, title=title, url=url,
                                  day=datetime.fromtimestamp(ns/1e9,c.BEIJING).date().isoformat()))
        except OSError:
            warning = "收藏目录无法访问，请在设置中检查路径。"
        checks = db.execute("SELECT day,source,status FROM checks ORDER BY day DESC,rowid DESC LIMIT 500").fetchall()
        key = self.has_key()
        return dict(articles=articles, files=files, warning=warning, checks=checks,
                    config=self.config, manual=True, hasKey=bool(key), aiReady=self.ai_ready(), remembered=self.keyfile.exists() and bool(self.key), today=c.day_now(),
                    sync=self.sync,
                    preset=dict(endpoint=classify.DEEPSEEK,model=classify.MODEL),
                    sources=[{k:s[k] for k in ("id","name","site","publisher","section","main","group")}
                             for s in SOURCES.values()], defaults=DEFAULT)

    def has_key(self):
        return bool(self.key or os.getenv("DEEPSEEK_API_KEY" if self.config["endpoint"] == classify.DEEPSEEK else "NEWSDESK_API_KEY"))

    def ai_ready(self):
        return self.has_key() or urlsplit(self.config["endpoint"]).hostname in ("localhost","127.0.0.1","::1")

    def apply_labels(self, db, pending):
        if not pending:
            return "所选范围内已无待分类新闻"
        if not self.ai_ready():
            return f"{len(pending)} 条待分类，未设置密钥，未发送"
        try:
            cached, groups, send = dedup.plan(db, pending, self.config["categories"])
            labels = classify.classify(list(send.values()),self.config,self.key) if send else []
            answers = dict(zip(send, labels, strict=True))
            updates = []
            for url, title in pending:
                k = dedup.key(title)
                label = cached[k] if k in cached else answers[groups[k]]
                updates.append((label,url,title))
            expiry.purge(db)
            with db:
                cur=db.executemany("UPDATE articles SET category=? WHERE url=? AND title=? AND category=''",
                                   updates)
            return f"已分类 {cur.rowcount} 条 · 发送 {len(send)} 个标题 · 少发 {len(pending)-len(send)} 条"
        except requests.RequestException as exc:
            raise ValueError("AI 请求失败，请检查网络和接口设置后重试。") from exc
        except (ValueError,TypeError) as exc:
            raise ValueError(f"AI 分类失败 · {str(exc)[:130]}") from exc

    def fetch(self, ids):
        if not ids:
            return "请手动选择要抓取的来源。"
        report = c.collect([SOURCES[k] for k in dict.fromkeys(ids)], self.path)
        failed = [SOURCES[k]["name"] for k,v in report.items() if v.startswith("失败")]
        self.sync = f"已抓取 {len(report)-len(failed)}/{len(report)} 个来源" + (" · 失败："+"、".join(failed) if failed else "")
        return self.sync

    def execute(self, data):
        if data["action"] == "policies":
            return policy_store.query(self.policy_path, data)
        with self.lock, closing(c.connect(self.path)) as db:
            action = data["action"]
            text = ""
            folder = Path(self.config["folder"])
            if action == "start":
                pass
            elif action == "settings":
                self.update(data)
                text = "已保存设置"
            elif action == "fetch":
                ids = self.valid_ids(data.get("ids",[]))
                if data.get("saveSelection"):
                    if not ids:
                        raise ValueError("请至少选择一个来源")
                    self.update({"section":"manual","ids":ids})
                text = self.fetch(ids)
            elif action == "tag":
                label = data["label"]
                if label and label not in self.config["categories"]:
                    raise ValueError("分类已更改，请刷新页面。")
                with db:
                    db.executemany("UPDATE articles SET category=? WHERE url=?",[(label,u) for u in data["urls"]])
                text = "已更新分类"
            elif action in ("ai","impact"):
                urls = data.get("urls")
                if (data.get("confirmed") is not True or not isinstance(urls, list) or not urls
                        or not all(isinstance(u, str) for u in urls)
                        or set(data) - {"action", "token", "tab", "urls", "confirmed"}):
                    raise ValueError("请确认待分类的新闻范围。")
                expiry.purge(db)
                sql = "SELECT url,title FROM articles"
                if action == "ai":
                    sql += " WHERE category=''"
                available = dict(db.execute(sql))
                pending = [(u, available[u]) for u in dict.fromkeys(urls) if u in available]
                if action == "ai":
                    text = self.apply_labels(db, pending)
                elif not self.ai_ready():
                    raise ValueError("请先配置 AI 接口")
                else:
                    text = impact.screen(db, pending, self.config, self.key)
            elif action == "save":
                url = data["url"]
                row = db.execute("SELECT title FROM articles WHERE url=?", (url,)).fetchone()
                if not row or urlsplit(url).scheme not in ("https","http"):
                    raise ValueError("该新闻已过期")
                library.snapshot(folder,row[0],url)
                text = "已保存文字版，请在本地收藏中核对正文。"
            elif action in ("open","delete"):
                records = library.scan(db,folder)
                match = next((Path(p) for p,_,_,_ in records if Path(p).name == data["name"]),None)
                if match is None or match.is_symlink() or match.resolve().parent != folder.resolve():
                    raise ValueError("找不到收藏文件，请重新扫描。")
                if action=="open":
                    os.startfile(match)
                else:
                    library.remove(db,folder,match)
                    text="已移入回收站"
            elif action == "folder":
                if not folder.is_dir():
                    raise ValueError("请检查收藏目录")
                os.startfile(folder)
            elif action != "state":
                raise ValueError("未知操作")
            return dict(self.state(db), message=text)


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def valid(self):
        return self.headers.get("Host")==self.server.host

    def send(self, payload, mime="application/json", status=200):
        if isinstance(payload,dict):
            payload=json.dumps(payload,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Content-Length",str(len(payload)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if not self.valid():
            return self.send_error(403)
        if self.path.startswith("/policy-file/") and self.path[13:].isdigit():
            result = policy_store.attachment(self.server.desk.policy_path, int(self.path[13:]))
            if not result:
                return self.send_error(404)
            content, ext = result
            self.send_response(200)
            self.send_header("Content-Type","application/octet-stream")
            self.send_header("Content-Disposition",f'attachment; filename="policy-{self.path[13:]}{ext}"')
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Length",str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return
        if self.path=="/health":
            return self.send({"newsdesk":2})
        if self.path=="/":
            page=(ROOT/"index.html").read_text("utf8").replace("__TOKEN__",self.server.token)
            return self.send(page.encode(),"text/html")
        mime={"/desk.css":"text/css", "/desk.js":"application/javascript", "/logo.svg":"image/svg+xml"}.get(self.path)
        if mime:
            return self.send((ROOT/self.path[1:]).read_bytes(),mime)
        self.send_error(404)

    def do_POST(self):
        if not self.valid() or self.headers.get("Origin")!="http://"+self.server.host or self.path!="/api":
            return self.send_error(403)
        try:
            n = int(self.headers["Content-Length"])
            if not 0<n<4_000_000:
                return self.send_error(413)
            data=json.loads(self.rfile.read(n))
            if not secrets.compare_digest(data["token"], self.server.token):
                return self.send_error(403)
            self.server.track(data["tab"],data["action"]=="bye")
            if data["action"]=="bye":
                return self.send({})
            result=self.server.desk.execute(data)
        except requests.RequestException:
            return self.send({"error":"网络请求失败，请检查网络和接口地址，稍后重试。"},status=502)
        except (ValueError,KeyError,TypeError) as exc:
            return self.send({"error":str(exc)[:220]},status=400)
        except Exception as exc:
            return self.send({"error":f"操作失败 · {type(exc).__name__} · {str(exc)[:160]}"},status=500)
        self.send(result)


class Server(ThreadingHTTPServer):
    daemon_threads=False
    def __init__(self,port):
        super().__init__(("127.0.0.1",port),Handler)
        self.host=f"127.0.0.1:{self.server_port}"
        self.token=secrets.token_urlsafe(32)
        self.tabs=set()
        self.guard=threading.Lock()
        self.timer=None

    def track(self,tab,leaving):
        with self.guard:
            if self.timer:
                self.timer.cancel()
            if leaving:
                self.tabs.discard(tab)
            else:
                self.tabs.add(tab)
            if not self.tabs:
                self.timer=threading.Timer(6,self.shutdown)
                self.timer.daemon=True
                self.timer.start()


def main():
    url=f"http://127.0.0.1:{PORT}/"
    try:
        server=Server(PORT)
    except OSError:
        with requests.Session() as client:
            client.trust_env=False
            if client.get(url+"health",timeout=2).json().get("newsdesk")!=2:
                raise
        webbrowser.open(url)
        return
    with server:
        server.desk=Desk(manual="--manual" in sys.argv)
        print("新闻日读  "+url+"  ·  关闭最后一个阅读页后自动退出",flush=True)
        webbrowser.open(url)
        server.serve_forever()


if __name__=="__main__":
    main()
