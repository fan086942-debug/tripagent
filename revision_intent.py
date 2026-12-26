"""Conservative parsing and pure preflight checks for saved-itinerary edits."""
import re
from copy import deepcopy


class Clarification(ValueError):
    """A user decision is needed before a preview can be safely generated."""


PERIOD = {"上午":"morning", "早上":"morning", "下午":"afternoon", "全天":"all"}
ASK = "想调整哪一项？请说明时段和改法，例如「上午换室内」，或指定午餐、晚餐换店。"


def parse_request(text):
    raw = re.sub(r"\s+", "", text).strip("，。！？!?,")
    raw = re.sub(r"^(?:请|麻烦)?(?:帮我|把)?(?:只)?", "", raw)
    intent = dict(period="all", indoor=False, outdoor=False, less_walk=False, later=False, theme="")
    pair = re.fullmatch(r"(?:不想去|不去|不要去)([^，,。；;]+?)了?[，,。；;]?(?:改去|改成去|换成|换去|去)([^，,。；;]+)", raw)
    if pair:
        return dict(intent, source=pair[1], target=pair[2])
    protected = set()
    clauses = []
    raw = re.sub(r"(别动|不变|不动|保留|不调整)(?=上午|下午|早上)",r"\1，",raw)
    for clause in re.split("[，,。；;]", raw):
        if not clause:
            continue
        keep = re.fullmatch(r"(上午|下午|早上|全天|其他|其它|其余|午餐|晚餐)(?:的?安排)?(?:都)?(?:别动|不变|不动|保留|不调整|不要动|保持不变)",clause)
        if keep:
            protected.add(PERIOD.get(keep[1],keep[1]))
        else:
            clauses.append(clause)
    if len(clauses)!=1:
        raise Clarification(ASK)
    change = clauses[0]
    meal = re.fullmatch(r"(午饭|中饭|午餐|中午|晚餐|晚饭)(?:想)?换(?:一|另|另一)?(?:家|个|间)(?:店|饭店|餐馆|餐厅)?",change)
    if meal:
        lunch = meal[1].startswith(("中","午"))
        if ("午餐" if lunch else "晚餐") in protected or "all" in protected:
            raise Clarification("这顿饭同时要求保留和更换，要换哪一餐？")
        return dict(intent, period="lunch" if lunch else "dinner", meal=True)
    if re.fullmatch(r"换(?:一|另|另一)?(?:家|个|间)(?:店|饭店|餐馆|餐厅)?",change):
        raise Clarification("要更换午餐还是晚餐的餐馆？")
    period = re.match(r"(上午|下午|早上|全天)(?:的?安排)?",change)
    if period:
        intent["period"] = PERIOD[period[1]]
        change=change[period.end():]
    if "all" in protected or intent["period"] in protected or (not period and protected & {"morning","afternoon"}):
        raise Clarification("要保留哪个时段、调整哪个时段？请只指定希望改动的时段。")
    scene = re.fullmatch(r"(不要|不去|排除|避开|换成|改成|改为|换为|换到|换|改|去|想去)?(室内|室外|户外)的?(?:景点|活动|项目|地方)?",change)
    if scene:
        negative=scene[1] in ("不要","不去","排除","避开")
        indoor=(scene[2]=="室内") != negative
        return dict(intent, indoor=indoor, outdoor=not indoor, needs_scope=negative and not period)
    if not period and not protected and change in ("晚点出发","推迟出发","晚些出发","晚一点出发","晚一小时","迟一点出发","晚点走"):
        return dict(intent,later=True)
    if change in ("少走路","少走点路","少走一点","减少步行","减少步行距离"):
        return dict(intent,less_walk=True)
    if period and change in ("换个地方","换一个地方","换个景点","换景点"):
        return dict(intent, single=True)
    raise Clarification(ASK)


def meal_refs(plan,day):
    """Get the visible meal including the saved hotel's dinner override."""
    lunch = next((i for i in day["items"] if i["period"]=="lunch"),None)
    stay = plan.get("stay_plan",{})
    index = day["day"]-1
    for segment in plan.get("segments",[]):
        if segment["start_day"]<=day["day"]<segment["start_day"]+segment["days"]:
            stay=segment["stay"]
            index=day["day"]-segment["start_day"]
            break
    choices=stay.get("options",[])
    dinners=choices[stay["selected"]].get("dinners",[]) if choices else []
    return lunch, dinners[index] if index<len(dinners) else day.get("dinner")


