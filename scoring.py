"""C1 daytime scoring. All inputs come from the planner's existing evidence."""
from contextlib import contextmanager
from contextvars import ContextVar
from math import isfinite
import os
import re

from highlights import activity
from photography import shot
from site_rules import folded
from visit_time import preference


WEIGHTS = dict(prominence=25, interest=25, route=20, timing=15, quality=10, diversity=5)
_override = ContextVar("trip_scoring", default=None)


def mode():
    config = _override.get()
    return config[0] if config else os.getenv("TRIPAGENT_SCORING", "c1").lower()


def enabled():
    return mode() == "c1"


def weights():
    config = _override.get()
    return dict(config[1] if config else WEIGHTS)


@contextmanager
def experiment(mode="c1", factors=None):
    """Task-local ablation. Turning off a signal does not rescale the others."""
    factors = factors or {}
    if (mode not in ("legacy", "shadow", "c1") or factors.keys() - WEIGHTS.keys()
            or any(not isfinite(v) or not 0 <= v <= 2 for v in factors.values())):
        raise ValueError("无效评分配置")
    token = _override.set((mode, {k: v*factors.get(k, 1) for k,v in WEIGHTS.items()}))
    try:
        yield
    finally:
        _override.reset(token)


def signal(weight, raw, value, evidence="", unknown=""):
    norm = round(min(1, max(0, value)), 4)
    return dict(raw=raw, normalized=norm, contribution=round(norm*weight, 4),
                evidence=evidence, unknown=unknown)


def profile(place, city, landmark, role, park, weights, *, has_parts=False):
    """Use the strongest corroborated indicator once, even for syndicated sources."""
    info = city.get("interest", {}).get(place.id, {})
    buzz = info.get("score") or 0
    known = bool(activity(place.name))
    featured = place.source == "维基百科 · 城市精选"
    candidates = [(0.5, "")]
    name = re.sub(r"[(（](?:本馆|主馆|总馆|本部)[）)]$", "", folded(place.name))
    local = folded(city.get("name") or "").removesuffix("市")
    province = folded(city.get("province") or "").removesuffix("省")
    if province and name in {province+suffix for suffix in ("博物馆", "省博物馆", "博物院", "省博物院", "历史博物馆")}:
        candidates.append((1, "以所在省份命名的综合博物馆"))
    if local and name in {local+suffix for suffix in ("博物馆", "市博物馆", "博物院", "市博物院")}:
        candidates.append((.96, "以目的地命名的综合博物馆"))
    if (role == "main" and local and name.startswith(local)
            and re.fullmatch(r"市?中国[\u4e00-\u9fff]{1,8}(?:博物馆|博物院)",name[len(local):])):
        candidates.append((.92, "以目的地和专门主题命名的博物馆"))
    scenic = re.search("风景名胜区$|风景区$|国家公园$|国家森林公园$|国家级自然保护区$|世界遗产$|national park$", name)
    if scenic and role not in ("view","child","alias"):
        candidates.append((.82 if name.endswith("风景区") else .92, "具名风景区或保护地"))
    from landmarks import local_titles
    # A title alone never creates a visit. Require a mapped, in-city main POI.
    matched = role == "main" and place.name in local_titles(city)
    from discovery import rural
    from scenic import distance
    village = rural(city)
    local_km = distance(city,vars(place)) if village and role=="main" and city.get("latitude") is not None else None
    heritage = re.search("壁画|祠堂|古镇|古村|故居|古桥|古宅|古寺|牌坊|石窟|老街|书院|古道|宗祠|桥$|厅$|古城|文化遗产", name)
    landscape = re.search("瀑布|草原|峡谷|湿地|梯田|雪山|竹林|桦林|峰$|湖$|溪$|山谷|画廊$", name)
    if local_km is not None and local_km<=3 and (heritage or landscape) and not park:
        strength = .72 if name.endswith(("大桥","吊桥")) else .88
        candidates.append((strength, "镇村附近的自然或人文景观"))
    # Use verified provider metadata as a bounded alternative, never as a second vote.
    if role in ("main", "independent") and city.get("country_code") == "CN":
        tag = getattr(place, "keytag", None) or ""
        rating = getattr(place, "rating", None)
        grade = re.search(r"(?<![0-9A])([345])A(?:级|景区|$|[ ·,，])", tag.upper())
        if grade:
            candidates.append(({"3":.72,"4":.84,"5":.96}[grade[1]], "高德标签 "+grade[1]+"A"))
        if type(rating) in (int,float) and 4 < rating <= 5:
            candidates.append((.5 + (rating-4)*.2, f"高德评分 {rating:g}，评价数量未知"))
    if matched:
        candidates.append((1, "有地图位置的当地地标"))
    if has_parts and role == "main":
        candidates.append((.90, "有多个已定位游览点的景区主体"))
    if landmark:
        candidates.append((min(1, .6+landmark/100), "当地代表景点"))
    if featured:
        candidates.append((.88, "城市精选地标"))
    if known:
        candidates.append((.54 if park else .72, "有当地特色游览项目"))
    if buzz > 0:
        candidates.append((min(1, .5+buzz/50), info.get("label") or "有近期关注记录"))
    strength, why = max(candidates)
    raw = dict(local_km=local_km, matched_title=matched, has_parts=has_parts, landmark=landmark, buzz=buzz, featured=featured, activity=known, name=name)
    prominence = signal(weights["prominence"], raw, strength, why, "" if why else "缺代表性数据")

    content, label = .5, ""
    if re.search("停车场|售票处|游客中心|纪念品店|入口$|站前广场|社区公园|口袋公园|协会$|办事处$|管理处$|分公司$|店[)）]?$", name):
        content = 0
    elif role in ("view", "child", "alias") or place.id.startswith("idea-"):
        content = .15
    elif matched or (village and (heritage or landscape)):
        content, label = 1, "有明确的游览主题"
    elif re.search("遗址公园|遗址$|旧址$|广场$|陈列室$|小游园$|体验空间$",name) and not (known or landmark):
        content = .25
    elif park and not scenic:
        content = .35
    elif role == "independent" or known or scenic or has_parts:
        content, label = 1, "可独立游览"
    elif re.search("博物馆|美术馆|古城|古镇|历史街区|国家公园|museum|castle", name):
        content, label = .85, "有独立参观内容"
    elif place.category in ("雪山","山峰","冰川","区域"):
        content = .25
    quality = signal(weights["quality"], dict(role=role, category=place.category), content, label,
                     "缺内容依据" if content == .5 else "")
    return dict(prominence=prominence, quality=quality)


