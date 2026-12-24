import json, secrets, threading, webbrowser, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import build_opener, ProxyHandler
from archive import Library

ROOT=Path(__file__).resolve().parent
PORT=18736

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
        if self.path=="/health":
            return self.send({"newsdesk":3})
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
            if not 0<n<32_000_000:
                return self.send_error(413)
            data=json.loads(self.rfile.read(n))
            if not secrets.compare_digest(data["token"], self.server.token):
                return self.send_error(403)
            self.server.track(data["tab"],data["action"]=="bye")
            if data["action"]=="bye":
                return self.send({})
            result=self.server.desk.execute(data)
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
        with build_opener(ProxyHandler({})).open(url+"health",timeout=2) as reply:
            if json.load(reply).get("newsdesk")!=3:
                raise RuntimeError("本地端口被占用")
        webbrowser.open(url)
        return
    with server:
        server.desk=Library(ROOT.parent)
        webbrowser.open(url)
        print("NewsDesk  "+url+"  ·  关闭最后一个页面后自动退出",flush=True)
        server.serve_forever()

if __name__=="__main__":
    main()
