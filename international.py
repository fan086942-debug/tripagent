"""Disambiguate common travel names before querying any local geocoder.

These are language and country hints, never replacement coordinates. GeoNames
(through Open-Meteo) must still return a settlement in the requested country.
"""
from collections import Counter
from http.client import HTTPException
import logging
import re
import unicodedata
from urllib.parse import urlencode

_log = logging.getLogger("tripagent.geocoding")

# An explicit qualifier wins over a conventional country for a bare city name.
COUNTRIES = {
    "TR": ("土耳其","Turkey","Türkiye"), "RU": ("俄罗斯","Russia"),
    "CZ": ("捷克","Czechia"), "AE": ("阿联酋","United Arab Emirates"), "NL": ("荷兰","Netherlands"),
    "JP": ("日本","Japan"), "KR": ("韩国","South Korea"), "AT": ("奥地利","Austria"),
    "GB": ("英国","UK","United Kingdom"), "IT": ("意大利","Italy"), "FR": ("法国","France"),
    "CA": ("加拿大","Canada"), "US": ("美国","USA","United States"), "CN": ("中国","China","中国大陆"),
    "AU": ("澳大利亚","澳洲","Australia"), "DE": ("德国","Germany"), "ES": ("西班牙","Spain"),
    "SG": ("新加坡","Singapore"), "TH": ("泰国","Thailand"), "MY": ("马来西亚","Malaysia"),
}
CODES = {alias.casefold(): code for code,names in COUNTRIES.items() for alias in (code,*names)}
CITIES = {
    "伊斯坦布尔": ("TR","Istanbul","İstanbul","伊斯坦堡"),
    "圣彼得堡": ("RU","Saint Petersburg","St Petersburg","St. Petersburg","Санкт-Петербург",
                "Sankt-Peterburg","聖彼得堡"),
    "布拉格": ("CZ","Prague","Praha"), "莫斯科": ("RU","Moscow","Москва"),
    "迪拜": ("AE","Dubai","杜拜","دبي"), "阿姆斯特丹": ("NL","Amsterdam","阿姆斯特丹市"),
    "东京": ("JP","Tokyo","東京","東京都","东京都"), "京都": ("JP","Kyoto","Kyōto"),
    "大阪": ("JP","Osaka","Ōsaka"), "札幌": ("JP","Sapporo"), "横滨": ("JP","Yokohama","横浜"),
    "奈良": ("JP","Nara"), "首尔": ("KR","Seoul","首爾","서울","서울특별시"),
    "伦敦": ("GB","London","倫敦"), "米兰": ("IT","Milan","米蘭","Milano"),
    "罗马": ("IT","Rome","羅馬","Roma"), "威尼斯": ("IT","Venice","Venezia"),
    "维也纳": ("AT","Vienna","維也納","Wien"), "巴黎": ("FR","Paris"),
    "悉尼": ("AU","Sydney","雪梨"), "墨尔本": ("AU","Melbourne","墨爾本"),
    "纽约": ("US","New York","紐約","New York City"), "洛杉矶": ("US","Los Angeles","洛杉磯"),
    "旧金山": ("US","San Francisco","舊金山","三藩市"), "柏林": ("DE","Berlin"),
    "马德里": ("ES","Madrid","馬德里"), "巴塞罗那": ("ES","Barcelona","巴塞羅那"),
    "曼谷": ("TH","Bangkok","กรุงเทพมหานคร"), "清迈": ("TH","Chiang Mai","清邁"),
    "吉隆坡": ("MY","Kuala Lumpur"), "新加坡": ("SG","Singapore"),
}
ALIASES = {alias.casefold(): key for key,(_, *names) in CITIES.items() for alias in (key,*names)}
PREFIXES = {name:code for code,names in COUNTRIES.items() for name in names if not name.isascii()}


class CountryConflict(ValueError):
    """A traveler supplied incompatible country qualifiers."""


def _city_label(name):
    # Normalize punctuation without turning a prefix (e.g. Seoul Port) into a match.
    name = " ".join(unicodedata.normalize("NFKC", name).split())
    name = re.sub("[‐‑‒–—]", "-", name)
    return re.sub(r"(?:特别市|特別市|市)$", "", name).strip().casefold()


def international_city(name, country=""):
    name = _city_label(name)
    key = ALIASES.get(name)
    explicit = CODES.get(country.strip().casefold(),country.strip().upper())
    if not key:
        for prefix,code in PREFIXES.items():
            if name.startswith(prefix) and (key:=ALIASES.get(name[len(prefix):])):
                if explicit and explicit!=code:
                    raise CountryConflict(f"「{name}」和「{country}」的国家信息冲突，请确认目的地。")
                explicit = code
                break
    if key:
        return key, explicit or CITIES[key][0]
    return None


