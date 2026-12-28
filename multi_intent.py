"""Conservative, offline recognition of city roles in travel requests."""
import re
from matching import CITIES, PREFECTURES, REGIONS
from localities import locality_names
from international import CITIES as INTERNATIONAL_CITIES

# Longest first so 吉林市 stays distinct from the province 吉林.
def _choices(names):
    return "(?:" + "|".join(sorted(map(re.escape, names), key=lambda s: (-len(s), s))) + ")"


_cities = _choices(set(INTERNATIONAL_CITIES) | (CITIES - REGIONS.keys()) | set(
    "西双版纳 延边 香格里拉 西昌 库尔勒 阿克苏 腾冲 柏林 马德里 巴塞罗那 威尼斯 米兰 "
    "纽约 洛杉矶 旧金山 札幌 横滨 奈良 清迈 普吉岛 吉隆坡 悉尼 墨尔本".split()))
_region = _choices(REGIONS) + r"(?:维吾尔自治区|壮族自治区|回族自治区|自治区|省)?"
_settlements = _choices(locality_names())
# Keep an explicit parent with its settlement, including namesakes outside
# the built-in centres. Only the resolver can confirm that the pair exists.
_parent = _choices(PREFECTURES | {"北京","上海","重庆","天津"}) + "市?"
# Capture named destinations only at a travel boundary. "泉州逛古城" is a city
# plus an activity, while "去松溪古城和乌镇" names two distinct visits.
_named_site = (r"(?:^|(?<=[去到从往在和与及、，,→回至]))"
               r"(?:(?![去到从往和与及想玩看逛游住返吃或再])[一-鿿]){1,22}?"
               r"(?:古城|(?<!镇)古镇|风景区|景区|村|寨)"
               r"(?=$|[，,。;；、和与及或再去到返看玩逛游旅住吃拍想出回→\d一二两三四五六七八九十])")
_place = re.compile(fr"(?P<locality>{_named_site}|(?:{_region})?(?:{_parent})?{_settlements})|(?P<city>(?:{_region})?{_cities}市?)|(?P<region>{_region})")
# A street, district, food preference or park may contain another city's name.
_non_stop = re.compile(r"(?:[东西南北中]?路|[东西南北]?街|区|县|镇|村|公园|饭店|酒店|火锅|烤鸭|小吃|菜|面馆|拉面|美食街|大学|博物馆|广场|机场大巴|金山|啤酒|小面|羊肉串)")
_negative = re.compile(r"(?:不要|不想|不打算|不考虑|不安排|不含|不|别|避开|排除|跳过|除了?)(?:再|想|去|到|游玩|游览|经过|途经|包括|从|在)*$")
_origin = re.compile(r"(?:出发(?:城)?市|出发地|起点|所在地|常住地|家住)(?:是|为|在)?[:：]?$")
_start = re.compile(r"(?:站|机场)?(?:坐高铁|坐火车|乘飞机|自驾|开车|乘车)?(?:出发|启程|动身|起飞)")
_return = re.compile(r"(?:回到|回|返回|返程(?:到|去)?|返抵|返|回程(?:到|去)?|飞回|返程地|回程地|返程城市|回程城市)(?:是|为|在)?[:：]?$")
_compare = re.compile(r"哪个|哪座|哪里更|哪儿更|去哪好|二选一|选哪|还是|或者|或是|对比|比较一下|vs", re.I)
_order = re.compile(r"先去|先到|先玩|再去|再到|然后|接着|最后|依次|按顺序|随后|之后|顺便|顺路|[→➡＞>\-]")
_side = re.compile(r"(?:顺便|顺路|捎带|抽一天|当天往返)(?:再|去|到|游玩|游览|逛逛|看看|玩|一趟|一下|也)*$")
_transport = re.compile(r"(?:坐|乘坐|乘|搭)?(?:高铁|火车|飞机|自驾|开车|飞|直飞|乘车)?(?:前往|去|到|至|飞往|飞|直飞|出发去|出发到)$")


def detect_intent(text: str) -> dict:
    """An origin is not a visit unless the traveler separately requests it."""
    text = re.sub(r"\s+", "", text)
    cities, regions, sides = [], [], []
    origin = return_to = ""
    hits = list(_place.finditer(text))
    excluded = False
    rejected = []
    ordered = False
    for i, hit in enumerate(hits):
        name = hit[0]
        region = hit['region'] is not None
        if region:
            name = next(p for p in REGIONS if name.startswith(p))
        elif name != '吉林市':
            name = name.removesuffix('市')
        left = text[hits[i-1].end() if i else 0:hit.start()]
        right = text[hit.end():hits[i+1].start() if i+1 < len(hits) else None]
        excluded = bool(_negative.search(left) or excluded and left in ('、','和','与','及','或'))
        skip = re.match(r'(?:不去|不考虑|不想去)(?:了|啦)?(?:[，,。！!;；]|$)', right)
        if excluded or skip:
            rejected.append(name)
            continue
        if hit["locality"] and left.endswith(("喜欢","偏爱","类似","像")):
            continue
        if _non_stop.match(right):
            continue
        if right.startswith('往返') and not cities and not origin:
            origin = return_to = name
            continue
        transfer_home = (i > 0 and _transport.fullmatch(left)
                         and text[:hits[i-1].start()].endswith(('返程从','回程从')))
        if _return.search(left) or transfer_home:
            return_to = name
            continue
        visiting = bool(re.match(r"(?:游玩|玩|游览|停留|住|逛|开始玩)",right))
        if left.endswith(('返程从','回程从')):
            continue
        explicit_origin = _origin.search(left) or _start.match(right)
        implied_origin = (left.endswith(('从','由','家在','我在','人在','住在'))
                          or (i == 0 and len(hits)>1 and _transport.fullmatch(right)))
        if not visiting and (explicit_origin or implied_origin):
            if not origin and (not cities or explicit_origin):
                origin = name
            continue
        if region:
            regions.append(name)
            continue
        if left.endswith(('途经','路过','经停','中转')) or right.startswith(('中转','转机','换乘')):
            continue
        if cities and (_order.search(left) or _transport.fullmatch(left)):
            ordered = True
        if name in cities:
            if name == cities[0] and len(cities)>1 and _order.search(left):
                return_to = name
            continue
        cities.append(name)
        if _side.search(left) or right.startswith(('当天往返','一日往返')):
            sides.append(name)

    kind = 'unknown'
    if len(cities) >= 2:
        kind = 'compare' if _compare.search(text) or any(a+'或'+b in text for a,b in zip(cities,cities[1:])) else 'multi'
    elif cities:
        kind = 'single'
    elif len(regions)==1:
        kind, cities = 'region', regions
    result = dict(kind=kind, cities=cities, origin=origin, return_to=return_to,
                  ordered=ordered and kind=='multi', side_trips=sides if kind=='multi' else [])
    if rejected:
        result["rejected"] = rejected
    return result
