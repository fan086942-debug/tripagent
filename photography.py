"""Select photographic subjects and fit suggested shots inside actual visit windows."""
from functools import lru_cache
import re


@lru_cache(maxsize=4096)
def subject(name, category, indoor):
    if indoor or re.search("博物|展馆|水族馆|美术馆|纪念馆|商场|剧院",name+category):
        return None
    text = name+" "+category
    for pattern,weight,light,tip in (
        ("日出|晨曦|sunrise",38,"am","用山脊或屋顶作前景，保留天空的明暗层次。"),
        ("日落|夕阳|晚霞|sunset",38,"pm","提前选好开阔视角，试拍地平线和前景剪影。"),
        ("雪山|冰川|山峰|山顶|山脊|mountain|glacier",37,"am","用近处树影或山坡衬托远处山脊，能见度好时再拍远景。"),
        ("瀑布|waterfall",32,"any","用岩石衬托水流，试拍水花和纹理，避开湿滑边缘。"),
        ("湖|水库|水景|湿地|湖泊|洱海|江畔|河畔|海湾|水潭|龙潭|蓝月谷|lake|reservoir",36,"am","从岸边找背风水面，风小时拍倒影，起风时改拍水纹和岸线。"),
        ("观景|观光台|海岸|海滩|外滩|滨江|天际线|海边|viewpoint|beach",35,"pm","先拍开阔全景，再用岸线或建筑轮廓引导视线。"),
        ("草原|峡谷|梯田|森林|山谷|山地|风景区|草甸|valley",32,"either","找有前后层次的视角，用侧光突出地形起伏。"),
        ("古城|古镇|古街|古村|老街|历史街区|巴扎|民街|老城",27,"either","用门洞或屋檐框住街巷，捕捉建筑细节与街边光影。"),
        ("大桥|廊桥|城墙|城堡|铁塔|钟楼|灯塔|bridge|castle|tower",29,"pm","退到开阔处拍建筑轮廓，利用线条和天空留白构图。"),
        ("公园|花园|植物园|园林|garden|park",15,"either","沿步道找树影和光斑，用枝叶作前景。"),
    ):
        if re.search(pattern,text,re.I):
            return weight,light,tip
    return None


def photo_weight(p):
    profile = subject(p.name,p.category,p.indoor)
    return profile[0] if profile else 0


def windows(profile,sun):
    _,light,_ = profile
    if sun.get("rain",0)>=65 or light=="any":
        return []
    rise,setting = sun.get("sunrise"),sun.get("sunset")
    result = []
    if rise is not None and light!="pm":
        result.append((rise,rise+90,"晨光",17 if light=="am" else 13))
    if setting is not None and light!="am":
        result.append((setting-75,setting,"日落前",17 if light=="pm" else 13))
    return result


def align(profile, start, minutes, sun, morning, hours, pace):
    """Limit shifts to avoid forced dawn starts and long idle afternoons."""
    if not profile:
        return start
    for a,b,_,_ in windows(profile,sun):
        if morning and a==sun.get("sunrise"):
            advance = {"慢游":0,"适中":45,"充实":60}[pace]
            target = max(start-advance,450,min(start,a+20))
        elif not morning and b==sun.get("sunset"):
            target = min(start+90,1140-minutes,max(start,b-min(45,minutes)))
            if target<start or target+minutes<a+15:
                continue
        else:
            continue
        target = 5*((target+4)//5)
        if hours is None or any(x<=target and target+minutes<=y for x,y in hours):
            return target
    return start


def shot(profile,start,end,sun):
    if not profile:
        return None
    weight,_,tip = profile
    rise,setting = sun.get("sunrise"),sun.get("sunset")
    a = max(start,rise if rise is not None else start)
    b = min(end,setting if setting is not None else end)
    if b-a<15:
        return None
    for lo,hi,label,bonus in windows(profile,sun):
        left,right = max(lo,a),min(hi,b)
        if right-left>=15:
            if label=="晨光":
                right=min(right,left+30)
            else:
                left=max(left,right-30)
            return dict(start=left,end=right,label=label,tip=tip,score=weight+bonus)
    if sun.get("rain",0)>=65:
        label="雨天备选"
        tip="降水概率较高，若遇雨可在有遮挡处拍近景或雨滴，远景视能见度而定。"
    else:
        label="日间取景"
    return dict(start=a,end=min(a+25,b),label=label,tip=tip,score=weight)


def highlight(day):
    candidates = []
    for item in day["items"]:
        if item.get("food") or item.get("flexible"):
            continue
        p = item["place"]
        profile = subject(p["name"],p["category"],p["indoor"])
        for segment in day.get("segments") or [item]:
            specific = subject(segment.get("title",""),"",False)
            pick = shot(specific or profile,segment["start"],segment["end"],day["weather"])
            if pick:
                candidates.append((pick,segment,item))
    if candidates:
        pick,segment,item = max(candidates,key=lambda row:row[0]["score"])
        segment["photo"] = pick
        item.pop("timing",None)
