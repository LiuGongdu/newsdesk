def save_results(db, pending, labels):
    """pending 是 (url, title) 列表，labels 是等长的 0/1 列表。"""
    args = [(label, url, title) for (url, title), label in zip(pending, labels, strict=True)]
    with db:
        cur = db.executemany("UPDATE articles SET market_impact=? WHERE url=? AND title=?", args)
        return cur.rowcount

CRITERIA = (
    "仅按新闻标题筛选有明确市场影响渠道的事件，以中国A股及相关商品、利率、汇率为主。"
    "入选必须同时具备已正式公布或发生的具体事实、可识别的受影响对象，以及直接且显著的影响渠道。"
    "限于：央行实际利率或准备金调整、正式公布的核心宏观数据及数值、明确生效或已正式发布的重大税费、"
    "补贴、关税、禁运或交易规则变动，重大停产、减产或供应中断，上市公司重大业绩变化、"
    "重组、退市、违约、明确金额的重大合同或回购方案。海外事件也须直接影响相关市场或关键供应链。"
    "排除传闻、专家预测、媒体解读、意向、泛泛表态、会议预告、常规活动、单纯行情涨跌、"
    "股价复盘、例行公告和无实质增量的行业动态。不能仅凭公司名或热门词入选。信息不足一律排除，不推断涨跌。"
)


def screen(db, pending, config, key):
    import classify
    import expiry

    if not pending:
        return "所选新闻已过期"
    titles = list(dict.fromkeys(title for _, title in pending))
    labels = classify.classify(titles, dict(config, categories=["入选", "排除"]), key, criteria=CRITERIA)
    mapping = dict(zip(titles, labels, strict=True))
    expiry.purge(db)
    flags = [int(mapping[t] == "入选") for _, t in pending]
    count = save_results(db, pending, flags)
    if count != len(pending):
        return f"已更新 {count} 条，其余已过期或标题已变化"
    return f"市场影响 · 筛查 {count} 条，入选 {sum(flags)} 条"
