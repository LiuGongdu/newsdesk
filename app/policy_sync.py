"""Unattended official-policy sync. No access to the ordinary news or favorites stores."""
import json
import sys
import re
import subprocess
import time
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import requests

import policy_store as store

BRIDGE = store.ROOT.parents[1] / "ModelBridge"
FIELDS = ["标题中的公文种类词", "标题中的政策对象原文", "标题中的行业或产品关键词", "政策措施原文短语"]


def bridge(tool, **args):
    cmd = [str(BRIDGE/".venv"/"Scripts"/"python.exe"), "-E", "-s", "-X", "utf8",
           str(BRIDGE/"service.py"), "--local"]
    proc = subprocess.run(cmd, input=json.dumps(dict(tool=tool, args=args)), capture_output=True,
                          timeout=65, encoding="utf8", creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode:
        raise ValueError("网关调用失败")
    data = json.loads(proc.stdout)
    if "error" in data:
        raise ValueError("网关未接受请求")
    return data


def excerpt(row):
    # Only official announcements. Send the published title and opening text, never DB exports.
    store.official(row["url"])
    if row["channel"] not in store.CHANNELS.values():
        raise ValueError("来源不符")
    title = row["title"]
    text = row["body"].replace("\n", " ")
    text = re.split(r"联系人|联系方式|联系电话|电子邮箱|身份证|银行账号", text)[0]
    return title + "\n" + re.sub(r"\s+", " ", text).removeprefix(title).strip()[:360]


def classify(db, errors):
    pending = db.execute("""SELECT * FROM latest WHERE labeled=0
                            ORDER BY attempts,published DESC,id DESC LIMIT 30""").fetchall()
    if not pending:
        return 0
    count = 0
    try:
        status = bridge("bridge_status")
        if not status["configured"] or status["paused"]:
            errors.append("网关未配置或暂停，保留本地初分")
            return 0
        for start in range(0, len(pending), 5):
            batch = pending[start:start+5]
            inputs = {}
            for row in batch:
                text = excerpt(row)
                rel = "公开资料/政策公告/" + store.digest(text.encode()) + ".txt"
                path = store.ROOT / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                if not path.exists():
                    path.write_text(text, encoding="utf8", newline="")
                if path.read_text("utf8") != text:
                    raise ValueError("公告摘要校验失败")
                inputs[rel] = (row, text)
            job = bridge("extract_public", root="news", files=list(inputs), fields=FIELDS)["job"]
            if not re.fullmatch("[0-9a-f]{24}", job):
                raise ValueError("任务编号无效")
            with db:
                db.executemany("UPDATE docs SET attempts=attempts+1,job=? WHERE id=?",
                               [(job, r["id"]) for r in batch])
            for _ in range(8):
                result = bridge("job_status", job=job, wait=40)
                if result["state"] in ("review", "stopped"):
                    break
            if result["state"] != "review":
                errors.append("API 未完成，保留本地初分 · " + job)
                break
            folder = BRIDGE/"state"/"jobs"/job
            verified = set()
            for line in (folder/"results.jsonl").read_text("utf8").splitlines():
                record = json.loads(line)
                row, text = inputs[record["file"]]
                verified.add(record["file"])
                facts = record["facts"]
                if any(not f["value"] or f["field"] not in FIELDS or f["value"] not in f["quote"]
                       or f["quote"] not in text for f in facts):
                    raise ValueError("原文引证不匹配")
                category, tags = store.labels(row["title"], row["body"], facts)
                with db:
                    db.execute("UPDATE docs SET category=?,tags=?,evidence=?,labeled=1 WHERE id=?",
                               (category, json.dumps(tags, ensure_ascii=False),
                                json.dumps(facts, ensure_ascii=False), row["id"]))
                count += 1
            if verified != set(inputs):
                errors.append("部分文件未获得摘录结果，保留本地初分")
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        errors.append("自动分类待重试 · " + type(exc).__name__)
    return count


def collect(path=store.DB):
    errors, added, classified = [], 0, 0
    with closing(store.connect(path)) as db, requests.Session() as session:
        with db:
            run = db.execute("INSERT INTO runs(started) VALUES(?)", (store.now(),)).lastrowid
        try:
            batch = store.recent(db, session, errors)
            cutoff = (datetime.now(store.SH) - timedelta(days=1)).isoformat()
            for item in batch:
                prior = db.execute("SELECT checked FROM docs WHERE url=? ORDER BY id DESC LIMIT 1",
                                   (item["url"],)).fetchone()
                if prior and prior["checked"] > cutoff:
                    continue
                try:
                    time.sleep(.55)
                    added += store.ingest(db, session, item)
                except (ValueError, requests.RequestException) as e:
                    errors.append(item["title"][:32] + " · " + type(e).__name__)
        except (ValueError, requests.RequestException, KeyError, TypeError) as e:
            errors.append("目录读取失败 · " + type(e).__name__)
        store.attachments(db, session, errors)
        classified = classify(db, errors)
        with db:
            db.execute("UPDATE runs SET finished=?,added=?,classified=?,errors=? WHERE id=?",
                       (store.now(), added, classified, json.dumps(errors, ensure_ascii=False), run))
    return dict(added=added, classified=classified, errors=errors)


if __name__ == "__main__":
    import msvcrt
    with store.DB.with_suffix(".lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit("政策同步正在运行")
        result = collect()
        if sys.stdout:
            print(json.dumps(result, ensure_ascii=False))
        raise SystemExit(int(bool(result["errors"])))

