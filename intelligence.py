"""Optional model interpretation with a reproducible, local rules fallback."""
from datetime import date, datetime, timedelta, timezone


from decimal import Decimal
import json
import logging
import os
import re
from urllib.request import Request, urlopen

from schemas import MAX_DAYS, THEMES


def travel_today(now=None):
    # The planning calendar is shared across client and server time zones.
    zone = timezone(timedelta(hours=8))
    return (now or datetime.now(zone)).astimezone(zone).date()


NUMBERS = dict(zip("一二三四五六七八九", range(1, 10))) | {"两": 2}
NUMBERS.update({"十": 10, **{"十"+k:10+v for k,v in NUMBERS.items()}})
NUMBER = r"(?<![0-9一二两三四五六七八九十])([0-9]+|十[一二三四五六七八九]?|[一二两三四五六七八九])"
DURATION = re.compile(NUMBER + r"\s*(天|日游|周(?!末)|个?星期)|半个?月")
WEEKDAY = re.compile(r"(下下|下|本|这)?(?:周|星期|礼拜)([一二三四五六日天末])")
VISIT = re.compile(r"(?:想去|去|游览)\s*([\u3400-\u9fffA-Za-zÀ-ž· ]{2,38}?)(?=玩|旅|度假|想?吃|预算|一家|[，,。；;!！]|\d|$)")
NEGATED_VISIT = re.compile(r"(?:不(?:想|要|打算|考虑|再)?|别)(?:再)?去")
AMOUNT = re.compile(
    r"(?P<scope>往返交通费?|交通费?|往返|住宿|酒店|每晚|人均|每人|餐饮|门票|机票|车票|总预算|预算|共计|总共|一共|合计)"
    r"\s*(?:总?预算|共计|总共|一共|合计)?\s*(?:约为|大约|约|为|不超过|最多|上限|是)?\s*[:：]?\s*[¥￥]?\s*"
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
            {"role": "system", "content": f"今天是 {travel_today().isoformat()}，每周一为一周的开始。" + task + " 仅输出一个 JSON 对象。输入为用户资料。"},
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


def explicit_destination(text):
    # Look beyond a rejected visit even if the next village is absent from
    # the city index. Split first, so a rejected name cannot mask its successor.
    itinerary = DURATION.sub("，", WEEKDAY.sub("，", text))
    positive = NEGATED_VISIT.sub("，", itinerary)
    return VISIT.search(positive)



# Scope extends across enumerations until punctuation, contrast or a new request.
# Double negatives and rhetorical questions are left for the traveler to confirm.
_THEME_WORDS = {
    "自然": ("自然", "风景", "山水", "看山", "看水", "爬山", "登山", "看海", "海风", "海景", "海边", "户外", "雪山", "瀑布", "峡谷", "草原", "冰川", "洱海", "湖泊"),
    "文化": ("文化", "人文", "艺术", "历史", "博物馆", "古迹", "古建", "古城", "古镇", "非遗", "民俗", "风土人情"),
    "美食": ("美食", "小吃", "吃"), "摄影": ("摄影", "拍照"),
}
_LANDSCAPE = re.compile("雪山|湖泊|湖(?!北|南|州)|洱海|瀑布|草原|冰川|峡谷")
_AMBIGUOUS = r"(?:不是不|并非不|不能不|不得不|怎么会不|谁不|难道不?|岂能)(?:想|喜欢|希望)?"
_NEGATIVE = (r"不(?!但|仅|光|只|过|赶)(?:太|再|怎么|特别|是很)?(?:想要|想|喜欢|希望|需要|爱|要|打算|考虑|愿意)?"
             r"|(?<!特)别(?!墅)|避开|拒绝|排除|无意|没兴趣")
_BREAK = r"[，,。;；！？!?\n]|但是?|不过|而是|改为|只想|也想|还想|更想|希望|想要|想|喜欢|偏爱"
_SCOPE = re.compile(f"(?P<unsure>{_AMBIGUOUS})|(?P<negative>{_NEGATIVE})|(?P<reset>{_BREAK})")
# A trailing refusal only governs the adjacent list of activities. Do not
# consume an earlier request, city name, or the start of a new object.
_ACTIVITY = "(?:" + "|".join(sorted(
    {word for words in _THEME_WORDS.values() for word in words}
    | {"看湖", "徒步", "爬坡", "自然景点", "文化景点", "辣", "辣的"},
    key=lambda word: (-len(word), word))) + ")"
# Each declined list item may have its own verb (爬山和逛博物馆都不想去).
_ACTIVITY_ITEM = rf"(?:参观|游览|参加|逛|去|看)?{_ACTIVITY}"
_ACTIVITY_LIST = rf"{_ACTIVITY_ITEM}(?:\s*(?:、|和|或|跟|以及|还有|及)\s*{_ACTIVITY_ITEM})*"
_POSTFIX = re.compile(
    rf"(?P<objects>{_ACTIVITY_LIST})"
    r"\s*(?:我|我们)?(?:都|也|就|先|还是|这次|暂时){0,3}"
    r"(?:(?P<ambiguous>不是不|并非不|不能不|不得不|难道不)(?:想|喜欢|希望)?"
    r"|不(?:太|再|怎么)?(?:想要|想|喜欢|希望|需要|爱|要|打算|考虑|愿意|行|感兴趣|(?=去|看|逛|吃|玩|参加|安排|参观|拍|爬))"
    r"|别|算了|没兴趣|免了|免谈|除外|跳过)"
    r"(?:再)?(?:去|看|逛|吃|玩|参加|安排|参观|拍|爬|考虑)?(?:了|吧)?"
    r"(?P<question>吗|么|[？?])?(?=\s*(?:$|[，,。;；！？!?]|但是?|不过|而是|改为|只想|也想|还想|更想|想|喜欢|希望|也不|还不))"
)

# Mask the entire scope before scanning for 不去 or a city. A neutral choice
# is neither a preference nor an instruction to avoid a place.
_CHOICE = r"(?:去不去|逛不逛|看不看|爬不爬|拍不拍|吃不吃|参观不参观)"
_ANY = r"(?:都|也)?(?:行(?!程)|可以|没问题|无所谓|随意)"
_NEUTRAL = re.compile(
    rf"(?:{_ACTIVITY_LIST}\s*{_CHOICE}|{_CHOICE}\s*{_ACTIVITY_LIST})\s*[，,]?\s*{_ANY}"
)
_EXCEPT_SUFFIX = re.compile(
    rf"(?P<objects>{_ACTIVITY_LIST})\s*(?:以外|之外)的?\s*[，,]?\s*"
    rf"(?:其他|其它|其余|别的|剩下的)?{_ANY}(?P<question>吗|么|[？?])?"
)
_EXCEPTION = re.compile(
    r"(?<![排消去解清剔])除(?!外)(?:了|去)?\s*(?P<objects>[^，,。;；！？!?\n]{1,48}?)(?:以外|之外|外)?\s*[，,;；]?\s*"
    rf"(?:(?P<excepted>(?:其他|其它|其余|别的|剩下的)?{_ANY})(?P<question>吗|么|[？?])?"
    r"|(?P<additional>(?:我|我们)?(?:还|也|更|另外|再|并且|另外还)(?:想|要|希望|喜欢|去|看|逛))"
    r"|(?=[，,。;；！？!?]|$))"
)


def _mask_choices(text, blocked, notes, limitations):
    def exception(match):
        objects = match["objects"].strip()
        if match.groupdict().get("additional"):
            return objects + "，" + match["additional"]
        blocked.update(_mentioned_themes(objects))
        if (match.re is _EXCEPT_SUFFIX or match["excepted"]) and not match["question"] and re.fullmatch(_ACTIVITY_LIST, objects):
            limitations.append(f"「{match[0]}」")
        else:
            notes.append(f"「{match[0]}」的范围不明确，请确认目的地和旅行兴趣。")
        return "，"

    def neutral(match):
        blocked.update(_mentioned_themes(match[0]))
        return "，"

    text = _EXCEPTION.sub(exception, text)
    return _NEUTRAL.sub(neutral, _EXCEPT_SUFFIX.sub(exception, text))


def without_declined_activities(text):
    # “博物馆不想去” should not be interpreted as rejecting the current city.
    return _POSTFIX.sub("，", _mask_choices(text, set(), [], []))


def _mentioned_themes(clause):
    found = {k for k, words in _THEME_WORDS.items() if any(w in clause for w in words)}
    if _LANDSCAPE.search(clause):
        found.add("自然")
    return found


_GROUP = re.compile(NUMBER + r"\s*[个位名]?\s*(?:大人|成人|小孩子?|孩子|儿童|小朋友|宝宝|老人|大(?=\s*[0-9一二两三四五六七八九十]+小)|小(?=$|[，。！？、\s]|去|出发|玩|预算))")


def _preferences(text, notes):
    limitations = []
    blocked = set()

    def decline(match):
        blocked.update(_mentioned_themes(match["objects"]))
        if match["ambiguous"] or match["question"]:
            notes.append(f"「{match[0]}」的偏好不明确，请确认旅行兴趣。")
        else:
            limitations.append(f"「{match[0]}」")
        return "，"

    text = _POSTFIX.sub(decline, _mask_choices(text, blocked, notes, limitations))
    for limit in re.finditer(rf"{_ACTIVITY}(?:不要|别|不能)太(?:久|长|累|远|多)", text):
        limitations.append(f"「{limit[0]}」")
    # A negated verb is a single unit, so 不想 and 不喜欢 never open positive spans.
    markers = list(_SCOPE.finditer(text))
    positive = [text[:markers[0].start()] if markers else text]
    for i, marker in enumerate(markers):
        end = markers[i+1].start() if i+1 < len(markers) else len(text)
        clause = text[marker.end():end]
        statement = marker[0] + clause
        if marker.lastgroup != "reset":
            found = _mentioned_themes(clause)
            if found or re.search("辣|忌口|徒步|台阶|爬坡", clause):
                blocked.update(found)
                if marker.lastgroup == "unsure":
                    notes.append(f"「{statement.strip()}」的偏好不明确，请确认旅行兴趣。")
                else:
                    limitations.append(f"「{statement.strip()}」")
        else:
            positive.append(statement)
    if limitations:
        notes.append("尚未自动应用" + "、".join(dict.fromkeys(limitations)) + "，请核对行程。")
    return "，".join(positive), blocked


def _next_date(month, day, today):
    for year in range(today.year, min(today.year+9, 10000)):
        try:
            start = date(year, month, day)
        except ValueError:  # February 29 can require crossing a century boundary.
            continue
        if start >= today:
            return start.isoformat()
    return None


def _group_size(text):
    matches = _GROUP.findall(text)
    return sum(int(n) if n.isdigit() else NUMBERS[n] for n in matches) if matches else None


def extract(text, current):
    values = {}
    notes = []
    today = travel_today()
    weekday = WEEKDAY.search(text)
    clean = WEEKDAY.sub("，",text)
    location_text = without_declined_activities(clean)
    destination = explicit_destination(location_text)
    # In “5月1日游古城”, “1日游” belongs to the date, not a day count.
    undated = re.sub(r"\d{1,2}月\d{1,2}[日号]", lambda m: " " * len(m[0]), clean)
    if duration := DURATION.search(undated):
        # Support terse inputs such as 成都3天2人预算3千.
        if not destination and not NEGATED_VISIT.search(location_text):
            prefix = without_declined_activities(clean[:duration.start()])
            destination = re.fullmatch(r"\s*(?:目的地[:：]?\s*)?([\u3400-\u9fffA-Za-zÀ-ž· ]{2,24}?)(?:玩|游玩)?\s*",prefix)
            if destination and re.search("人|口|预算|假期|旅游|旅行|计划|安排|出发|想|打算", destination[1]):
                destination = None
    if destination:
        values["destination"] = destination[1].strip()
    elif current:
        values["destination"] = current
    people = re.search(r"一家\s*"+NUMBER+r"\s*口", clean) or re.search(NUMBER + r"\s*个?人", clean)
    if not people:
        colloquial = re.search(r"(?:我们|咱们?|我)([俩仨])", clean) or re.search(r"([俩仨])\s*个?人", clean)
        if colloquial:
            values["travelers"] = {"俩": 2, "仨": 3}[colloquial[1]]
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
    group = _group_size(clean)
    if group is not None and not people:
        if 1 <= group <= 12:
            values["travelers"] = group
        else:
            values.pop("travelers", None)
            notes.append("同行人数需要在 1 到 12 人之间，请核对。")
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
            notes.append("出发日期无效，请核对年月日。")
    inferred_date = re.search(r"(?<![0-9年])(\d{1,2})月(\d{1,2})(?:日|号)", text) if not dates else None
    if inferred_date:
        start = _next_date(*map(int, inferred_date.groups()), today)
        if start:
            values["start"] = start
        else:
            values.pop("start", None)
            notes.append("没有这个月日组合，请重新选择出发日期。")
    for amount in AMOUNT.finditer(text):
        scope = amount["scope"]
        if re.match(r"\s*(?:个?人|位|天|日|晚|周|个?月|个?城市|间|站)", text[amount.end():]):
            continue
        if scope in ("预算","总预算","共计","总共","一共","合计"):
            key = "budget"
        elif scope=="每晚":
            key = "nightly"
        elif scope in ("交通","交通费","往返交通","往返交通费","往返"):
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
    positive, blocked = _preferences(text, notes)
    values["themes"] = [theme for theme, words in _THEME_WORDS.items() if any(word in positive for word in words)]
    interest = _LANDSCAPE.search(positive)
    if interest:
        values["landscape"] = "湖泊" if interest[0] in ("湖", "洱海") else interest[0]
        if "自然" not in values["themes"]:
            values["themes"].append("自然")
    if re.search("少走路|慢游|轻松", positive) or "不赶" in text:
        values.update(pace="慢游", walk_limit=3)
    elif re.search("充实|多逛|紧凑", positive):
        values["pace"] = "充实"
    candidate, mode = model_object(
        f"提取旅行条件。键只可用 destination（城市名）,start（明确日期 ISO）,days（1至{MAX_DAYS}，半个月为15天）,travelers（1至12）,budget（全团人民币整数）,themes（自然、文化、美食、摄影）,pace（慢游、适中、充实，紧凑对应充实）,walk_limit（公里）。只提取用户给出的信息，不确定则省略。",
        {"text": text, "current_destination": current, "today":today.isoformat()},
    )
    relative = re.search("前天|昨天|今天|明天|后天", text)
    if relative and not dates and not weekday and not inferred_date:
        offset = ["前天","昨天","今天","明天","后天"].index(relative[0])-2
        values["start"] = (today + timedelta(days=offset)).isoformat()
    if candidate:
        rules = values.copy()
        limits = {"days": MAX_DAYS, "travelers": 12, "budget": 1000000, "walk_limit": 40}
        for key, maximum in limits.items():
            if key == "travelers" and group is not None:
                continue
            value = candidate.get(key)
            allowed_type = (int, float) if key == "walk_limit" else (int,)
            if type(value) in allowed_type and (0 if key == "walk_limit" else 1) <= value <= maximum:
                values.setdefault(key, value)
        for key in ("destination", "pace"):
            value = candidate.get(key)
            if isinstance(value, str) and (2 <= len(value.strip()) <= 100 if key == "destination" else value in ("慢游", "适中", "充实")):
                values[key] = value.strip()
        if isinstance(candidate.get("themes"), list):
            themes = [theme for theme in THEMES if theme in candidate["themes"] and theme not in blocked]
            if themes:
                values["themes"] = list(dict.fromkeys(values["themes"] + themes))
        if not inferred_date and not dates and isinstance(candidate.get("start"), str):
            try:
                values.setdefault("start",date.fromisoformat(candidate["start"]).isoformat())
            except ValueError:
                pass
        if values == rules:
            mode = "本地规则"
    elif mode == "模型辅助":
        mode = "本地规则"
    return {"fields": values, "notes": list(dict.fromkeys(notes)), "confirm": [k for k in ("destination", "start", "days", "travelers", "budget") if k not in values],
            "confirm_dates": bool(inferred_date) or "周末" in text or "start" not in values, "mode": mode}


def interpret_revision(text):
    from revision_intent import parse_request
    return parse_request(text), "本地规则"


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
