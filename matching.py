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
PREFECTURES = {r["name"].removesuffix("市") for r in read("city_names.json")
               if r["name"].endswith("市") and r["name"] != "市辖区"}
CITIES = PREFECTURES | {c for group in REGIONS.values() for c in group}
CITIES.update("北京 重庆 天津 上海 澳门 香港 东京 巴黎 罗马 京都 首尔 新加坡 大阪 伦敦 曼谷 乌鲁木齐 喀什 伊犁 阿勒泰".split())
VILLAGES = "禾木村 白沙镇 西江千户苗寨 宏村 雪乡 双廊镇 束河古镇 婺源县 塔村 雨崩村 南浔镇 乌镇 西递村".split()
LANDMARKS = read("nature_catalog.json")


# Administrative-divisions-of-China, 2023 city and county names, WTFPL.
# Only repeated stems need a choice. Keep province and parent in the selected ID.
NAMESAKES = read("namesakes.json")


def _name_index():
    index = {}
    for stem, rows in NAMESAKES.items():
        for province, parent, label in rows:
            suffix = ("市" if province in ("北京","天津","重庆","上海") else
                      {"内蒙古":"自治区","宁夏":"回族自治区","新疆":"维吾尔自治区",
                       "西藏":"自治区","广西":"壮族自治区"}.get(province,"省"))
            prefixes = {"", province, province+suffix}
            if parent:
                prefixes |= {prefix+part for prefix in prefixes for part in (parent, parent.removesuffix("市"))}
            for prefix in prefixes:
                for word in {stem, label}:
                    key = prefix+word
                    if key not in REGIONS:
                        index.setdefault(key, []).append((province,parent,label))
    return index


_NAMES = _name_index()


def namesakes(term):
    result = []
    for province,parent,label in _NAMES.get(term, ()):
        area = " · ".join(filter(None,(province,parent)))
        result.append(dict(name=province+parent+label, label=label, area=area, exact=True))
    return sorted(result,key=lambda row:not row["label"].endswith("市"))


def split_region(term):
    """Keep a province qualifier separate from the gazetteer's settlement name."""
    for province in REGIONS:
        if term.startswith(province):
            short = term[len(province):]
            for suffix in ("维吾尔自治区","壮族自治区","回族自治区","自治区","省"):
                short = short.removeprefix(suffix)
            if len(short)>=2:
                return province,short
    return "",term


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
    choices = namesakes(term)
    if choices:
        return choices
    if is_locality(term):
        hits = locality_candidates(term)
        if hits:
            return [{"name":row["qualified_name"], "label":row["name"],
                     "area":" · ".join(filter(None,[row["admin1"],row["parent"]])), "exact":True}
                    for row in hits]
    province, local = split_region(term)
    if province and local.endswith("区"):
        return [{"name":term,"label":local,"area":province,"exact":True}]
    query = local.removesuffix("市")
    if query in CITIES or query in REGIONS:
        return []
    if province:
        return [{"name":province+name, "label":name, "exact":False,"area":province}
                for name in similar(query, REGIONS[province])]
    names = similar(query, CITIES | set(REGIONS) | set(VILLAGES))
    return [{"name":name, "label":name, "exact":False,
             "area":next((area for area, group in REGIONS.items() if name in group), "")} for name in names]
