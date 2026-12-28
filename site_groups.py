"""Link mapped sights to a real, nearby parent. Never generate a new map pin."""
from collections import defaultdict
import math
import re

from site_rules import VENUE, folded, non_visit


# Editorial, city-specific relations. A local name by itself cannot link a
# point in another city, and named parts still require a nearby mapped parent.
_LOCAL = {
    "北京": ((("故宫博物院","紫禁城","故宫"), ()),),
    "重庆": ((("重庆中国三峡博物馆","三峡博物馆"), ()),),
    "南京": ((("鸡鸣寺","古鸡鸣寺"), ()),),
    "苏州": (
        (("留园", "Lingering Garden", "Liuyuan Garden"), ("冠云峰", "冠云楼", "冠云亭")),
    ),
    "京都": (
        (("二条城", "元离宫二条城", "Nijo Castle", "Nijō Castle", "Nijō-jō"),
         ("本丸御殿", "二之丸御殿", "二の丸御殿", "二ノ丸御殿", "二の丸庭園")),
    ),
    "景德镇": (
        (("古窑民俗博览区", "古窑民俗博览景区"), ("古窑故事", "陶瓷历史博览区古窑瓷厂")),
        (("御窑厂国家考古遗址公园", "御窑厂遗址", "御窑厂窑址"),
         ("御窑考古与文物修复基地", "御窑厂窑址(国)-南麓遗址", "御窑厂窑址(国)-明清作坊遗址")),
    ),
    "青岛": ((("八大关",), ("韶关路54号甲",)),),
    "济南": ((("大明湖", "大明湖公园"), ("贺胜斋", "大明湖公园游船")),),
    "维也纳": ((("圣斯蒂芬大教堂", "圣斯德望主教座堂", "Stephansdom", "St. Stephen's Cathedral"),
               ("Stephansdom Krypta",)),),
    "圣彼得堡": (
        (("冬宫", "Зимний дворец", "Winter Palace"), ()),
        (("滴血救世主教堂", "滴血大教堂", "滴血教堂", "Спас на Крови", "Church of the Savior on Spilled Blood"), ()),
        (("圣以撒主教座堂", "圣以撒大教堂", "Исаакиевский собор", "St. Isaac's Cathedral"), ()),
    ),
}
_SUFFIX = re.compile(r"(?:旅游风景区|风景名胜区|风景区|景区)$")
_NAMED_PARK = re.compile(r"(?!(?:国家|城市|市立|省级)(?:植物园|森林公园)$)[\u3400-\u9fff]{2,}(?:植物园|森林公园)")
_COMPLEX = re.compile(r"园|宫|堡|博览区|古城|古镇|壁画|遗址|寺|庙|湖|景区|风景名胜区|博物馆|城堡|城墙")
_SEPARATOR = re.compile(r"[-—·/]+")
_VIEW = re.compile(r"から见た|の眺望|の眺め|远眺|眺望|俯瞰|观景点|全景观景|view of |blick auf |vue sur |вид с ")
_PART = re.compile(r"第[一二三四五六七八九十0-9]+展[室厅]|[a-z]馆|[东西南北]门|主展馆|游船|园内步道|观景台|访.{0,4}古道")
_MUSEUM_LABEL = re.compile(r"([^()]{2,})\((?:中国)?([^()]{2,}博物馆)\)")
_PLANT_SECTION = re.compile(r"(?:松杉|苏铁|蔷薇|花卉|多肉植物|药用植物|沙生植物|水生植物|裸子植物|热带植物|棕榈|蕨类植物|[\u3400-\u9fff]{1,4}(?:目|科)植物)园")


def _name(name, city):
    label = folded(name).replace("條","条").replace("離","离")
    # A disambiguating city suffix is not a branch name. Preserve every
    # other qualifier, especially directional branches and historic premises.
    if city:
        for suffix in ("("+city+")", "("+city+"市)"):
            label = label.removesuffix(suffix).rstrip()
    if city and label.startswith(city) and len(label) >= len(city) + 2:
        label = label[len(city):].removeprefix("市").lstrip(" -·")
    bare = _SUFFIX.sub("", label)
    return bare if len(bare) >= 2 else label


