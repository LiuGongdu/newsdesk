"""以北京时间发布日期为准，只保留今天和昨天。"""
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

DB = Path(__file__).resolve().with_name("news.sqlite3")
BJ = ZoneInfo("Asia/Shanghai")


def window(day=None):
    today = date.fromisoformat(day) if day else datetime.now(BJ).date()
    return tuple((today - timedelta(days=d)).isoformat() for d in range(2))


def prepare(db, path):
    db.execute("PRAGMA secure_delete=ON")
    with db:
        db.execute("BEGIN IMMEDIATE")
        columns = {row[1] for row in db.execute("PRAGMA table_info(articles)")}
        if "captured" not in columns:
            db.execute("ALTER TABLE articles ADD COLUMN captured REAL")
            db.execute("UPDATE articles SET captured=strftime('%s',first_seen,'-8 hours')")
        if "category" not in columns:
            db.execute("ALTER TABLE articles ADD COLUMN category TEXT NOT NULL DEFAULT ''")
        if "market_impact" not in columns:
            db.execute("ALTER TABLE articles ADD COLUMN market_impact INTEGER CHECK(market_impact IN (0,1))")
        db.execute("""CREATE TRIGGER IF NOT EXISTS reset_market_impact AFTER UPDATE OF title ON articles
                      WHEN OLD.title IS NOT NEW.title BEGIN
                      UPDATE articles SET market_impact=NULL WHERE url=NEW.url; END""")
        db.execute("DROP INDEX IF EXISTS ttl")
        db.execute("DROP TABLE IF EXISTS expired")
    purge(db)


def purge(db, day=None):
    days = window(day)
    with db:
        db.execute("BEGIN IMMEDIATE")
        marks = ",".join("?" for _ in days)
        count = db.execute(f"DELETE FROM articles WHERE published IS NULL OR published NOT IN ({marks})", days).rowcount
        db.execute("DELETE FROM sightings WHERE NOT EXISTS (SELECT 1 FROM articles WHERE articles.url=sightings.url)")
        db.execute("DELETE FROM checks WHERE day<?", (days[-1],))
    return count


def next_due(db):
    if db.execute("SELECT 1 FROM articles LIMIT 1").fetchone():
        return datetime.combine(datetime.now(BJ).date()+timedelta(days=1), time.min, BJ).timestamp()
