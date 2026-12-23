"""按需采集公开新闻列表。无调度器，不逐篇访问详情。"""
import json
import re
import sqlite3
import time
import expiry
import publishers
from functools import lru_cache
from threading import local
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from dateutil.parser import parse
from lxml import etree

from normalize import canonicalize_url, clean_text

BASE = Path(__file__).resolve().parent
BEIJING = ZoneInfo("Asia/Shanghai")
SOURCES = json.loads((BASE / "sources.json").read_text("utf-8-sig"))
if len({s["id"] for s in SOURCES}) != len(SOURCES):
    raise ValueError("信源 id 重复")


def day_now():
    return datetime.now(BEIJING).date().isoformat()


def day_of(value, zone="Asia/Shanghai"):
    if not value:
        return None
    try:
        if isinstance(value, int):
            dt = datetime.fromtimestamp(value, BEIJING)
        else:
            if not re.search(r"\b\d{4}", value):
                return None
            # 避免 dateutil 将缺少月、日的值用当前日期补齐。
            dt = parse(value, default=datetime(2000, 1, 1))
            if dt.date() != parse(value, default=datetime(2001, 2, 2)).date():
                return None
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=ZoneInfo(zone))
        return dt.astimezone(BEIJING).date().isoformat()
    except (ValueError, OverflowError, OSError):
        return None


# 改编自哨塔的 adapters/feed.py，保留命名空间兼容和发布日期字段来源。
def feed(data):
    root = etree.fromstring(data, parser=etree.XMLParser(no_network=True, resolve_entities=False))
    if etree.QName(root).localname not in ("rss", "feed", "RDF"):
        raise ValueError("响应不是 RSS 或 Atom")
    for entry in root.xpath("//*[local-name()='item' or local-name()='entry']"):
        def field(name):
            nodes = entry.xpath("./*[local-name()=$name]", name=name)
            return clean_text(" ".join(nodes[0].itertext())) if nodes else ""
        alt = entry.xpath("./*[local-name()='link' and (not(@rel) or @rel='alternate')]/@href")
        url = alt[0] if alt else field("link")
        if not url and field("guid").startswith(("https://", "http://")):
            url = field("guid")
        for key in ("pubDate", "published", "date"):
            raw = field(key)
            if raw:
                break
        yield field("title"), url, raw, key if raw else ""


def page_day(label, stamp):
    """第一财经相对时间按响应日期推算。跨午夜且无法定日时留空。"""
    if not stamp or not label:
        return None
    label = label.strip().replace("/", "-")
    if re.fullmatch(r"\d\d:\d\d", label) and label <= stamp.strftime("%H:%M"):
        return stamp.date().isoformat()
    today = stamp.date()
    if label.startswith("昨天"):
        return (today - timedelta(days=1)).isoformat()
    match = re.match(r"(\d+)(分钟|小时)前", label)
    if match:
        step = timedelta(minutes=1 if match[2] == "分钟" else 60)
        latest = stamp - int(match[1]) * step
        if latest.date() == (latest - step).date():
            return latest.date().isoformat()
    if re.match(r"^\d\d-\d\d(?:\s|$)", label):
        for year in (today.year, today.year - 1):
            try:
                result = datetime.strptime(f"{year}-{label[:5]}", "%Y-%m-%d").date()
            except ValueError:
                continue
            if 0 <= (today - result).days <= 180:
                return result.isoformat()
    return None