def validate_request(text,base,day,locks):
    intent=parse_request(text)
    if intent.get("needs_scope"):
        raise Clarification("要避开哪一段的室内或室外活动？请选择上午、下午或全天。")
    if not 1 <= day <= len(base["days"]):
        raise Clarification("要修改行程中的哪一天？")
    target=base["days"][day-1]
    items=target["items"]
    if set(locks)-{i["key"] for d in base["days"] for i in d["items"]}:
        raise Clarification("锁定的活动已失效，重新打开行程后再试？")
    if intent.get("meal"):
        lunch, dinner=meal_refs(base,target)
        if intent["period"]=="lunch":
            if lunch and lunch["key"] in locks:
                raise Clarification("午餐已锁定，是否先解除锁定？")
            food=lunch.get("food") if lunch else target.get("lunch")
            if lunch and not lunch["place"]["id"].startswith("meal-"):
                return dict(intent, fixed_meal=lunch["key"])
        else:
            food=dinner
        current=((food or {}).get("recommended") or {}).get("name")
        options=[r for r in (food or {}).get("matches",[]) if r.get("name") and r["name"]!=current]
        if not options:
            raise Clarification("这顿餐没有其他符合时间和路线的餐馆，已保留原行程。要改另一餐吗？")
        return dict(intent, pick=options[0])
    if intent["later"]:
        if items[0]["key"] in locks:
            raise Clarification("首站已锁定，已保留原行程。是否先解除锁定？")
        return intent
    if target.get("outing"):
        raise Clarification("周边一日游包含往返交通，无法单独替换一站。要改其他日期吗？")
    candidates=[i for i in items if i["period"]!="lunch" and not i.get("flexible")
                and intent["period"] in ("all",i["period"])]
    if "source" in intent:
        candidates=[i for i in candidates if i["place"]["name"]==intent["source"]]
        if len(candidates)!=1:
            raise Clarification("当天无法唯一匹配原景点，能核对日期和景点全名吗？")
        catalog=base["catalog"]
        for segment,local in zip(base.get("segments",[]),catalog):
            if segment["start_day"]<=day<segment["start_day"]+segment["days"]:
                catalog=local["places"]
                break
        options=[p for p in catalog if p["name"]==intent["target"] and p["theme"]!="美食"
                 and not p["id"].startswith(("flex-","idea-"))]
        if len(options)!=1 or options[0]["id"]==candidates[0]["place"]["id"]:
            raise Clarification("本城候选中没有唯一可替换的景点，能提供其他景点全名吗？")
        intent["target_id"]=options[0]["id"]
    if intent["indoor"] or intent["outdoor"]:
        candidates=[i for i in candidates if i["place"]["indoor"]!=intent["indoor"]]
    keys=[i["key"] for i in candidates if i["key"] not in locks]
    if not keys:
        raise Clarification("该时段没有需要替换的未锁定景点，已保留原行程。要换个时段吗？")
    return dict(intent,keys=keys[-1:] if intent.get("single") else keys)


def preview_meal(base, revision, intent):
    result=deepcopy(base)
    day=result["days"][revision.day-1]
    lunch,dinner=meal_refs(result,day)
    if intent["period"]=="dinner":
        food=dinner
        key=f"{revision.day}-dinner"
    else:
        food=lunch["food"] if lunch else day["lunch"]
        key=lunch["key"] if lunch else f"{revision.day}-lunch"
    old=(food.get("recommended") or {}).get("name") or food.get("area","附近餐馆")
    pick=food["recommended"]=deepcopy(intent["pick"])
    if intent["period"]=="dinner":
        day["dinner"]=deepcopy(food)
    change={"key":key,"from":old,"to":pick["name"],"start_before":food["start"],"start_after":food["start"],
            "end_before":food["end"],"end_after":food["end"]}
    result.update(day=revision.day,locks=revision.locks,changes=[change],mode="本地规则")
    return result


def preserve_surroundings(base, edited, fixed, trip, intent):
    """Keep confirmed meals, evening and lodging; only refresh adjacent links."""
    from stays import endpoints
    from scenic import distance
    before=base["days"][edited["day"]-1]
    if edited["items"][-1]["end"] + 20 > before["dinner"]["start"]:
        raise Clarification("该调整会影响晚餐时间，已保留原行程。要改其他时段吗？")
    for key in ("dinner","evening","adjustment"):
        if key in before:
            edited[key]=deepcopy(before[key])
    for i,item in enumerate(edited["items"]):
        if item["key"] in fixed:
            saved=deepcopy(fixed[item["key"]])
            if i and edited["items"][i-1]["key"] not in fixed:
                saved["leg"]=item["leg"]
            edited["items"][i]=saved
        elif item["key"]==intent.get("fixed_meal"):
            old=fixed.get(item["key"]) or before["items"][i]
            item["food"].update(recommended=dict(item["place"],dish=""),matches=[],
                                start=item["start"],end=item["end"],per_person=old["food"]["per_person"])
    stay=deepcopy(base["stay_plan"])
    days=list(base["days"])
    days[edited["day"]-1]=edited
    for hotel in stay["options"]:
        for i,(a,b) in enumerate(endpoints(base["city"], days)):
            if edited["day"] in (i+1,i+2) and i<len(hotel.get("links",[])):
                hotel["links"][i].update(last=a["name"],next=b["name"],
                                         back=round(distance(hotel,a),1),out=round(distance(hotel,b),1))
    return stay
