"""Only propose corrections. Never submit a different destination without user choice."""
import json
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from pypinyin import lazy_pinyin
from localities import is_locality, locality_candidates


def read(filename):
    return json.loads(Path(__file__).with_name(filename).read_text(encoding="utf-8"))


REGIONS = read("regions.json")
CITIES = {c for group in REGIONS.values() for c in group}
CITIES.update(r["name"].removesuffix("市") for r in read("city_names.json")
              if r["name"].endswith("市") and r["name"] != "市辖区")
CITIES.update("北京 重庆 天津 上海 澳门 香港 东京 巴黎 罗马 京都 首尔 新加坡 大阪 伦敦 曼谷 乌鲁木齐 喀什 伊犁 阿勒泰".split())
VILLAGES = "禾木村 白沙镇 西江千户苗寨 宏村 雪乡 双廊镇 束河古镇 婺源县 塔村 雨崩村 南浔镇 乌镇 西递村".split()
LANDMARKS = read("nature_catalog.json")


@lru_cache(maxsize=4096)
def phonetic(name):
    if name.startswith("厦"):
        return "xia" + "".join(lazy_pinyin(name[1:]))
    return "".join(lazy_pinyin(name)).casefold()


def similar(term, names):
    def ratio(a,b):
        return SequenceMatcher(None, a, b).ratio()
    term = term.casefold()
    if not term or term in names:
        return []
    hits = []
    for name in names:
        if not term.isascii() and abs(len(name)-len(term)) > 2:
            continue
        chars = ratio(term, name)
        sound = ratio(phonetic(term), phonetic(name))
        swapped = len(term)==2 and term[::-1]==name
        if swapped or sound == 1 or chars >= .72 or (chars >= .5 and sound >= .7) or (term.isascii() and sound >= .87):
            hits.append((sound*.6 + chars*.4, name))
    return [name for _,name in sorted(hits, reverse=True)[:4]]


def matches(text):
    term = text.strip()
    if is_locality(term):
        hits = locality_candidates(term)
        if hits:
            return [{"name":row["qualified_name"], "label":row["name"],
                     "area":" · ".join(filter(None,[row["admin1"],row["parent"]])), "exact":True}
                    for row in hits]
    query = term.removesuffix("市")
    if query in CITIES or query in REGIONS:
        return []
    names = similar(query, CITIES | set(REGIONS) | set(VILLAGES))
    return [{"name":name, "label":name, "exact":False,
             "area":next((area for area, group in REGIONS.items() if name in group), "")} for name in names]