def slot(place, themes, match, photo, start, sun, hours, weights):
    tag, strength, why = match
    end = start + place.minutes
    rain = sun.get("rain")
    interest, label = .5, ""
    if tag and tag in themes:
        interest, label = min(1, .5+strength/90), f"{tag}偏好 · {why}"
    pick = shot(photo, start, end, sun) if photo and "摄影" in themes else None
    if pick and pick["score"]/52 > interest:
        interest, label = pick["score"]/52, "摄影偏好 · "+pick["label"]
    if "美食" in themes and re.search("民街|巴扎|小吃街|美食街|food market", place.name, re.I):
        interest, label = (1 if start <= 750 <= end or end >= 990 else .78), "美食偏好 · 探访当地小吃街区"
    raw = dict(tag=tag, strength=strength, photo=pick["score"] if pick else None, themes=sorted(themes))
    relevance = signal(weights["interest"], raw, interest, label, "" if themes else "未指定兴趣")

    bonus, advice = preference(place, start, end, sun)
    timing = .5 + bonus/40
    evidence = "适合当前游览时段" if bonus > 0 else ""
    if rain is not None and rain >= 65:
        timing += .4 if place.indoor else -.45
        evidence = "降雨概率较高，优先室内参观" if place.indoor else ""
    raw = dict(start=start, end=end, rain=rain, hours=hours, sunrise=sun.get("sunrise"), sunset=sun.get("sunset"))
    missing = [key for key in ("hours","rain","sunrise","sunset") if raw[key] is None]
    return dict(interest=relevance, timing=signal(weights["timing"], raw, timing, evidence, ",".join(missing))), advice


def route_signal(leg, detour, weights):
    minutes = detour if detour is not None else leg.get("minutes") if leg else None
    if minutes is None or (detour is None and leg.get("mode")=="交通待定"):
        return signal(weights["route"], None, .5, unknown="无已知相邻路段")
    raw = dict(minutes=minutes, detour=detour is not None,
               source="已有交通矩阵" if detour is not None else leg.get("source"))
    why = f"预计新增绕行约 {minutes} 分钟" if detour is not None else f"上站到此预计 {minutes} 分钟"
    return signal(weights["route"], raw, .8-minutes/100, why)


def diversity_signal(group, prior, recent, themed, weights, repeated_theme=False):
    repeats = prior.count(group)
    consecutive = bool(prior and prior[-1] == group)
    penalty = (.45*repeats + .3*consecutive + .3*recent + .65*repeated_theme) * (.5 if themed else 1)
    return signal(weights["diversity"], dict(repeats=repeats, consecutive=consecutive, recent=recent, repeated_theme=repeated_theme),
                  (1 if prior or recent else .5)-penalty, "与前一站体验不同" if prior and not consecutive else "")


def contextual_interest(part, first, shared, weights):
    """Mix explicit interests while preserving the user's single-theme tours."""
    value = part["normalized"]
    if first:
        value = max(.92, value)
    elif shared:
        value = .5 + (value-.5)*.55
    else:
        return part
    return signal(weights["interest"], dict(part["raw"], first=first, shared=shared),
                  value, part["evidence"])


def explain(parts):
    reasons = sorted((s for s in parts.values() if s["normalized"] > .5 and s["contribution"] > 0
                      and s["evidence"]), key=lambda s: -s["contribution"])
    return " · ".join(s["evidence"] for s in reasons[:2]) or "符合当前游览条件"
