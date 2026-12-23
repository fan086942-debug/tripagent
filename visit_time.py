"""Soft visit preferences. Opening hours and travel constraints take priority."""
from calendar import isleap
from datetime import datetime, time
from functools import lru_cache
from math import acos, cos, degrees, radians, sin, tan, tau
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def daylight(city, date):
    """Estimated civil clock minutes at the destination, without terrain or weather."""
    unknown = {"sunrise": None, "sunset": None}
    lat, lon = city.get("latitude"), city.get("longitude")
    if lat is None or lon is None or not (-90 < lat < 90 and -180 <= lon <= 180):
        return unknown
    offset = None
    if city.get("timezone"):
        try:
            zone = ZoneInfo(city["timezone"])
            offset = datetime.combine(date, time(12), zone).utcoffset().total_seconds()/60
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            pass
    if offset is None:
        offset = {"CN":480, "HK":480, "MO":480, "TW":480, "SG":480, "JP":540,
                  "KR":540, "TH":420, "VN":420, "IN":330}.get(city.get("country_code"))
    if offset is None:
        return unknown

    # NOAA fractional-year approximation, https://gml.noaa.gov/grad/solcalc/solareqns.PDF
    g = tau * (date.timetuple().tm_yday - 1) / (366 if isleap(date.year) else 365)
    eq = 229.18*(.000075 + .001868*cos(g) - .032077*sin(g) - .014615*cos(2*g) - .040849*sin(2*g))
    dec = (.006918 - .399912*cos(g) + .070257*sin(g) - .006758*cos(2*g)
           + .000907*sin(2*g) - .002697*cos(3*g) + .00148*sin(3*g))
    phi = radians(lat)
    hour = cos(radians(90.833))/(cos(phi)*cos(dec)) - tan(phi)*tan(dec)
    if not -1 <= hour <= 1:
        return unknown
    noon = 720 - 4*lon - eq + offset
    delta = 4*degrees(acos(hour))
    rise, setting = round(noon-delta), round(noon+delta)
    if not 0 <= rise < setting < 1440:
        return unknown
    return {"sunrise": rise, "sunset": setting}


@lru_cache(maxsize=4096)
def _kind(name, category, indoor):
    text = name + " " + category
    if indoor or re.search("博物|馆|館|故居|教堂|寺庙|清真寺|神社|宫殿|遗址|遺址|剧院|劇院", text):
        return "indoor"
    if re.search("日落|夕阳|夕陽|晚霞", text):
        return "sunset"
    if re.search("日出|晨曦", text):
        return "sunrise"
    if re.search("雪山|冰川|峡谷|森林|山顶|山頂|山峰|登山|山地|瀑布|草原|滑雪|徒步|动物园|動物園", text):
        return "early"
    if re.search("夜市|夜街|夜间集市|夜間市集|不夜城|night market", text, re.I):
        return "night"
    if re.search("公园|公園|湿地|自然保护区|风景区|观景台|觀景台", text):
        return "light"
    if re.search("步行街|老街|古城|古镇|古鎮|巴扎|民街|商业街|商業街|历史街区|歷史街區|小吃街|美食街", text):
        return "street"
    if re.search("滨江步道|濱江步道|海滨长廊|海濱長廊|滨河步道|星光大道|外滩|外灘", text):
        return "promenade"
    if re.search("观景|觀景|摄影|湖|海滩|海岸|花园|花園", text):
        return "light"
    return ""


def night_kind(place):
    """Return an optional activity, never a claim that the site will be open."""
    return {
        "night": "先核对当晚是否开市，逛一段摊街，尝一份当地小吃。",
        "street": "沿亮灯的主街慢逛，看看沿街店铺和建筑，按原路返回。",
        "promenade": "确认步道开放和照明后，沿临水路段散步拍夜景。",
    }.get(_kind(place.name, place.category, place.indoor), "")


def preference(place, start, end, sun):
    """Return a score adjustment and timing advice, both independent of popularity."""
    kind = _kind(place.name, place.category, place.indoor)
    rise, setting = sun.get("sunrise"), sun.get("sunset")
    if kind == "night":
        return (14 if start >= 1080 else -30), "适合晚餐后逛，出发前确认开市时间。"
    if kind == "street":
        return (11 if start >= 930 else -12 if start < 600 else 0), "午后到傍晚适合逛街，店铺营业时间各异。"
    if kind == "indoor":
        return (-18 if start < 540 or end > 1050 else 6), "优先在白天参观，提前核对预约和停止入场时间。"
    if kind in ("sunrise", "sunset"):
        target = rise if kind == "sunrise" else setting
        label = "日出" if kind == "sunrise" else "日落"
        if target is None:
            return (5 if (start < 600) == (kind == "sunrise") else -12), f"提前核对当天{label}和开放时间。"
        gap = max(0, start-target, target-end)
        return max(-30, 18-gap//3), f"当地{label}约 {target//60:02d}:{target%60:02d}，请核对观景点开放时间。"
    if kind not in ("light", "early", "promenade"):
        return 0, ""
    if (rise is not None and start < rise-10) or (setting is not None and end > setting+10):
        return -30, "部分时段可能缺少日照，建议改在白天游览。"
    if kind == "early":
        return (14 if start < 705 else -16), "优先上午出发，给天气变化和返程留出余量。"
    near_light = ((start <= rise+120 if rise is not None else start < 600)
                  or (end >= setting-90 if setting is not None else end >= 990))
    return (10 if near_light else 0), "想拍风景，可优先选日出后或日落前的柔和光线。"
