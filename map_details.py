"""Preserve provider evidence. Only unambiguous weekly rules constrain a visit."""
import re

_DAYS = "一二三四五六日"
_WEEK = "Mo Tu We Th Fr Sa Su".split()


def weekly_hours(note):
    if not isinstance(note, str) or not note.strip():
        return None
    note = note.replace("星期", "周").replace("：", ":").replace("周天", "周日")
    sections = []
    covered = set()
    for part in re.split("[;；]", note.strip()):
        match = re.fullmatch(r"\s*(?:周([一二三四五六日])(?:[-至~]周?([一二三四五六日]))?|每天|每日)?\s*(.+?)\s*", part)
        if not match:
            return None
        start, end, raw = match.groups()
        days = _WEEK[_DAYS.index(start)] if start else ""
        if end:
            days += "-" + _WEEK[_DAYS.index(end)]
        if raw in ("全天", "24小时", "全天开放", "24小时营业"):
            hours = "00:00-24:00"
        elif raw in ("闭馆", "休息", "不开放", "闭园"):
            hours = "off"
        else:
            hours = re.sub(r"\s*[-至~]\s*", "-", raw)
            hours = re.sub(r"\s*[,，、]\s*", ",", hours)
            hours = re.sub(r"(?<!\d)(\d):", r"0\1:", hours)
        first = _DAYS.index(start) if start else 0
        last = _DAYS.index(end or start) if start else 6
        active = {(first+i)%7 for i in range((last-first)%7+1)}
        if active & covered:
            return None
        covered.update(active)
        sections.append((days+" "+hours).strip())
    result = ";".join(sections)
    from conditions import windows
    # Missing weekdays are unknown. Never infer a closure from partial data.
    if len(covered) != 7 or any(windows(result, i) is None for i in range(7)):
        return None
    return result


def map_fields(row):
    data = row.get("business") or {}
    note = data.get("opentime_week")
    result = {}
    for key in ("rating", "keytag", "opentime_week"):
        if data.get(key) is not None:
            result[key] = data[key]
    if row.get("retrieval_channel"):
        result["retrieval_channel"] = row["retrieval_channel"]
    normalized = weekly_hours(note)
    if normalized:
        result.update(opening_note=normalized, hours_url=row.get("source_url"))
    return result