def _located(p):
    return (p.latitude,p.longitude) != (0,0) and all(type(v) in (float, int) and math.isfinite(v) and abs(v) <= limit
               for v, limit in ((p.latitude,90),(p.longitude,180)))


def _relation(label, parent, complex_site):
    if not parent or len(parent) < 2 or parent not in label:
        return None
    if _VIEW.search(label):
        return "view"
    if not label.startswith(parent):
        return None
    rest = label[len(parent):]
    rest = re.sub(r"^(?:旅游风景区|风景名胜区|风景区|景区)(?=[-—·/])", "", rest)
    tail = _SEPARATOR.sub("", rest, count=1).strip()
    if not tail or non_visit(tail):
        return None
    if VENUE.search(tail):
        # "明孝陵博物馆" alone is not proof of being inside the tomb.
        return "independent" if _SEPARATOR.match(rest) and complex_site else None
    if _SEPARATOR.match(rest) and complex_site:
        return "child"
    if complex_site and _PART.fullmatch(rest):
        return "child"
    return None


def build(city, places):
    """Return one record per located, non-meal POI, without mutating inputs.

    A child may be requested explicitly. The caller decides whether to schedule
    it, and must not count an orphan or a view as a visit to the parent.
    """
    from scenic import distance

    town = folded(city.get("name") or "").removesuffix("市")
    aliases, parts, titles = {}, {}, {}
    for names, children in _LOCAL.get(town, ()):
        root = _name(names[0], town)
        titles[root] = names
        for word in names:
            aliases[_name(word,town)] = root
        for word in children:
            parts[_name(word,town)] = root
    points = [p for p in places if p.theme != "美食" and _located(p)
              and not p.id.startswith(("idea-","meal-","flex-")) and not non_visit(p.name)]
    by_id = {p.id:p for p in points}
    labels = {p.id:_name(p.name,town) for p in points}
    keys = {i:aliases.get(label,label) for i,label in labels.items()}
    # Two providers often attach a venue name in parentheses, or prepend
    # the enclosing prefecture and county. Require an exact standalone peer,
    # different sources and close coordinates before treating them as aliases.
    by_label = defaultdict(list)
    for p in points:
        by_label[labels[p.id]].append(p)
    for p in points:
        label = labels[p.id]
        museum = _MUSEUM_LABEL.fullmatch(label)
        if museum:
            joined = museum[1] + museum[2]
            if any(distance(vars(p),vars(q)) <= .15 for q in by_label[joined]):
                keys[p.id] = aliases.get(joined,joined)
                continue
        bracket = re.fullmatch(r".+(?:博物馆|展览馆|纪念馆)\(([^()]{3,}(?:馆|园|府|宅|楼|宫|寺))\)", label)
        county = town.removesuffix("县") if town.endswith("县") else ""
        suffix = label.partition(county)[2] if county and county in label[:8] else ""
        alternative = bracket[1] if bracket else suffix if len(suffix)>=5 else ""
        if alternative and any(q.source!=p.source and distance(vars(p),vars(q))<=.15
                               for q in by_label[alternative]):
            keys[p.id] = aliases.get(alternative,alternative)
    records = {}
    primaries = defaultdict(list)
    # Prefer a canonical local-language name when multiple providers describe
    # the same sight. Stable ordering avoids dependence on network arrival.
    for p in sorted(points, key=lambda p:(labels[p.id] != keys[p.id],len(p.name),p.id)):
        key = keys[p.id]
        title = titles.get(key, (p.name,))[0]
        same = next((q for q in primaries[key] if distance(vars(p),vars(q)) <= .5), None)
        # Providers may pin the entrance and the centre of a large park.
        # Do not widen the general alias radius or erase branch qualifiers.
        park_peer = None
        if not same and town and p.source and _NAMED_PARK.fullmatch(folded(p.name)):
            park_peer = next((q for q in primaries[key] if q.source and q.source != p.source
                              and folded(p.name) == folded(q.name) and distance(vars(p),vars(q)) <= 3), None)
            same = park_peer
        if same is None:
            primaries[key].append(p)
        records[p.id] = dict(root=same.id if same else p.id,
                             role="alias" if same else "main",
                             evidence="同城规范名一致且相距不超过500米" if same else "独立地图记录",
                             confidence="high" if same else "unlinked", source_id=p.id,
                             aliases=list(titles.get(key, ())), display_name=title, parent_missing=False)
        if park_peer:
            records[p.id].update(confidence="medium", evidence="不同来源的同名大型园区相距不超过3公里，只安排一站，出行前请核实入口")

    # Museum records can retain two different addresses after a move.
    # Share only a scheduling identity, never the coordinates of either pin.
    province = folded(city.get("province") or "").removesuffix("省")
    for key, peers in primaries.items():
        if len(peers)<2 or not province or key not in {province+"省博物馆",province+"省博物院"}:
            continue
        primary = min(peers,key=lambda p:(not p.id.startswith("amap-"),len(p.name),p.id))
        for point in peers:
            if point.id != primary.id:
                records[point.id].update(root=primary.id,role="alias",confidence="medium",
                    evidence="同城同名省级馆址存在差异，只安排一站，出行前需核实馆址")
        primaries[key] = [primary]

    parent_names = defaultdict(set)
    for rec in records.values():
        if rec["role"] == "alias" and labels[rec["source_id"]] != labels[rec["root"]]:
            parent_names[rec["root"]].add(labels[rec["source_id"]])
            rec["aliases"] = sorted(set(rec["aliases"]) | {by_id[rec["source_id"]].name,by_id[rec["root"]].name})
            if rec["confidence"]=="high" and labels[rec["source_id"]] not in aliases:
                rec["evidence"] = "场馆别名或行政前缀一致，相距不超过150米"
    roots = {}
    for key in sorted(primaries, key=lambda k:(k not in titles,len(k),k)):
        for p in primaries[key]:
            label = labels[p.id]
            rec = records[p.id]
            explicit = parts.get(label)
            options = []
            for pid, parent in roots.items():
                if explicit:
                    if parent != explicit:
                        continue
                    role = "child"
                else:
                    complex_site = parent in titles or _COMPLEX.search(folded(by_id[pid].name))
                    role = _relation(label,parent,complex_site)
                    if not role and pid in parent_names:
                        for synonym in sorted(parent_names[pid]):
                            role = _relation(label,synonym,complex_site)
                            if role:
                                break
                if not role:
                    continue
                km = distance(vars(p),vars(by_id[pid]))
                if km <= 1.2:
                    options.append((-len(parent),km,pid,role))
            if options:
                _,_,parent_id,role = min(options)
                rec.update(root=parent_id,role=role,confidence="high" if explicit else "medium",
                           evidence="同城已知景区内地点，距离已核对" if explicit else "景区名称与子点标记匹配，距离已核对")
            elif explicit or (town=="苏州" and label=="瑞云峰") or _VIEW.search(label) or re.search(r"(?:景区|风景名胜区|公园|博览区)[-·—/]",label):
                rec.update(role="view" if _VIEW.search(label) else "child",
                           evidence="仅有子点或视角，未关联到附近主体",parent_missing=True)
            else:
                roots[p.id] = key
    # Only group botanical sections when there is a unique nearby parent
    # and more than one distinct collection. A park name alone is insufficient.
    gardens = [pid for pid in roots if folded(by_id[pid].name).endswith("植物园")
               and not _PLANT_SECTION.fullmatch(labels[pid])]
    sections = defaultdict(list)
    for pid in roots:
        if _PLANT_SECTION.fullmatch(labels[pid]):
            parents = [g for g in gardens if distance(vars(by_id[pid]),vars(by_id[g])) <= 1.5]
            if len(parents) == 1:
                sections[parents[0]].append(pid)
    for parent, children in sections.items():
        # A distant specialised collection alone is insufficient evidence.
        core = [pid for pid in children if distance(vars(by_id[pid]),vars(by_id[parent])) <= .5]
        if len(core) >= 2:
            for pid in children:
                records[pid].update(root=parent, role="child", confidence="medium",
                                    evidence="植物园500米内有多个专类园，1.5公里内专类园按同一园区安排，入口待核实")
    for rec in records.values():
        if rec["role"] == "alias":
            peer = records[rec["root"]]
            rec.update(root=peer["root"], parent_missing=peer["parent_missing"])
    return records
