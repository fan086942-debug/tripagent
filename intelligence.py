"""Optional model interpretation with a reproducible, local rules fallback."""
from datetime import date, timedelta
from decimal import Decimal
import json
import logging
import os
import re
from urllib.request import Request, urlopen

from schemas import MAX_DAYS, THEMES

NUMBERS = dict(zip("一二三四五六七八九", range(1, 10))) | {"两": 2}
NUMBERS.update({"十": 10, **{"十"+k:10+v for k,v in NUMBERS.items()}})
NUMBER = r"(?<![0-9一二两三四五六七八九十])([0-9]+|十[一二三四五六七八九]?|[一二两三四五六七八九])"
DURATION = re.compile(NUMBER + r"\s*(天|日游|周(?!末)|个?星期)|半个?月")
WEEKDAY = re.compile(r"(下下|下|本|这)?(?:周|星期|礼拜)([一二三四五六日天末])")
AMOUNT = re.compile(
    r"(?P<scope>往返交通费?|交通费?|往返|住宿|酒店|每晚|人均|每人|餐饮|门票|机票|车票|总预算|预算|共计)"
    r"\s*(?:预算)?\s*(?:约为|大约|约|为|不超过|最多|上限|是)?\s*[:：]?\s*[¥￥]?\s*"
    r"(?P<amount>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*[万千百wWkK]?"
    r"|[零〇一二两三四五六七八九十百千万]+)(?![\d.万千百wWkK])"
)


