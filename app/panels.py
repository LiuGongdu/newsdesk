import os
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import classify
import library


def settings(ui):
    win = tk.Toplevel(ui.root)
    win.title("来源、分类与 API")
    win.transient(ui.root)
    win.grab_set()
    book = ttk.Notebook(win)
    book.pack(fill="both", expand=True, padx=16, pady=12)
    sources, categories, api = [ttk.Frame(book, padding=16) for _ in range(3)]
    for page, title in [(sources, "手动组合"), (categories, "分类与收藏"), (api, "API 设置")]:
        book.add(page, text=title)
    ttk.Label(sources, text="勾选后需手动点击抓取。未勾选的来源仍可单独抓取。").pack(anchor="w", pady=6)
    flags = {}
    for s in ui.sources:
        flag = flags[s["id"]] = tk.BooleanVar(value=s["id"] in ui.config["startup"])
        ttk.Checkbutton(sources, text=s["name"], variable=flag).pack(anchor="w", pady=2)
    ttk.Button(sources, text="全不选", command=lambda: [v.set(False) for v in flags.values()]).pack(anchor="w", pady=6)
    ttk.Label(categories, text="每行一个分类，用于筛选、手动标注和 AI 初分。已有标签保留到新闻过期。").pack(anchor="w")
    box = tk.Text(categories, width=48, height=12, font=("Microsoft YaHei UI", 10))
    box.pack(fill="x", pady=8)
    box.insert("1.0", "\n".join(ui.config["categories"]))
    folder = tk.StringVar(value=ui.config["folder"])
    ttk.Label(categories, text="浏览器 Ctrl+S 的收藏目录，仅识别第一层网页文件").pack(anchor="w")
    ttk.Entry(categories, textvariable=folder, state="readonly", width=62).pack(fill="x", pady=5)

    def browse():
        result = filedialog.askdirectory(parent=win, initialdir=folder.get(), mustexist=True)
        if result:
            folder.set(result)
    ttk.Button(categories, text="选择目录", command=browse).pack(anchor="w")
    fields = {}
    for key, label in [("endpoint", "Chat Completions 完整地址，例如 https://域名/v1/chat/completions"),
                       ("model", "模型名称"), ("key", "API 密钥，仅本次打开有效，也可通过 NEWSDESK_API_KEY 提供")]:
        ttk.Label(api, text=label).pack(anchor="w", pady=(12, 4))
        fields[key] = tk.StringVar(value=ui.session_key if key == "key" else ui.config[key])
        ttk.Entry(api, textvariable=fields[key], width=62, show="*" if key == "key" else "").pack(fill="x")
    ttk.Label(api, text="只在点击「AI 初分」并确认后发送当前列表的未分类标题。\n每批最多 25 条。保存设置不会联网。").pack(anchor="w", pady=20)

    def commit():
        labels = list(dict.fromkeys(v.strip() for v in box.get("1.0", "end").splitlines() if v.strip()))
        endpoint = fields["endpoint"].get().strip()
        try:
            if not labels or {"全部分类", "未分类"}.intersection(labels):
                raise ValueError("至少填写一个分类，不能使用「全部分类」和「未分类」。")
            if endpoint:
                classify.check_endpoint(endpoint)
            ui.update_config(dict(categories=labels, endpoint=endpoint, model=fields["model"].get().strip(),
                                  startup=[k for k, v in flags.items() if v.get()], folder=folder.get()))
        except (ValueError, OSError) as exc:
            messagebox.showerror("不能保存", str(exc), parent=win)
            return
        ui.session_key = fields["key"].get().strip()
        win.destroy()
    ttk.Button(win, text="保存设置", style="Main.TButton", command=commit).pack(pady=(0, 14))


def favorites(ui):
    if ui.library_win and ui.library_win.winfo_exists():
        ui.library_win.destroy()
    win = ui.library_win = tk.Toplevel(ui.root)
    win.title("本地收藏")
    win.geometry("940x540")
    win.transient(ui.root)
    folder = Path(ui.config["folder"])
    bar = ttk.Frame(win, padding=12)
    bar.pack(fill="x")
    ttk.Label(bar, text=str(folder), wraplength=390).pack(side="left")
    body = ttk.Frame(win, padding=(12, 0))
    body.pack(fill="both", expand=True)
    tree = ttk.Treeview(body, columns=("day", "title"), show="headings", selectmode="browse")
    tree.heading("day", text="文件日期", anchor="w")
    tree.column("day", width=120, stretch=False)
    tree.heading("title", text="标题 · 双击打开本地文件", anchor="w")
    scroll = ttk.Scrollbar(body, command=tree.yview)
    scroll.pack(side="right", fill="y")
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(fill="both", expand=True)
    note = ttk.Label(win, padding=12, wraplength=860)
    note.pack(fill="x")
    items = {}

    def refresh(event=None):
        if event and event.widget != win:
            return
        try:
            records = library.scan(ui.db, folder)
        except (OSError, ValueError) as exc:
            note.configure(text=str(exc))
            return
        previous = items.get(tree.focus())
        tree.delete(*tree.get_children())
        items.clear()
        note.configure(text=f"共 {len(records)} 条  ·  在浏览器按 Ctrl+S 保存到上方目录，返回此窗口自动识别")
        for record in records:
            path, title, url, stamp = record
            day = datetime.fromtimestamp(stamp/1e9).date().isoformat()
            item = tree.insert("", "end", values=(day, title))
            items[item] = record
            if record == previous:
                tree.focus(item)
                tree.selection_set(item)

    def describe(event):
        record = items.get(tree.focus())
        if record:
            note.configure(text=record[0] + "\n" + record[2])

    def action(delete=False):
        record = items.get(tree.focus())
        if not record:
            return
        path = record[0]
        try:
            if delete:
                if messagebox.askyesno("删除收藏", f"将此文件移入回收站？\n{path}\n同名网页资源目录会保留。", parent=win):
                    library.remove(ui.db, folder, path)
                    refresh()
            else:
                os.startfile(path)
        except (OSError, ValueError) as exc:
            messagebox.showerror("收藏操作失败", str(exc), parent=win)
    for text, cmd in [("删除收藏", lambda: action(True)), ("重新扫描", refresh), ("打开目录", lambda: os.startfile(folder))]:
        ttk.Button(bar, text=text, command=cmd).pack(side="right", padx=4)
    tree.bind("<Double-1>", lambda e: action())
    tree.bind("<Return>", lambda e: action())
    tree.bind("<<TreeviewSelect>>", describe)
    win.bind("<FocusIn>", refresh)
    refresh()
