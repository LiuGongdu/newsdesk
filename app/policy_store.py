"""Independent, versioned archive of public government policy releases."""
from contextlib import closing
from datetime import datetime, date
from pathlib import Path
from urllib.parse import urlsplit, urljoin
from zoneinfo import ZoneInfo
import hashlib
import json
import re
import sqlite3
import time

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
DB = ROOT / "policies.sqlite3"
LIST = "https://sousuo.www.gov.cn/search-gov/data"
CHANNELS = {"gongwen": "国务院文件", "bumenfile": "部门文件"}
SH = ZoneInfo("Asia/Shanghai")
SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(
 id INTEGER PRIMARY KEY, url TEXT NOT NULL, title TEXT, agency TEXT, number TEXT,
 published TEXT, formed TEXT, topic TEXT, channel TEXT, body TEXT, digest TEXT,
 captured TEXT, checked TEXT, category TEXT, tags TEXT, evidence TEXT DEFAULT '[]',
 labeled INTEGER DEFAULT 0, job TEXT, attempts INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS versions ON docs(url,id);
CREATE INDEX IF NOT EXISTS published ON docs(published);
CREATE VIEW IF NOT EXISTS latest AS SELECT * FROM docs WHERE id IN (SELECT max(id) FROM docs GROUP BY url);
CREATE TABLE IF NOT EXISTS files(
 doc INTEGER, url TEXT, name TEXT, hash TEXT, PRIMARY KEY(doc,url));
CREATE TABLE IF NOT EXISTS blobs(hash TEXT PRIMARY KEY, content BLOB);
CREATE TABLE IF NOT EXISTS runs(
 id INTEGER PRIMARY KEY, started TEXT, finished TEXT, added INTEGER DEFAULT 0,
 classified INTEGER DEFAULT 0, errors TEXT DEFAULT '[]');
"""


def now():
    return datetime.now(SH).isoformat(timespec="seconds")


def connect(path=DB):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    return db


def digest(data):
    return hashlib.sha256(data).hexdigest()


def official(url, attachment=False):
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not re.fullmatch(r"[\w.-]+\.gov\.cn", u.netloc, re.ASCII):
        raise ValueError("非政府网址")
    if not attachment and not (u.hostname == "www.gov.cn" and u.path.startswith("/zhengce/")):
        raise ValueError("非政策文件地址")
    return u._replace(scheme="https", fragment="").geturl()


def download(session, url, limit=5_000_000, attachment=False):
    for attempt in range(2):
        try:
            with session.get(url, timeout=(6, 20), stream=True, allow_redirects=False) as r:
                if r.is_redirect:
                    if url.startswith(LIST):
                        raise ValueError("目录跳转")
                    url = official(urljoin(url, r.headers["Location"]), attachment)
                    continue
                r.raise_for_status()
                data = bytearray()
                for chunk in r.iter_content(65536):
                    data.extend(chunk)
                    if len(data) > limit:
                        raise ValueError("文件超过限制")
                return bytes(data)
        except requests.RequestException:
            if attempt:
                raise
            time.sleep(1)
    raise ValueError("跳转过多")


def listing(session, page=1):
    url = f"{LIST}?t=zhengcelibrary&q=&p={page}&n=20&sort=pubtime"
    data = json.loads(download(session, url))["searchVO"]["catMap"]
    rows = []
    for group, label in CHANNELS.items():
        if page == 1 and not data[group]["listVO"]:
            raise ValueError("政策栏目为空")
        for item in data[group]["listVO"]:
            url = official(item["url"])
            title = BeautifulSoup(item["title"], "html.parser").get_text(strip=True)
            if not title:
                continue
            pub = date.fromisoformat(item["pubtimeStr"].replace(".", "-"))
            rows.append(dict(title=title, url=url, channel=label, agency=item.get("puborg") or "",
                             number=item.get("pcode") or "", published=str(pub), topic=item.get("childtype") or ""))
    if not rows:
        raise ValueError("政策目录为空")
    return sorted(rows, key=lambda r:r["published"], reverse=True)


def recent(db, session, errors):
    # Each channel has its own publication cadence. Page until the previously seen boundary.
    active = set(CHANNELS.values())
    seen = {label:{r[0] for r in db.execute(
        "SELECT url FROM latest WHERE channel=? ORDER BY published DESC LIMIT 100", (label,))}
        for label in active}
    result = {}
    for page in range(1, 6):
        if not active:
            break
        try:
            batch = listing(session, page)
        except (KeyError, ValueError, TypeError, requests.RequestException):
            if page == 1:
                raise
            errors.append("补查目录未完成")
            break
        for label in list(active):
            rows = [x for x in batch if x["channel"] == label]
            for item in rows:
                result[item["url"]] = item
            if not seen[label] or any(x["url"] in seen[label] for x in rows):
                active.remove(label)
    if active:
        errors.append("未衔接历史目录 · " + "、".join(sorted(active)))
    return sorted(result.values(), key=lambda r:r["published"], reverse=True)


def parse_detail(raw, url):
    soup = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    node = soup.select_one("#UCAP-CONTENT") or soup.select_one(".trs_editor_view")
    if not node:
        raise ValueError("正文未找到")
    for bad in node.select("script,style,noscript,iframe"):
        bad.decompose()
    content = "\n".join(" ".join(t.split()) for t in node.stripped_strings)
    links = {}
    for a in node.select("a[href]"):
        path = urljoin(url, a["href"].strip())
        if re.search(r"\.(?:pdf|docx?|xlsx?|wps|zip|rar|ofd|et)$", urlsplit(path).path, re.I):
            try:
                path = official(path, True)
            except ValueError:
                continue
            links[path] = a.get_text(strip=True) or "附件"
    if len(content) < 20 and not links:
        raise ValueError("正文过短")
    formed = re.search(r"成文日期[：:]?(\d{4}年\d{1,2}月\d{1,2}日)", re.sub(r"\s", "", soup.get_text()))
    return content, links, formed[1] if formed else ""


INDUSTRIES = {
    "数字经济": "数据要素|数据赋能|数字经济|数字化|软件业|大数据|数据中心|互联网|数据产业",
    "人工智能": "人工智能|大模型|智能体|算力|人形机器人", "机器人": "机器人|机械臂", "半导体": "集成电路|半导体|芯片",
    "通信": "通信|电信|移动网络|5G|6G", "先进制造": "装备|制造业|工业母机|智能制造|机床|工业设备",
    "能源电力": "能源|电力|煤炭|电网|天然气|石油|发电|用电|电价", "新能源": "光伏|风电|储能|氢能|新能源|锂电",
    "交通物流": "交通|运输|港口|铁路|物流|民航|快递|航运|公路", "汽车": "房车|汽车|机动车|充电桩|车联网",
    "农业食品": "乳制品|粮食|农业|农产品|种业|畜牧|食品|渔业|养殖|棉花|农机",
    "商贸零售": "消费品|零售|电商|电子商务|商贸|促消费|以旧换新|餐饮", "外贸": "企业出海|进出口|外贸|关税|出口|进口|跨境贸易",
    "中小企业": "中小企业|民营企业", "金融": "投融资|外汇|银行业|保险业|金融业|证券|信贷|融资担保|金融机构|资本市场|商业银行",
    "医药健康": "残疾预防|医疗|医保|医药|药品|卫生健康|医院|中医药|生物医药",
    "养老托育": "养老|托育|银发|托幼", "教育": "职业技能|教育|学校|高校|幼儿园|职业培训",
    "地产建筑": "房地产|住房|建筑业|城市更新|建材|商品房|保障房", "水利基建": "水利|防洪|水库|重大项目|基础设施|节水",
    "资源材料": "矿产|稀土|有色金属|新材料|钢铁|采矿|化工|石化|金属矿",
    "生态环保": "生态环境|环境保护|自然保护区|污染|减排|低碳|循环利用|碳排放|环保|废弃物",
    "文旅体育": "旅游|文化产业|体育|景区|风景名胜|演出|电影|出版业", "服务业": "服务业|服务贸易",
    "安全应急": "烟花爆竹|安全生产|生产安全|消防|应急救援|防灾", "科技研发": "科学研究|科研|科技创新|成果转化|研发投入",
}
KINDS = {
    "公共事务": "节假日安排|机构设置|登记管理条例|基金会管理", "征求意见": "征求意见", "调整与退出": "废止|失效|取消|停止执行|退出机制|清理规范",
    "财税支持": "消费税|税收|增值税|所得税|补贴|专项资金|补助|关税|减免税|财政支持",
    "金融政策": "投融资|外汇|再贷款|信贷|货币政策|贷款利率|资本市场|金融支持",
    "试点示范": "试点|示范区|示范工程", "标准与监管": "条例|监管|监督管理|准入|管理办法|执法|强制性|标准|禁止",
    "规划部署": "规划|行动计划|行动方案|行动的意见|建设指南|指导目录|指导意见|实施方案|发展纲要|重点任务|专项行动",
    "项目审批": "批复|核准|审批", "产业促进": "支持|促进|鼓励|培育|提升|推进|高质量发展|提质|产业发展",
}


def labels(title, body, evidence=()):
    excerpts = " ".join(f["value"] for f in evidence)
    subject = title.split("关于", 1)[-1]
    # Remove addressee lists and department signatures before identifying sectors.
    paragraphs = [line for line in body.splitlines()
                  if not line.endswith(("：", "部", "厅", "局", "委", "总局", "委员会"))
                  and not re.search("各省、|各省（|自治区、直辖市|主管部门|各有关单位", line)]
    content = " ".join(paragraphs)[:5000]
    category = next((k for s in (subject, excerpts, content[:350]) for k, pat in KINDS.items()
                     if re.search(pat, s)), "综合政策")
    if title.endswith("批复"):
        category = "项目审批"
    weights = {}
    for tag, pattern in INDUSTRIES.items():
        direct = bool(re.search(pattern, subject))
        extracted = any(re.search(pattern, f["value"]) and f["value"] in content for f in evidence)
        hits = len(re.findall(pattern, content))
        if direct or extracted or hits >= 4:
            weights[tag] = 50 * direct + 10 * extracted + min(hits, 9)
    return category, sorted(weights, key=weights.get, reverse=True)[:4] or ["综合领域"]


def ingest(db, session, item):
    old = db.execute("SELECT id,digest FROM docs WHERE url=? ORDER BY id DESC LIMIT 1", (item["url"],)).fetchone()
    body, files, formed = parse_detail(download(session, item["url"]), item["url"])
    fingerprint = digest(json.dumps([item, body, files, formed], sort_keys=True).encode())
    with db:
        if old and old["digest"] == fingerprint:
            db.execute("UPDATE docs SET checked=? WHERE id=?", (now(), old["id"]))
            return 0
        category, tags = labels(item["title"], body)
        row = db.execute("""INSERT INTO docs(url,title,agency,number,published,formed,topic,channel,
            body,digest,captured,checked,category,tags) VALUES(:url,:title,:agency,:number,:published,
            :formed,:topic,:channel,:body,:digest,:stamp,:stamp,:category,:tags)""",
            dict(item, formed=formed, body=body, digest=fingerprint, stamp=now(),
                 category=category, tags=json.dumps(tags, ensure_ascii=False)))
        db.executemany("INSERT INTO files(doc,url,name) VALUES(?,?,?)",
                       [(row.lastrowid, link, name) for link, name in files.items()])
    return 1


def attachments(db, session, errors):
    for row in db.execute("SELECT doc,url FROM files WHERE hash IS NULL ORDER BY doc DESC LIMIT 30").fetchall():
        try:
            data = download(session, official(row["url"], True), 32*1024*1024, True)
            if not data or data.lstrip()[:1] == b"<" or (urlsplit(row["url"]).path.lower().endswith(".pdf") and not data.startswith(b"%PDF-")):
                raise ValueError("无效附件")
            h = digest(data)
            with db:
                db.execute("INSERT OR IGNORE INTO blobs VALUES(?,?)", (h, data))
                db.execute("UPDATE files SET hash=? WHERE doc=? AND url=?", (h, row["doc"], row["url"]))
        except (ValueError, requests.RequestException) as e:
            errors.append(f"附件 {row['doc']} · {type(e).__name__}")



def validity(body):
    # Quote the entire sentence so that deadlines for other regulations are not misattributed.
    return [line.strip() for line in re.split(r"(?<=[。！？])|\n",body)
            if re.search("日起施行|日起实施|日起执行|之日起|有效期|废止|停止执行|失效",line)
            and len(line.strip()) <= 600][:10]


def query(path, data):
    with closing(connect(path)) as db:
        if "doc" in data:
            row = db.execute("SELECT * FROM docs WHERE id=?", (int(data["doc"]),)).fetchone()
            if row is None:
                raise ValueError("找不到政策文件")
            files = [dict(x) for x in db.execute("SELECT rowid AS fid,* FROM files WHERE doc=?", (row["id"],))]
            versions = [dict(x) for x in db.execute("SELECT id,captured FROM docs WHERE url=? ORDER BY id DESC",
                                                    (row["url"],))]
            return dict(row, files=files, versions=versions, validity=validity(row["body"]), tags=json.loads(row["tags"]),
                        evidence=json.loads(row["evidence"]))
        where, params = ["1"], []
        for k in ("category", "channel", "agency"):
            if data.get(k):
                where.append(k+"=?")
                params.append(data[k])
        if data.get("tag"):
            where.append("instr(tags,?)>0")
            params.append(json.dumps(data["tag"], ensure_ascii=False))
        for k, op in (("since", ">="), ("until", "<=")):
            if data.get(k):
                where.append("published"+op+"?")
                params.append(date.fromisoformat(data[k]).isoformat())
        if data.get("q"):
            where.append("instr(lower(title||body||agency||number||topic||tags),lower(?))>0")
            params.append(data["q"].strip()[:150])
        clause = " FROM latest WHERE " + " AND ".join(where)
        total = db.execute("SELECT count(*)" + clause, params).fetchone()[0]
        offset = max(0, int(data.get("offset", 0)))
        rows = db.execute("""SELECT id,title,channel,agency,number,published,category,tags,labeled,url,
            (SELECT count(*) FROM files WHERE doc=latest.id) AS attachments""" + clause +
            " ORDER BY published DESC,id DESC LIMIT 25 OFFSET ?", [*params, offset])
        items = [dict(r, tags=json.loads(r["tags"])) for r in rows]
        facets = {k: [dict(row) for row in db.execute(
            f"SELECT {k} AS label,count(*) AS n FROM latest GROUP BY {k} ORDER BY n DESC")]
            for k in ("channel", "category", "agency")}
        facets["tag"] = [dict(r) for r in db.execute("""SELECT value AS label,count(*) AS n
            FROM latest,json_each(tags) GROUP BY value ORDER BY n DESC""")]
        run = db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        return dict(items=items, total=total, facets=facets, run=dict(run) if run else None,
                    runs=[dict(r) for r in db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 8")],
                    pending=db.execute("SELECT count(*) FROM latest WHERE labeled=0").fetchone()[0],
                    missing=db.execute("SELECT count(*) FROM files WHERE hash IS NULL").fetchone()[0])


def attachment(path, fid):
    with closing(connect(path)) as db:
        row = db.execute("SELECT url,content FROM files JOIN blobs USING(hash) WHERE files.rowid=?", (fid,)).fetchone()
        if row:
            ext = Path(urlsplit(row["url"]).path).suffix.lower()
            return row["content"], ext if re.fullmatch(r"\.[a-z]{2,5}", ext) else ".bin"

