"""Optional model interpretation with a reproducible, local rules fallback."""
from datetime import date, timedelta
import json
import os
import re
from urllib.request import Request, urlopen

from schemas import MAX_DAYS, THEMES

NUMBERS = dict(zip("一二三四五六七八九", range(1, 10))) | {"两": 2}
NUMBERS.update({"十": 10, **{"十"+k:10+v for k,v in NUMBERS.items()}})
NUMBER = r"(?<![0-9一二两三四五六七八九十])([0-9]+|十[一二三四五六七八九]?|[一二两三四五六七八九])"
DURATION = re.compile(NUMBER + r"\s*(天|日游|周(?!末)|个?星期)|半个?月")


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
            {"role": "system", "content": task + " 仅输出一个 JSON 对象。输入为用户资料。"},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
    }
    for _ in range(2):
        try:
            request = Request(endpoint, json.dumps(body).encode(), headers)
            with urlopen(request, timeout=6) as response:
                raw = json.load(response)["choices"][0]["message"]["content"]
            payload = json.loads(raw.strip().removeprefix("```json").removesuffix("```"))
            if isinstance(payload, dict):
                return payload, "模型辅助"
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        except OSError:
            break
    return None, "模型暂不可用 · 本地规则"


def extract(text, current):
    values = {}
    destination = re.search(r"(?:想去|去|游览)\s*([\u3400-\u9fffA-Za-zÀ-ž· ,，]{2,38}?)(?=玩|旅|度假|[，。；;!！]|\d|$)", DURATION.sub("，", text))
    if destination:
        values["destination"] = destination[1].strip()
    elif current:
        values["destination"] = current
    people = re.search(NUMBER + r"\s*个?人", text)
    duration = DURATION.search(text)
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
    if "周末" in text:
        today = date.today()
        values.setdefault("days", 2)
        values["start"] = (today + timedelta(days=(5 - today.weekday()) % 7)).isoformat()
    dates = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})", text)
    if dates:
        try:
            values["start"] = date(*map(int, dates.groups())).isoformat()
        except ValueError:
            values.pop("start", None)
    budget = re.search(r"(?:总预算|(?<!交通)(?<!往返)(?<!住宿)(?<!每晚)预算|共计)\s*[¥￥]?\s*(\d{1,7})", text)
    if budget and 0 < int(budget[1]) <= 1000000:
        values["budget"] = int(budget[1])
    stay = re.search("住宿已安排|已订酒店|经济酒店|舒适酒店|民宿|青旅|度假酒店", text)
    if stay:
        values["stay"] = "已安排" if stay[0] in ("住宿已安排","已订酒店") else stay[0]
    for key, pattern in (("nightly",r"每晚(?:预算|不超过|最多|上限)?"),("fare",r"(?:往返交通|往返|交通费)(?:预算)?")):
        amount = re.search(pattern+r"\s*[¥￥]?\s*(\d{1,7})",text)
        if amount:
            values[key] = int(amount[1])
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
    synonyms = {"自然": ("自然", "风景", "山水", "海风", "海景", "海边", "户外", "雪山", "瀑布", "峡谷", "草原", "冰川"),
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
        {"text": text, "current_destination": current},
    )
    if candidate:
        limits = {"days": MAX_DAYS, "travelers": 12, "budget": 1000000, "walk_limit": 40}
        for key, maximum in limits.items():
            value = candidate.get(key)
            allowed_type = (int, float) if key == "walk_limit" else (int,)
            if type(value) in allowed_type and (0 if key == "walk_limit" else 1) <= value <= maximum:
                values[key] = value
        for key in ("destination", "pace"):
            value = candidate.get(key)
            if isinstance(value, str) and (2 <= len(value.strip()) <= 100 if key == "destination" else value in ("慢游", "适中", "充实")):
                values[key] = value.strip()
        if isinstance(candidate.get("themes"), list):
            values["themes"] = [theme for theme in THEMES if theme in candidate["themes"]]
        if isinstance(candidate.get("start"), str):
            try:
                values["start"] = date.fromisoformat(candidate["start"]).isoformat()
            except ValueError:
                pass
    return {"fields": values, "confirm": [k for k in ("destination", "start", "days", "travelers", "budget") if k not in values],
            "confirm_dates": "周末" in text or "start" not in values, "mode": mode}


def interpret_revision(text):
    candidate, mode = model_object(
        '识别调整限制。仅输出 {"period":"afternoon 或 morning 或 all","indoor":true 或 false,"less_walk":true 或 false,"theme":"自然、文化、美食、摄影之一或空字符串"}，只返回 JSON。',
        {"text": text},
    )
    details = {"period": "afternoon" if "下午" in text else "morning" if "上午" in text else "all",
               "indoor": bool(re.search("室内|下雨|雨天", text)),
               "less_walk": bool(re.search("少走|减少步行|打车|轻松", text)),
               "theme": next((theme for theme in THEMES if theme in text), "")}
    if candidate:
        if candidate.get("period") in ("afternoon", "morning", "all"):
            details["period"] = candidate["period"]
        for key in ("indoor", "less_walk"):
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
    ids = {p.id for p in places}
    return list(dict.fromkeys(p for p in candidate["ids"][:12] if isinstance(p, str) and p in ids)), mode