def rows(kind, data, stamp=None, channel=None):
    if kind == "rss":
        yield from feed(data)
        return
    if kind == "gov_news":
        # RSSHub gov/cn/news/yw 路由使用的原站列表。
        for row in json.loads(data):
            yield row["TITLE"], row["URL"], row["DOCRELPUBTIME"], "DOCRELPUBTIME"
        return
    page = BeautifulSoup(data.decode("utf-8-sig"), "lxml")
    if kind == "cls":
        state = json.loads(page.select_one("#__NEXT_DATA__").string)
        blocks = state["props"]["pageProps"]["assembleData"]
        items = (state["props"]["pageProps"]["hotArticleData"] if channel == "hotArticleData"
                 else blocks[channel] if channel else blocks["top_article"] + blocks["depth_list"])
        for row in items:
            if row.get("id") and not row.get("is_ad"):
                yield row["title"], f"/detail/{row['id']}", row.get("ctime"), "ctime"
    elif kind == "yicai":
        dates = {}
        for script in page.select("script"):
            text = script.string or ""
            for part in re.finditer(r"var\s+(?:breakNews|latestList)\s*=\s*", text):
                for row in json.JSONDecoder().raw_decode(text, part.end())[0]:
                    if channel:
                        if ("latestList" in part[0] and row.get("ChannelName") == channel
                                and str(row.get("url")).startswith("/news/")):
                            raw = row.get("EntityPublishDate")
                            yield (row["NewsTitle"], row["url"], raw or page_day(row.get("pubDate"), stamp),
                                   "EntityPublishDate" if raw else "推算 · 首页时间与响应日期")
                        continue
                    if row.get("EntityPublishDate"):
                        dates[row.get("url")] = row["EntityPublishDate"]
        if channel:
            return
        for a in page.find_all("a", href=re.compile(r"^/news/\d+\.html$")):
            heading = a.select_one("h2,h3") or a
            title = heading.get_text(" ", strip=True) or a.get("title")
            raw = dates.get(a["href"])
            if raw:
                yield title, a["href"], raw, "EntityPublishDate"
            else:
                badge = a.select_one(".rightspan span:last-child")
                label = badge.get_text(strip=True) if badge else ""
                yield title, a["href"], page_day(label, stamp), "推算 · 首页时间与响应日期"
    elif kind == "gov":
        for a in page.find_all("a", href=re.compile(r"/(?:yaowen|zhengce)/.*content_\d+\.htm")):
            yield a.get_text(" ", strip=True), a["href"], None, ""
    elif kind == "stats":
        for a in page.find_all("a", href=re.compile(r"/t\d{8}_\d+\.html")):
            date = re.search(r"20\d{2}-\d\d-\d\d", a.parent.get_text())
            yield a.get("title") or a.get_text(strip=True), a["href"], date[0] if date else None, "列表日期"
    else:
        raise ValueError(f"未知解析器 {kind}")


def extract(source, data, stamp=None):
    if source["kind"] in publishers.KINDS:
        items = publishers.page_rows(source, data, stamp, page_day)
    else:
        items = rows(source["kind"], data, stamp, source.get("channel"))
    return normalize_items(source, items)


def normalize_items(source, items):
    result = {}
    for title, link, raw, field in items:
        title = clean_text(title)
        if not title or not link:
            continue
        url = canonicalize_url(link, source["url"])
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.hostname:
            continue
        day = day_of(raw, source.get("timezone", "Asia/Shanghai"))
        if url not in result or (day and not result[url][1]):
            result[url] = (title, day, field if day else "")
    if not result and source["kind"] != "mi4" and not (source["kind"] == "yicai" and source.get("channel")):
        raise ValueError("无有效条目，请检查源或页面结构")
    return result


_context = local()


def request(url):
    for attempt in range(2):
        try:
            response = requests.get(url, timeout=(7, 12), headers={"User-Agent": "DailyNewsReader/1.0"})
            break
        except requests.ConnectionError as exc:
            if attempt or "ConnectionResetError" not in str(exc):
                raise
            time.sleep(0.4)
    response.raise_for_status()
    return response


def fetch(source):
    get = getattr(_context, "get", request)
    kind = source["kind"]
    if kind == "mi4":
        return normalize_items(source, publishers.mi4(source, get))
    if kind == "energy":
        return normalize_items(source, publishers.energy(source, get))
    if kind == "cbimc":
        return normalize_items(source, publishers.insurance(source))
    response = get(source["url"])
    stamp = None
    if response.headers.get("Date"):
        try:
            stamp = parse(response.headers["Date"]).astimezone(BEIJING)
        except ValueError:
            pass
    return extract(source, response.content, stamp)