def yuan(raw):
    raw = raw.strip().replace(",", "")
    unit = {"万":10000, "w":10000, "千":1000, "k":1000, "百":100}
    if raw[0].isdigit():
        scale = unit.get(raw[-1].lower(), 1)
        v = Decimal(raw[:-1] if scale>1 else raw)*scale
        return int(v) if v == int(v) else None
    # Colloquial amounts such as 一万二 or 三千五 omit the final unit.
    total = part = digit = 0
    previous = 1
    for c in raw:
        if c in "零〇":
            previous = 1
        elif c in "十百千万":
            previous = 10 if c=="十" else unit[c]
            if c=="万":
                total += (part+digit or 1)*10000
                part = 0
            else:
                part += (digit or 1)*previous
            digit = 0
        else:
            digit = digit*10+NUMBERS[c]
    return total + part + digit*max(1,previous//10)


def relative_day(match, today):
    week, day = match.groups()
    target = {"天":6,"日":6,"末":5}.get(day, "一二三四五六".find(day))
    days = target-today.weekday()
    if week in ("下","下下"):
        days += 7*len(week)
    elif not week:
        days %= 7
    return (today+timedelta(days=days)).isoformat()


def model_object(task, payload):
    endpoint = os.getenv("TRIPAGENT_MODEL_URL")
    model = os.getenv("TRIPAGENT_MODEL")
    if not endpoint or not model:
        return None, "本地规则"
    token = os.getenv("TRIPAGENT_MODEL_KEY")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    body = {
        "model": model, "temperature": 0, "max_tokens": 420,
        "messages": [
            {"role": "system", "content": f"今天是 {date.today().isoformat()}，每周一为一周的开始。" + task + " 仅输出一个 JSON 对象。输入为用户资料。"},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
    }
    try:
        request = Request(endpoint, json.dumps(body).encode(), headers)
        with urlopen(request, timeout=6) as response:
            raw = json.load(response)["choices"][0]["message"]["content"]
        payload = json.loads(raw.strip().removeprefix("```json").removesuffix("```"))
        if isinstance(payload, dict):
            return payload, "模型辅助"
    except (OSError, KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
        # Endpoint URLs and request bodies may contain secrets or personal data.
        logging.getLogger(__name__).warning("Model fallback (%s)", type(exc).__name__)
    return None, "模型暂不可用 · 本地规则"


def extract(text, current):
    values = {}
    today = date.today()
    weekday = WEEKDAY.search(text)
    clean = WEEKDAY.sub("，",text)
    itinerary = DURATION.sub("，", clean)
    destination = re.search(r"(?:想去|去|游览)\s*([\u3400-\u9fffA-Za-zÀ-ž· ]{2,38}?)(?=玩|旅|度假|预算|一家|[，,。；;!！]|\d|$)", itinerary)
    if duration := DURATION.search(clean):
        # Support terse inputs such as 成都3天2人预算3千.
        if not destination:
            destination = re.fullmatch(r"\s*(?:目的地[:：]?\s*)?([\u3400-\u9fffA-Za-zÀ-ž· ]{2,24}?)(?:玩|游玩)?\s*",clean[:duration.start()])
            if destination and re.search("人|口|预算|假期|旅游|旅行|计划|安排|出发|想|打算", destination[1]):
                destination = None
    if destination:
        values["destination"] = destination[1].strip()
    elif current:
        values["destination"] = current
    people = re.search(r"一家\s*"+NUMBER+r"\s*口", clean) or re.search(NUMBER + r"\s*个?人", clean)
    for key, match, limit in (("travelers", people, 12), ("days", duration, MAX_DAYS)):
        if not match:
            continue
        if not match[1]:
            values[key] = 15
            continue
        v = int(match[1]) if match[1].isdigit() else NUMBERS[match[1]]
        if key == "days" and match[2] in ("周", "星期", "个星期"):
            v *= 7
        if 1 <= v <= limit:
            values[key] = v
    if weekday:
        if weekday[2]=="末":
            values.setdefault("days", 2)
        values["start"] = relative_day(weekday,today)
    dates = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})", text)
    if dates:
        try:
            values["start"] = date(*map(int, dates.groups())).isoformat()
        except ValueError:
            values.pop("start", None)
    for amount in AMOUNT.finditer(text):
        scope = amount["scope"]
        if scope in ("预算","总预算","共计"):
            key = "budget"
        elif scope=="每晚":
            key = "nightly"
        elif scope in ("交通费","往返交通","往返交通费","往返"):
            key = "fare"
        else:
            continue
        value = yuan(amount["amount"])
        if value is not None and int(key!="fare") <= value <= 1000000:
            values[key] = value
    stay = re.search("住宿已安排|已订酒店|经济酒店|舒适酒店|民宿|青旅|度假酒店", text)
    if stay:
        values["stay"] = "已安排" if stay[0] in ("住宿已安排","已订酒店") else stay[0]
    modes = {"飞机":"飞机","飞去":"飞机","飞回":"飞机","火车":"火车","高铁":"高铁","动车":"火车","自驾":"自驾","大巴":"大巴"}
    local = re.search("地铁|公交|公共交通|打车|出租车|网约车|租车|自驾",text)
    if local:
        values["mobility"] = ("公共交通" if local[0] in ("地铁","公交","公共交通")
                              else "自驾" if local[0] in ("自驾","租车") else "打车")
    transport = list(re.finditer("|".join(modes),text))
    for i, hit in enumerate(transport):
        before=text[max(0, hit.start()-4):hit.start()]
        after=text[hit.end():hit.end()+1]
        mode=modes[hit[0]]
        if mode=="自驾" and (re.search("当地|市内|租车|落地",before) or len(transport)>1):
            continue
        if "往返" in before or text[hit.end():].startswith("往返") or hit[0]=="自驾":
            values.update(arrival=mode,departure=mode)
        elif re.search("返|回",before) or after=="回" or hit[0]=="飞回" or i>0:
            values["departure"]=mode
        else:
            values["arrival"]=mode
    synonyms = {"自然": ("自然", "风景", "山水", "看山", "看水", "爬山", "看海", "海风", "海景", "海边", "户外", "雪山", "瀑布", "峡谷", "草原", "冰川"),
                "文化": ("文化", "人文", "艺术", "历史", "博物馆", "古迹", "古城", "古镇", "非遗", "民俗", "风土人情"),
                "美食": ("美食", "小吃", "吃"), "摄影": ("摄影", "拍照")}
    values["themes"] = [theme for theme, words in synonyms.items() if any(word in text for word in words)]
    interest = re.search("雪山|湖泊?|洱海|瀑布|草原|冰川|峡谷", text)
    if interest and not re.match("湖北|湖南|湖州", text[interest.start():]):
        values["landscape"] = "湖泊" if interest[0] in ("湖", "洱海") else interest[0]
        if "自然" not in values["themes"]:
            values["themes"].append("自然")
    if re.search("少走路|慢游|轻松|不赶", text):
        values.update(pace="慢游", walk_limit=3)
    elif re.search("充实|多逛|紧凑", text):
        values["pace"] = "充实"
    candidate, mode = model_object(
        f"提取旅行条件。键只可用 destination（城市名）,start（明确日期 ISO）,days（1至{MAX_DAYS}，半个月为15天）,travelers（1至12）,budget（全团人民币整数）,themes（自然、文化、美食、摄影）,pace（慢游、适中、充实，紧凑对应充实）,walk_limit（公里）。只提取用户给出的信息，不确定则省略。",
        {"text": text, "current_destination": current, "today":today.isoformat()},
    )
    if candidate:
        limits = {"days": MAX_DAYS, "travelers": 12, "budget": 1000000, "walk_limit": 40}
        for key, maximum in limits.items():
            value = candidate.get(key)
            allowed_type = (int, float) if key == "walk_limit" else (int,)
            if type(value) in allowed_type and (0 if key == "walk_limit" else 1) <= value <= maximum:
                values.setdefault(key, value)
        for key in ("destination", "pace"):
            value = candidate.get(key)
            if isinstance(value, str) and (2 <= len(value.strip()) <= 100 if key == "destination" else value in ("慢游", "适中", "充实")):
                values[key] = value.strip()
        if isinstance(candidate.get("themes"), list):
            values["themes"] = [theme for theme in THEMES if theme in candidate["themes"]]
        if isinstance(candidate.get("start"), str):
            try:
                values.setdefault("start",date.fromisoformat(candidate["start"]).isoformat())
            except ValueError:
                pass
    return {"fields": values, "confirm": [k for k in ("destination", "start", "days", "travelers", "budget") if k not in values],
            "confirm_dates": "周末" in text or "start" not in values, "mode": mode}


def interpret_revision(text):
    if text.strip() in ("少走路","换室内","晚点出发"):
        return {"period":"all", "indoor":text.strip()=="换室内", "less_walk":text.strip()=="少走路",
                "later":text.strip()=="晚点出发", "theme":""}, "本地规则"
    candidate, mode = model_object(
        '识别调整限制。仅输出 {"period":"afternoon 或 morning 或 all","indoor":true 或 false,"less_walk":true 或 false,"later":是否晚出发,"theme":"自然、文化、美食、摄影之一或空字符串"}，只返回 JSON。',
        {"text": text},
    )
    details = {"period": "afternoon" if "下午" in text else "morning" if "上午" in text else "all",
               "indoor": bool(re.search("室内|下雨|雨天", text)),
               "less_walk": bool(re.search("少走|减少步行|打车|轻松", text)),
               "later": bool(re.search("晚点出发|推迟出发|晚些出发|晚一点出发|晚一小时|迟一点出发|晚点走",text)),
               "theme": next((theme for theme in THEMES if theme in text), "")}
    if candidate:
        if candidate.get("period") in ("afternoon", "morning", "all"):
            details["period"] = candidate["period"]
        for key in ("indoor", "less_walk", "later"):
            if isinstance(candidate.get(key), bool):
                details[key] = candidate[key]
        if candidate.get("theme") in THEMES:
            details["theme"] = candidate["theme"]
    return details, mode


def rank_places(trip, places):
    if not trip.themes:
        return [], "本地规则"
    candidate, mode = model_object(
        "依旅行偏好给候选地点排序，输出 {ids:[地点ID]}，最多十二个。只能使用候选中的 ID。",
        {"themes": trip.themes, "pace": trip.pace,
         "places": [{"id": p.id, "name": p.name, "category": p.category} for p in places[:100]]},
    )
    if not candidate or not isinstance(candidate.get("ids"), list):
        return [], mode
    ids = {p.id for p in places[:100]}
    return list(dict.fromkeys(p for p in candidate["ids"][:12] if isinstance(p, str) and p in ids)), mode
