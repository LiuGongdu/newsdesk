"""A 股新闻日读。只在用户点击时发出请求。"""
import json
import time
from pathlib import Path

import classify
import expiry
import library
import panels
import sys
import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from tkinter import messagebox, ttk

from collector import BASE, SOURCES, collect, connect, day_now

NAMES = {s["id"]: s["name"] for s in SOURCES}
ALL, HOME = "全部来源", "手动组合"


class Reader:
    def __init__(self, root, path=BASE / "news.sqlite3", manual=False):
        self.root = root
        self.path = path
        self.db = connect(path)
        self.sources = SOURCES
        self.settings_file = Path(path).with_name("settings.json")
        self.config = dict(startup=[],
                           categories=classify.DEFAULTS, model="", endpoint="",
                           folder=str(Path(path).resolve().parent.parent / "收藏" if Path(path) == expiry.DB
                                      else Path(path).resolve().parent / "收藏"))
        if self.settings_file.exists():
            self.config.update(json.loads(self.settings_file.read_text("utf8")))
        self.config["startup"] = self.config.get("manualIds", [])
        self.session_key = ""
        self.library_win = None
        self.timer = None
        self.worker = ThreadPoolExecutor(1)
        self.busy = False
        root.title("A 股新闻日读")
        root.geometry("1160x735")
        root.minsize(1040, 560)
        root.configure(bg="#f5f6f9")
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style()
        style.theme_use("clam")
        font = ("Microsoft YaHei UI", 10)
        style.configure(".", font=font, background="#f5f6f9", foreground="#172a40")
        style.configure("TButton", padding=(9, 6))
        style.configure("Main.TButton", background="#115a59", foreground="white")
        style.map("Main.TButton", background=[("active", "#14716d"), ("disabled", "#819290")])
        style.configure("Treeview", rowheight=33, fieldbackground="white", borderwidth=0)
        style.configure("Treeview.Heading", font=(*font, "bold"), padding=6)
        style.map("Treeview", background=[("selected", "#c7e5e2")], foreground=[("selected", "#163d42")])
        bar = ttk.Frame(root, padding=(20, 16))
        bar.pack(fill="x")
        ttk.Label(bar, text="A 股新闻日读", font=(font[0], 17, "bold")).pack(side="left")
        self.home = ttk.Button(bar, text="抓取手动组合", style="Main.TButton",
                               command=lambda: self.run(self.defaults(), ALL))
        self.home.pack(side="right", padx=12)
        ttk.Button(bar, text="来源与设置", command=lambda: panels.settings(self)).pack(side="right", padx=4)
        ttk.Button(bar, text="本地收藏", command=lambda: panels.favorites(self)).pack(side="right", padx=4)
        ttk.Button(bar, text="采集记录", command=self.log).pack(side="right", padx=4)
        filters = ttk.Frame(root, padding=(20, 0, 20, 12))
        filters.pack(fill="x")

        def combo(values, width):
            box = ttk.Combobox(filters, state="readonly", values=values, width=width, font=font)
            box.current(0)
            box.pack(side="left", padx=(0, 8))
            box.bind("<<ComboboxSelected>>", lambda _: self.show())
            return box

        self.mode = combo(["采集日", "发布日期"], 9)
        self.day = combo([day_now()], 13)
        self.scope = combo([ALL, HOME] + list(NAMES.values()), 24)
        self.category = combo(["全部分类"], 13)
        self.single = ttk.Button(filters, text="只抓所选来源", command=self.run_one)
        self.single.pack(side="left")

        self.count = ttk.Label(filters)
        self.count.pack(side="right", padx=10)
        body = ttk.Frame(root, padding=(20, 0))
        body.pack(fill="both", expand=True)
        self.table = ttk.Treeview(body, show="headings", columns=("date", "category", "source", "title"))
        for col, label, w in [("date", "发布日期", 120), ("category", "分类", 114), ("source", "来源", 207), ("title", "标题", 480)]:
            self.table.heading(col, text=label, anchor="w")
            self.table.column(col, width=w, stretch=col == "title", minwidth=90)
        scroll = ttk.Scrollbar(body, command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both", expand=True)
        self.table.tag_configure("stripe", background="#f1f6f7")
        self.table.bind("<Double-1>", self.open_article)
        self.table.bind("<Return>", self.open_article)
        self.table.bind("<<TreeviewSelect>>", self.describe)
        actions = ttk.Frame(root, padding=(20, 10, 20, 0))
        actions.pack(fill="x")
        self.save_button = ttk.Button(actions, text="收藏文字  Ctrl+S", command=self.bookmark)
        self.save_button.pack(side="left")
        root.bind("<Control-s>", self.bookmark)
        self.mark = ttk.Combobox(actions, width=15, state="readonly", font=font)
        self.mark.pack(side="left", padx=(20, 6))
        ttk.Button(actions, text="给选中项分类", command=self.tag).pack(side="left")
        self.ai = ttk.Button(actions, text="AI 初分", command=self.ai_run)
        self.ai.pack(side="right")
        ttk.Label(actions, text="仅处理当前列表未分类标题").pack(side="right", padx=10)
        self.info = ttk.Label(root, padding=(20, 6), wraplength=870)
        self.info.pack(fill="x")
        self.status = ttk.Label(root, padding=(20, 0, 20, 12), foreground="#12605e",
                                text="本地阅读  ·  选择单个来源后可单独抓取")
        self.status.pack(fill="x")
        self.day.set("全部日期")
        self.show()
        try:
            library.scan(self.db, self.config["folder"])
        except OSError as exc:
            self.status.configure(text=f"无法读取收藏目录 · {exc}")

    def defaults(self):
        return [s for s in self.sources if s["id"] in self.config["startup"]]

    def update_config(self, config):
        tmp = self.settings_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(config, manualIds=config["startup"], startup=[]), ensure_ascii=False, indent=2), "utf8")
        tmp.replace(self.settings_file)
        if self.library_win and self.library_win.winfo_exists():
            self.library_win.destroy()
        self.config = config
        self.show()

    def show(self):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        expiry.purge(self.db)
        due = expiry.next_due(self.db)
        if due:
            self.timer = self.root.after(max(1, int((due-time.time())*1000)+1), self.show)
        existing = [r[0] for r in self.db.execute("SELECT DISTINCT category FROM articles WHERE category!=''")]
        labels = ["未分类"] + list(dict.fromkeys(self.config["categories"] + existing))
        self.category.configure(values=["全部分类"] + labels)
        if self.category.get() not in labels:
            self.category.current(0)
        self.mark.configure(values=["未分类"] + self.config["categories"])
        if self.mark.get() not in self.config["categories"]:
            self.mark.current(0)
        observed = self.mode.current() == 0
        col = "s.day" if observed else "a.published"
        query = " FROM sightings s JOIN articles a USING(url)"
        days = {d for d, in self.db.execute("SELECT DISTINCT " + col + query) if d}
        days.add(day_now())
        choices = sorted(days, reverse=True) + ["全部日期"]
        if not observed:
            choices.append("未知")
        self.day.configure(values=choices)
        if self.day.get() not in choices:
            self.day.set(day_now())
        day, scope = self.day.get(), self.scope.get()
        filters, params = [], []
        if day == "未知":
            filters.append("a.published IS NULL")
        elif day != "全部日期":
            filters.append(col + "=?")
            params.append(day)
        if self.category.current() != 0:
            filters.append("a.category=?")
            params.append(self.category.get() if self.category.current() > 1 else "")
        if scope != ALL:
            ids = [s["id"] for s in SOURCES if (s["id"] in self.config["startup"] if scope == HOME else s["name"] == scope)]
            filters.append("s.source IN (" + ",".join("?" for _ in ids) + ")")
            params.extend(ids)
        where = " WHERE " + " AND ".join(filters) if filters else ""
        sql = ("SELECT a.url,a.title,a.published,a.basis,a.first_seen,a.category,group_concat(DISTINCT s.source)"
               + query + where + " GROUP BY a.url ORDER BY a.published DESC, min(s.rowid)")
        self.table.delete(*self.table.get_children())
        self.links = {}
        for i, (url, title, published, basis, first, category, keys) in enumerate(self.db.execute(sql, params)):
            label = "、".join(NAMES.get(k, k) for k in keys.split(","))
            date_label = (published or "未知") + (" 估" if basis.startswith("推算") else "")
            item = self.table.insert("", "end", values=(date_label, category or "未分类", label, title),
                                     tags=("stripe",) if i % 2 else ())
            self.links[item] = (url, title, category, f"{title}\n{label}  ·  首次采集 {first}  ·  日期依据 {basis or '未提供'}")
        self.count.configure(text=f"{len(self.links)} 条")
        self.info.configure(text="双击标题打开原文  ·  北京时间  ·  采集日表示当天抓到的条目，可能含往日新闻")
        self.home.configure(state="disabled" if self.busy or not self.defaults() else "normal")
        for button in (self.ai, self.save_button):
            button.configure(state="disabled" if self.busy else "normal")
        self.single.configure(state="disabled" if self.busy or scope in (HOME, ALL) else "normal")

    def describe(self, event):
        item = self.links.get(self.table.focus())
        if item:
            self.info.configure(text=item[3])

    def open_article(self, event):
        item = self.links.get(self.table.focus())
        if item:
            webbrowser.open(item[0])

    def run_one(self):
        self.run([s for s in SOURCES if s["name"] == self.scope.get()], self.scope.get())

    def run(self, sources, scope):
        if not sources:
            return

        def done(report):
            failed = [NAMES[k] for k, v in report.items() if v.startswith("失败")]
            msg = f"本次成功 {len(report)-len(failed)}/{len(report)}"
            if failed:
                msg += "  ·  失败 " + "、".join(failed)
            self.status.configure(text=msg + "  ·  详见采集记录")
            self.mode.current(0)
            self.day.set("全部日期")
            self.category.current(0)
            self.scope.set(scope)
        self.submit("正在抓取所选来源", done, collect, sources, self.path)

    def bookmark(self, event=None):
        item = self.links.get(self.table.focus())
        if not item:
            self.status.configure(text="请先选中一条新闻。")
            return
        folder = self.config["folder"]
        def done(path):
            library.scan(self.db, folder)
            self.status.configure(text=f"已收藏文字 · {path.name}，请在本地收藏中核对正文")
        self.submit("正在保存网页文字", done, library.snapshot, folder, item[1], item[0])

    def tag(self):
        ids = [(self.links[i][0],) for i in self.table.selection()]
        if not ids:
            self.status.configure(text="请先选中新闻，可按住 Ctrl 或 Shift 多选。")
            return
        label = self.mark.get() if self.mark.current() > 0 else ""
        with self.db:
            self.db.executemany("UPDATE articles SET category=? WHERE url=?", [(label, u) for u, in ids])
        self.show()
        self.status.configure(text=f"已更新 {len(ids)} 条分类")

    def ai_run(self):
        self.status.configure(text="请从网页版更新来源，自动执行分类。")

    def submit(self, text, done, function, *args):
        if self.busy:
            return
        self.busy = True
        for button in (self.home, self.single, self.save_button, self.ai):
            button.configure(state="disabled")
        self.status.configure(text=text + " …")
        job = self.worker.submit(function, *args)

        def finish():
            if not job.done():
                self.root.after(120, finish)
                return
            self.busy = False
            try:
                done(job.result())
            except Exception as exc:
                self.status.configure(text=f"操作失败 · {str(exc)[:110]}")
            self.show()
        self.root.after(120, finish)

    def log(self):
        rows = self.db.execute("SELECT day,source,status FROM checks ORDER BY day DESC,rowid DESC LIMIT 100")
        text = "\n\n".join(f"{d}  {NAMES.get(k,k)}\n{v}" for d,k,v in rows)
        win = tk.Toplevel(self.root)
        win.title("各来源每日最后一次采集 · 最近 100 项")
        box = tk.Text(win, wrap="word", padx=16, pady=16, font=("Microsoft YaHei UI", 10))
        box.pack(fill="both", expand=True)
        box.insert("1.0", text or "暂无记录")
        box.configure(state="disabled")

    def close(self):
        self.worker.shutdown(wait=False)
        self.db.close()
        self.root.destroy()


if __name__ == "__main__":
    from webdesk import main
    main()
