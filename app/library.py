"""收藏文件是原件，独立索引可重建。只扫描指定目录第一层。"""
import html
import os
import re
import uuid
from email.parser import BytesHeaderParser
from pathlib import Path
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup
from send2trash import send2trash

from normalize import canonicalize_url, clean_text

EXT = {".html", ".htm", ".mhtml", ".mht"}


def metadata(path):
    with path.open("rb") as stream:
        head = stream.read(256 * 1024)
    if path.suffix.lower() in (".mhtml", ".mht"):
        msg = BytesHeaderParser().parsebytes(head)
        title = str(msg.get("Subject", ""))
        url = msg.get("Snapshot-Content-Location") or msg.get("Content-Location")
    else:
        soup = BeautifulSoup(head, "lxml")
        title = soup.title.get_text() if soup.title else ""
        tag = soup.select_one('link[rel="canonical"],meta[property="og:url"]')
        match = re.search(rb"saved from url=\(\d+\)(https?://[^\s]+?)\s*-->", head, re.I)
        url = match[1].decode("utf-8", "replace") if match else ""
        if not url and tag:
            url = tag.get("href") or tag.get("content")
    url = clean_text(url)
    if urlsplit(url).scheme in ("http", "https") and urlsplit(url).hostname:
        url = canonicalize_url(url)
    else:
        url = ""
    return clean_text(title) or path.stem, url


def scan(db, folder):
    folder = Path(folder)
    folder.mkdir(exist_ok=True)
    db.execute("""CREATE TABLE IF NOT EXISTS favorites(
        path TEXT PRIMARY KEY, title TEXT, url TEXT, stamp INTEGER, size INTEGER)""")
    known = {p: (stamp, size) for p, stamp, size in db.execute("SELECT path, stamp, size FROM favorites")}
    seen = set()
    with db:
        for path in folder.iterdir():
            if path.suffix.lower() not in EXT or path.is_symlink() or not path.is_file():
                continue
            key = str(path)
            seen.add(key)
            try:
                stat = path.stat()
                if not stat.st_size or known.get(key) == (stat.st_mtime_ns, stat.st_size):
                    continue
                title, url = metadata(path)
            except OSError:
                continue
            except (ValueError, UnicodeError, LookupError):
                title, url = path.stem, ""
            db.execute("INSERT OR REPLACE INTO favorites VALUES(?,?,?,?,?)",
                       (key, title, url, stat.st_mtime_ns, stat.st_size))
        db.executemany("DELETE FROM favorites WHERE path=?", ((key,) for key in known.keys()-seen))
    return db.execute("SELECT path,title,url,stamp FROM favorites ORDER BY stamp DESC").fetchall()


def remove(db, folder, path):
    path = Path(path)
    if (path.is_symlink() or path.resolve().parent != Path(folder).resolve()
            or path.suffix.lower() not in EXT or not path.is_file()
            or not db.execute("SELECT 1 FROM favorites WHERE path=?", (str(path),)).fetchone()):
        raise ValueError("该文件不在当前收藏目录，请重新扫描。")
    send2trash(str(path))
    with db:
        db.execute("DELETE FROM favorites WHERE path=?", (str(path),))


def snapshot(folder, title, url):
    response = requests.get(url, timeout=(7, 14))
    response.raise_for_status()
    soup = BeautifulSoup(response.content, "lxml")
    for item in soup.select("script,style,nav,footer,header,aside,noscript,form"):
        item.decompose()
    main = soup.select_one("article,.article-content,#UCAP-CONTENT,.article_content,.art_content,main") or soup
    paragraphs = [clean_text(p.get_text(" ", strip=True)) for p in main.select("p")]
    if sum(map(len, paragraphs)) < 100:
        raise ValueError("没有提取到足够的正文。请在浏览器按 Ctrl+S 保存到收藏目录。")
    safe = html.escape
    body = "".join("<p>" + safe(p) + "</p>" for p in paragraphs if p)
    document = (f'<!doctype html><meta charset="utf-8"><title>{safe(title)}</title>'
                f'<link rel="canonical" href="{safe(url)}">'
                '<style>body{max-width:42em;margin:5% auto;padding:1em;font:19px/1.9 sans-serif}</style>'
                f'<h1>{safe(title)}</h1><a href="{safe(url)}">在线原文</a> · 文字摘存{body}')
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title)[:65].strip()
    token = uuid.uuid4().hex[:10]
    folder = Path(folder)
    folder.mkdir(exist_ok=True)
    path = folder / f"{name} {token}.html"
    tmp = folder / f"{token}.part"
    tmp.write_text(document, encoding="utf8")
    os.replace(tmp, path)
    return path