def connect(path=BASE / "news.sqlite3"):
    db = sqlite3.connect(path, timeout=12)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS articles(
          url TEXT PRIMARY KEY, title TEXT, published TEXT, basis TEXT, first_seen TEXT);
        CREATE TABLE IF NOT EXISTS sightings(
          day TEXT, source TEXT, url TEXT, PRIMARY KEY(day,source,url));
        CREATE TABLE IF NOT EXISTS checks(
          day TEXT, source TEXT, status TEXT, PRIMARY KEY(day,source));
    """)
    expiry.prepare(db, path)
    return db


def save(db, source, items, day, captured=None):
    captured = time.time() if captured is None else captured
    expiry.purge(db, day)
    valid = expiry.window(day)
    kept = {url: row for url, row in items.items() if row[1] in valid}
    unknown = sum(not row[1] for row in items.values())
    status = (f"保留 {len(kept)}/{len(items)} 条  ·  日期未知 {unknown} 条"
              f"  ·  范围外 {len(items)-len(kept)-unknown} 条")
    estimates = sum(row[2].startswith("推算") for row in kept.values())
    if estimates:
        status += f"  ·  {estimates} 条日期为推算"
    with db:
        for url, (title, published, basis) in kept.items():
            db.execute("""INSERT INTO articles(url,title,published,basis,first_seen,captured)
                VALUES(?,?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET
                title=excluded.title, published=coalesce(excluded.published,articles.published),
                basis=CASE WHEN excluded.published IS NULL THEN articles.basis ELSE excluded.basis END
                WHERE excluded.basis NOT LIKE '推算%' OR articles.published IS NULL""",
                (url, title, published, basis, day, captured))
            db.execute("INSERT OR IGNORE INTO sightings VALUES(?,?,?)", (day, source, url))
        db.execute("INSERT OR REPLACE INTO checks VALUES(?,?,?)", (day, source, status))
    return status


def fetch_site(sources):
    # 同站串行，多站并行。复用第一财经、财联社等同一轮的首页响应。
    _context.get = lru_cache(maxsize=2)(request)
    results = {}
    try:
        for source in sources:
            try:
                results[source["id"]] = fetch(source)
            except Exception as exc:
                results[source["id"]] = exc
    finally:
        del _context.get
    return results


def collect(sources, path=BASE / "news.sqlite3"):
    db = connect(path)
    report = {}
    try:
        targets = {s["id"]:s for s in sources}
        # 官网首页没有完整日期。只对首页命中的链接使用官方列表日期。
        requests_by_id = dict(targets)
        if "gov" in targets:
            requests_by_id.setdefault("gov_news", next(s for s in SOURCES if s["id"]=="gov_news"))
        with ThreadPoolExecutor(max_workers=4) as pool:
            groups = {}
            for item in requests_by_id.values():
                groups.setdefault(item.get("site", item["id"]), []).append(item)
            jobs = {}
            for group in groups.values():
                job = pool.submit(fetch_site, group)
                jobs.update({s["id"]:job for s in group})
            for key in targets:
                try:
                    items = jobs[key].result()[key]
                    if isinstance(items, Exception):
                        raise items
                    if key == "gov":
                        known = dict(db.execute("SELECT url,published FROM articles WHERE basis='DOCRELPUBTIME'"))
                        dates = jobs["gov_news"].result()["gov_news"]
                        if isinstance(dates, dict):
                            known.update({url:row[1] for url,row in dates.items() if row[1]})
                        items = {url: (title, known[url], "DOCRELPUBTIME") if not pub and url in known
                                 else (title,pub,basis) for url,(title,pub,basis) in items.items()}
                except Exception as exc:
                    report[key] = f"失败 · {exc}"
                    with db:
                        db.execute("INSERT OR REPLACE INTO checks VALUES(?,?,?)", (day_now(), key, report[key]))
                else:
                    report[key] = save(db, key, items, day_now())
        expiry.purge(db)
    finally:
        db.close()
    return report