def _reject(row, country, accepted):
    if not isinstance(row, dict) or not isinstance(row.get("name"),str):
        return "malformed"
    # A translated country name cannot override a conflicting country code.
    if country != (row.get("country_code") if len(country)==2 else row.get("country")):
        return "country"
    if not isinstance(row.get("feature_code"),str) or not row["feature_code"].startswith("PPL"):
        return "feature"
    if not all(type(row.get(axis)) in (float,int) and abs(row[axis])<=limit
               for axis,limit in (("latitude",90),("longitude",180))):
        return "coordinates"
    if _city_label(row["name"]) not in accepted:
        return "label"


def lookup_city(key, country, fetch):
    _,latin,*other = CITIES[key]
    accepted = {_city_label(word) for word in (key,latin,*other)}
    args = dict(name=latin, count=25, format="json")
    if len(country)==2 and country.isascii():
        args["countryCode"]=country
    # One English verification can recover a missing localized label. Do not
    # multiply transport retries or relax any country/type/coordinate check.
    for language in ("zh","en"):
        args["language"] = language
        try:
            data = fetch("https://geocoding-api.open-meteo.com/v1/search?"+urlencode(args),
                         timeout=7 if language=="zh" else 3)
        except (OSError, HTTPException, ValueError) as error:
            _log.warning("geocode city=%s language=%s request_failed=%s",key,language,type(error).__name__)
            raise
        rows = data.get("results",[]) if isinstance(data,dict) and not data.get("error") else None
        if not isinstance(rows,list):
            _log.warning("geocode city=%s language=%s invalid_response",key,language)
            raise ValueError(f"「{key}」的定位服务返回异常，请稍后重试。")
        choices, rejected, samples = [], Counter(), []
        for row in rows:
            reason = _reject(row,country,accepted)
            if not reason:
                choices.append(row)
                continue
            rejected[reason] += 1
            if len(samples)<5 and isinstance(row,dict):
                samples.append((reason, *(str(row.get(k,""))[:48] for k in
                                          ("country_code","name","feature_code"))))
        if choices:
            best=max(choices,key=lambda r:(r["feature_code"]=="PPLC",
                                           r["population"] if type(r.get("population")) in (float,int) else 0,
                                           r["feature_code"] in ("PPLA","PPLA2")))
            return dict(best,name=key)
        _log.warning("geocode city=%s language=%s rejected=%s samples=%r",
                     key,language,dict(rejected) or "empty",samples)
        if rows and not rejected["label"]:
            break
    raise ValueError(f"未能在「{country}」确认「{key}」，请核对目的地，可输入城市名和国家代码。")


# Preserve qualifiers when the route parser extracts only the city token.
_PREFIX = "|".join(sorted(PREFIXES,key=len,reverse=True))
_SUFFIX = "|".join(sorted(CODES,key=len,reverse=True))
_TERMS = "|".join(map(re.escape,sorted(ALIASES,key=len,reverse=True)))
_QUALIFIED = re.compile(
    fr"(?:(?P<prefix>{_PREFIX})\s*)?(?<![a-z])(?P<city>{_TERMS})(?![a-z])市?"
    fr"(?:\s*[,，]\s*(?P<suffix>{_SUFFIX}|[a-z]{{2}})(?![a-z]))?",re.I)


def country_hints(text):
    # Bare foreign names lack a verb for the general-purpose intake parser.
    standalone = ALIASES.get(_city_label(text))
    if standalone:
        return standalone, {}
    hints={}
    def strip(match):
        city,prefix,suffix = match["city"],match["prefix"],match["suffix"]
        if not prefix and not suffix:
            # Translate known aliases in explicit travel clauses. Leave an
            # English restaurant, hotel or brand name alone in other contexts.
            if re.search(r"(?:去|到|从|往|和|与|及|、)\s*$", text[:match.start()]):
                return ALIASES.get(city.casefold(), match[0])
            return match[0]
        key,country = international_city((prefix or "")+city,suffix or "")
        qualified = f"{key}, {country}"
        if key in hints and hints[key] != qualified:
            raise CountryConflict(f"「{key}」对应多个国家，请确认所在国家后分段规划。")
        hints[key] = qualified
        return key
    return _QUALIFIED.sub(strip,text), hints
