"""Attention signals, not visitor counts. One batched MediaWiki request per shortlist.

https://www.mediawiki.org/wiki/Extension:PageViewInfo
https://www.mediawiki.org/wiki/API:Langlinks
"""
from datetime import date, timedelta
from http.client import HTTPException
from math import cos, hypot, log2, log10, radians
from urllib.parse import urlencode

from map_cache import hourly_cache
from places import Place, fetch_json


@hourly_cache(64)
def _pages(names):
    params = dict(action="query", format="json", formatversion=2, titles="|".join(names),
                  prop="pageviews|langlinks|coordinates|pageprops", pvipdays=10,
                  lllimit=500, colimit=50, coprimary="primary", ppprop="disambiguation",
                  converttitles=1, redirects=1)
    result = fetch_json("https://zh.wikipedia.org/w/api.php?" + urlencode(params), timeout=5)
    data = result["query"]
    pages = {p["title"]: p for p in data["pages"] if p.get("ns")==0 and
             "missing" not in p and "disambiguation" not in p.get("pageprops", {})}
    aliases = {pair["from"]:pair["to"] for key in ("normalized", "converted", "redirects")
               for pair in data.get(key, []) if "tofragment" not in pair}
    for name in names:
        target = name
        for _ in range(3):
            target = aliases.get(target, target)
        if target in pages:
            pages[name] = pages[target]
    return pages


def _same_site(place, page):
    if place.id == f"wiki-{page['pageid']}":
        return True
    if not page.get("coordinates") or None in (place.latitude, place.longitude):
        return False
    point = page["coordinates"][0]
    north = point["lat"] - place.latitude
    east = (point["lon"] - place.longitude)*cos(radians(place.latitude))
    return point.get("globe") == "earth" and 111.2*hypot(north, east) <= 3


def _score(page):
    views = page.get("pageviews") or {}
    # Only use a full recent window. Missing days do not mean zero traffic.
    end = date.today() - timedelta(days=1)
    counts = [views.get((end-timedelta(days=i)).isoformat()) for i in range(7)]
    languages = len(page.get("langlinks") or [])
    coverage = min(7, round(log2(1 + languages)*1.5))
    if all(type(n) is int and n >= 0 for n in counts):
        total = sum(counts)
        return dict(score=min(23, round(log10(total+1)*6))+coverage,
                    label=f"中文维基百科 7 日浏览 {total:,} 次（截至 {end}）")
    if languages:
        return dict(score=coverage, label=f"维基百科有至少 {languages} 个其他语言版本")


def signals(places: tuple[Place, ...]) -> dict[str, dict]:
    """Skip ambiguous places, synthetic slots and absent metrics rather than guessing."""
    targets = [p for p in places if p.latitude is not None and p.longitude is not None
               and p.theme != "美食" and 1 < len(p.name) <= 65 and "|" not in p.name]
    names = tuple(dict.fromkeys(p.name for p in targets))[:40]
    if not names:
        return {}
    result = {}
    try:
        pages = _pages(names)
        for p in targets:
            page = pages.get(p.name)
            if page and _same_site(p, page):
                signal = _score(page)
                if signal:
                    result[p.id] = signal
    except (HTTPException, OSError, KeyError, AttributeError, TypeError, ValueError, OverflowError):
        pass
    return result
