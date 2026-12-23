"""媒体原站的公开栏目。仅解析列表，不请求正文。"""
import json
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup
import expiry
from normalize import clean_text

KINDS = {"next", "dated", "stcn", "jiemian", "mi4", "energy", "cbimc"}
DATE = re.compile(r"(?<!\d)(20\d\d)[-/]?(\d\d)[-/]?(\d\d)(?!\d)")


def unpack(obj, field):
    if isinstance(obj, list):
        for item in obj:
            yield from unpack(item, field)
    elif isinstance(obj, dict):
        if field in obj:
            yield obj
        else:
            for item in obj.values():
                yield from unpack(item, field)


def html(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError:
        text = data.decode("gb18030" if b"gb" in data[:1500].lower() else "utf8", "replace")
    return BeautifulSoup(text, "lxml")


def headline(a):
    return clean_text(a.get("title") or a.get_text(" ", strip=True))


# 排除栏目页旁的全站热榜、推荐区及滚动横幅。
COLUMN_LISTS = {
    "people": ".hdNews, .ej_list_box",
    "zqrb": ".nrleft",
    "jjckb": ".box_left, .content-list, #content-list, .ywlistBox",
    "fn": ".news-list",
    "cnfin": ".ui-zxlist-item",
    "nbd": ".m-columnnews-list, .g-newslist, .container-left",
    "jw": "#news_list",
    "sfccn": ".data_list, #data_list",
    "stdaily": ".content_left_list, .f_lieb_list",
    "cpnn": ".cpnnlist_l",
}


def dated(page, source, stamp, relative):
    # 只采用本站文章路径里的日期，不从标题或查询参数猜日期。
    base = source["url"]
    host = urlsplit(base).hostname
    suffix = ".".join(host.split(".")[-(3 if host.endswith(".com.cn") else 2):])
    selector = COLUMN_LISTS.get(source["site"]) if not source["main"] else None
    anchors = page.select(f":is({selector}) a[href]") if selector else page.select("a[href]")
    for a in anchors:
        url = urljoin(base, a["href"].strip())
        parts = urlsplit(url)
        if not (parts.hostname == suffix or (parts.hostname or "").endswith("." + suffix)):
            continue
        if not re.search(r"\.s?html?$", parts.path, re.I):
            continue
        title = headline(a)
        if not 6 <= len(title) <= 110:
            continue
        if source["site"] == "jw":
            container = a.find_parent(class_="txt")
            date = container.select_one(".time .left") if container else None
            if date:
                yield title, url, date.get_text(strip=True), "列表日期"
                continue
        if source["site"] == "cnfin":
            title = re.sub(r"^\d\d:\d\d\s+", "", title)
        match = DATE.search(parts.path)
        if match:
            yield title, url, "-".join(match.groups()), "文章路径日期"
        elif source["site"] == "jw":
            md = re.search(r"/html/(\d\d-\d\d)/\d+\.shtml", parts.path)
            if md:
                yield title, url, relative(md[1], stamp), "推算 · 文章路径月日与响应日期"


def page_rows(source, data, stamp, relative):
    page = html(data)
    kind = source["kind"]
    if kind == "dated":
        yield from dated(page, source, stamp, relative)
    elif kind == "next":
        props = json.loads(page.select_one("#__NEXT_DATA__").string)["props"]["pageProps"]
        paper = source["site"] == "paper"
        links = {urlsplit(a["href"]).path for a in page.select("a[href]")} if not paper else set()
        for row in unpack(props["data"], "contId"):
            key = str(row.get("contId", ""))
            if not key.isdigit() or not row.get("name"):
                continue
            if paper:
                if not row.get("link"):
                    yield row["name"], "/newsDetail_forward_" + key, row.get("publishTime"), "publishTime"
            else:
                # 普通稿、专题、活动使用不同路径，只接受原页面指向的新闻稿。
                link = "/commonDetail/" + key
                if link in links:
                    yield row["name"], link, relative(row.get("pubTime"), stamp), "推算 · 栏目时间与响应日期"
    else:
        if kind == "stcn":
            container, link, date = (("ul.index-quick-news-list li", "a[href]", "span")
                                      if source["main"] else (".content", ".tt a[href*='/article/detail/']", ".info span:last-child"))
        else:
            container, link, date = ".news-view,li.card-list,.swiper-item", "a[href*='/article/']", ".news-footer__date,.date"
        for item in page.select(container):
            badge = item.select_one(date)
            if not badge:
                continue
            for a in item.select(link):
                if headline(a):
                    yield headline(a), a["href"], relative(badge.get_text(strip=True), stamp), "推算 · 栏目时间与响应日期"
                    break


def mi4(source, get):
    channel = source.get("channel")
    base = urljoin(source["url"], "/js/" + (channel + "/" if channel else ""))
    guide = get(base + "mi4_page_articles_guide.js").content.decode("utf-8-sig")
    names = re.findall(r"(mi4_(?:sub|page)_articles_(\d{8})\.js)", guide)
    if not names:
        raise ValueError("未找到栏目日期索引")
    valid = {d.replace("-", "") for d in expiry.window()}
    for name, day in dict.fromkeys(names):
        if day in valid:
            text = get(base + name).content.decode("utf-8-sig")
            start = re.search(r"\bMI4_PAGE_ARTICLE\s*=\s*", text)
            for item in json.JSONDecoder().raw_decode(text, start.end())[0]:
                yield item["title"], item["url"], item["pub_date"], "pub_date"


def energy(source, get):
    url = "https://www.cnenergynews.cn/api/list?node=%22" + source["node"] + "%22&offset=0&limit=10"
    for item in get(url).json()["list"]:
        if not item.get("aid") or not item.get("title"):
            continue
        when = str(item.get("ext_xtime", ""))
        yield item["title"], "/article/" + item["aid"], int(when)//1000 if when.isdigit() else None, "ext_xtime"


def insurance(source):
    # 站点完全由浏览器渲染。使用独立临时上下文，只读取该页面本身加载的公开列表。
    from playwright.sync_api import sync_playwright

    def is_list(response):
        url = urlsplit(response.url)
        if url.hostname != "rm-api.cfmc.cn":
            return False
        if source["main"]:
            return url.path == "/web/home/news"
        if url.path != "/web/news/getChannelNewsList":
            return False
        params = json.loads(parse_qs(url.query).get("data", ["{}"])[0])
        return str(params.get("channel_id")) == source["url"].split("/")[-1] and params.get("needOrdinary")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page()
            with page.expect_response(is_list, timeout=22000) as wait:
                page.goto(source["url"], wait_until="domcontentloaded", timeout=20000)
            data = wait.value.json()["data"]
        finally:
            browser.close()
    for item in unpack(data, "news_id"):
        if item.get("flag") in (0, 1) and not item.get("external_url") and item.get("news_title"):
            when = item.get("happen_time")
            yield item["news_title"], "/news/" + str(item["news_id"]), when//1000 if when else None, "happen_time"
