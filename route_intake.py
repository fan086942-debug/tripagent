"""Only propose a route when the traveler names several visits."""
import re

from intelligence import extract, NUMBERS, NUMBER
from multi_intent import detect_intent

_LENGTH = re.compile(r"(?:市)?\s*(?:游玩|玩|停留|待|逛|游)?\s*" + NUMBER + r"\s*天")
_MODE = re.compile(r"(高铁|火车|飞机|自驾|大巴|开车)(?:去|到|前往|至)?$")


def suggest_stops(text, intent, total=None):
    # Use the same normalization as detect_intent, including spaced province names.
    text = re.sub(r"\s+", "", text)
    names = intent["cities"]
    sides = intent["side_trips"]
    # Only treat trailing durations as per-city when two or more are specified.
    lengths, modes = {}, {}
    for name in names:
        # A city may be named as both an endpoint and a separate visit.
        mentions = list(re.finditer(re.escape(name), text))
        hit = next((m for m in mentions if _LENGTH.match(text[m.end():])), mentions[0])
        before, after = text[:hit.start()], text[hit.end():]
        match = _LENGTH.match(after)
        if match:
            n = int(match[1]) if match[1].isdigit() else NUMBERS[match[1]]
            if n:
                lengths[name] = n
        mode = _MODE.search(before.rstrip())
        modes[name] = ("自驾" if mode[1]=="开车" else mode[1]) if mode else "智能推荐"
    if total and re.search(r"(?:各|每(?:个)?城市|每站)(?:玩|游玩|停留|待)?\s*"+NUMBER+r"\s*天", text):
        lengths = dict.fromkeys(names,total)
    if len(lengths)<2:
        lengths.clear()
    days = [lengths.get(name, 1) for name in names]
    requested = total or sum(days)+sum(name not in sides for name in names)
    if lengths:
        requested = sum(days)
    while sum(days)<requested:
        # Keep side visits short and distribute remaining days across main stops.
        index = min(range(len(days)), key=lambda i:(names[i] in sides, days[i], i))
        days[index]+=1
    return [dict(city=name, days=days[i], transport=modes[name] if i else "智能推荐")
            for i,name in enumerate(names)]


def route_intake(text, current=""):
    result = extract(text, current)
    intent = detect_intent(text)
    fields = result["fields"]
    kind = intent["kind"]
    if current or (kind in ("single","unknown") and not (intent["origin"] or intent["return_to"])):
        return result
    if intent["origin"] and re.search(r"往返\s*"+NUMBER+r"\s*天",text):
        intent["return_to"] = intent["return_to"] or intent["origin"]
        if not re.search(r"交通费|往返[^，,。]*元",text):
            fields.pop("fare",None)
    if kind=="single" and intent["origin"]:
        detailed=fields.get("destination","")
        if detailed.startswith(intent["cities"][0]) and detailed.endswith(("区","县","乡","镇","村","寨","街道")):
            intent["cities"]=[detailed]
    if kind=="unknown" and intent["origin"]:
        # The original extractor also handles villages and landmarks outside the city index.
        other = fields.get("destination","")
        if other and other not in (intent["origin"], intent["return_to"]) and not other.startswith(("回","返")):
            intent.update(kind="single",cities=[other])
            kind="single"
    result["route"] = intent
    for role in ("origin","return_to"):
        if intent[role]:
            fields[role]=intent[role]
    if kind in ("multi","single","region"):
        fields["destination"] = intent["cities"][0]
    else:
        fields.pop("destination", None)
    if kind == "multi":
        stops = suggest_stops(text, intent, fields.get("days"))
        total = sum(s["days"] for s in stops)
        if total>15 or (fields.get("days",total)<len(stops) and total==len(stops)):
            intent["warning"] = "每座城市至少需要一天，全程最多 15 天。请调整天数或减少城市。"
        # A mode mentioned only between visits is not the outbound journey.
        for stop in stops[1:]:
            mode = stop["transport"]
            if fields.get("arrival")==mode and text.count(mode)==1:
                fields.pop("arrival")
        if "自驾" in text and not re.search("高铁|火车|飞机|大巴",text):
            for stop in stops[1:]:
                stop["transport"]="自驾"
        fields.update(stops=stops, days=total)
    result["confirm"] = [key for key in ("destination","start","days","travelers","budget") if key not in fields]
    return result
