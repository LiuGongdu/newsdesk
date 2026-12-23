"""本地标题去重。只与组内代表比较，避免近似关系传递。"""
from difflib import SequenceMatcher
from collections import Counter, defaultdict
from functools import lru_cache
import re
import unicodedata


@lru_cache(maxsize=16000)
def key(title):
    text = unicodedata.normalize("NFKC", title).casefold()
    text = re.sub(r"^\s*(?:【(?:快讯|要闻|最新|突发)】|(?:快讯|要闻|最新|突发)[:|])\s*", "", text)
    return re.sub(r"[^\w%+\-\.]", "", text) or title


def representatives(titles):
    groups = {}
    index = defaultdict(list)
    sizes = {}
    for title in titles:
        text = key(title)
        if text in groups:
            continue
        groups[text] = text
        if not 14 <= len(text) <= 180:
            continue
        # 数值和方向词不同的报道分开处理。
        guard = tuple(re.findall(r"[+-]?\d+(?:\.\d+)?%?|涨|跌|增|减|升|降|上调|下调|否|未|不|拟|买|卖", text))
        grams = {text[i:i+3] for i in range(len(text)-2)}
        hits = Counter()
        for gram in grams:
            hits.update(index.get((guard, gram), ()))
        best = max(((2*n/(len(grams)+sizes[k]), k) for k,n in hits.items()), default=(0,None))
        # 固定模板替换人名、公司名时，即使重合度很高也分开。
        if best[0] >= 0.76 and not any(
                op[0] == "replace" for op in SequenceMatcher(None, text, best[1]).get_opcodes()):
            groups[text] = best[1]
        else:
            sizes[text] = len(grams)
            for gram in grams:
                index[guard, gram].append(text)
    return groups


def plan(db, pending, categories):
    known = defaultdict(set)
    for title, label in db.execute("SELECT title,category FROM articles WHERE category<>''"):
        known[key(title)].add(label)
    cached = {k: next(iter(v)) for k,v in known.items() if len(v)==1 and v <= set(categories)}
    groups = representatives(t for _,t in pending if key(t) not in cached)
    send = {}
    for _, title in pending:
        k = key(title)
        if k not in cached:
            send.setdefault(groups[k], title)
    return cached, groups, send


@lru_cache(maxsize=1)
def display_groups(items):
    categories = defaultdict(list)
    for category, title in items:
        categories[category].append(title)
    result = {}
    for category, titles in categories.items():
        groups = representatives(titles)
        ids = {}
        for title in titles:
            result[category,title] = ids.setdefault(groups[key(title)], len(result)+1)
    return result
