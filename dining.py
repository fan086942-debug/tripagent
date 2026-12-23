"""Route-relative dining suggestions. References describe food, not live availability."""
import re
from urllib.parse import urlencode


# Locality aliases, midday choices, evening choices, public reference.
_FOOD = (
    (("丽江", "玉龙雪山", "束河古镇"),
     ("丽江粑粑配鸡豆凉粉", "三川火腿配米饭", "鸡豆凉粉配热汤"),
     ("腊排骨火锅", "三川火腿炒时蔬", "纳西家常菜配丽江粑粑"),
     "https://swt.yn.gov.cn/gzdt/gzdt/202602/t20260213_3217874.html"),
    (("大理", "喜洲", "双廊", "洱海"),
     ("巍山耙肉饵丝", "喜洲粑粑配烤乳扇", "白族家常菜配米饭"),
     ("大理酸辣鱼", "砂锅鱼和时蔬", "白族家常菜，饭后尝烤乳扇"),
     "https://zhuanti.mct.gov.cn/fymstslvxlzs/xl_detail/9701.html"),
    (("新疆", "乌鲁木齐", "喀什", "吐鲁番", "禾木", "喀纳斯", "布尔津", "阿勒泰"),
     ("抓饭配薄皮包子", "过油肉拌面", "丸子汤配油塔子", "新疆炒面", "烤包子配酸奶"),
     ("黄面配烤肉", "大盘鸡配皮带面", "羊肉焖饼", "纳仁", "新疆汤饭"),
     "https://www.xjyl.gov.cn/xjylz/c112874/202604/280de5febd2649ed8118be24085a8c21.shtml"),
    (("成都",), ("担担面配抄手", "钟水饺", "红油抄手"),
     ("麻婆豆腐配米饭", "成都火锅", "川味家常小炒"),
     "https://otcchinatravel.com/zh/destinations/chengdu/"),
    (("乐山","峨眉山","leshan"), ("跷脚牛肉", "豆腐脑配甜皮鸭", "血旺配米饭"),
     ("钵钵鸡", "麻辣烫", "甜皮鸭"),
     "https://jhwsj.leshan.gov.cn/stcwjj/tzzn/202209/0acfd64dcd8441a193ae82a11355ab41/files/e89b3adb5d7f41b8993412671e1cf209.pdf#page=9"),
    (("自贡","zigong"), ("富顺豆花", "粉蒸牛肉", "冷吃兔配米饭"),
     ("水煮牛肉", "仔姜鲜锅兔", "牛佛烘肘"),
     "https://sichuan.scol.com.cn/ggxw/202104/58125840.html"),
    (("宜宾","yibin"), ("宜宾燃面", "兴文大抄手", "猪儿粑配宜宾燃面"),
     ("李庄白肉", "筠连椒麻鸡"),
     "https://static.cdsb.com/micropub/Articles/202601/e14d42016bd8b637cbc89c40514c7d35.html"),
    (("绵阳","mianyang"), ("绵阳米粉", "窝窝店包子"),
     ("江油肥肠", "太白鸡"),
     "https://sichuan.scol.com.cn/ggxw/202104/58119385.html"),
    (("北京",), ("炸酱面", "卤煮火烧"), ("北京烤鸭", "老北京家常菜"),
     "https://penang.china-consulate.gov.cn/eng/zytz_5/202607/P020260721567724747851.pdf#page=4"),
    (("上海",), ("葱油拌面配生煎", "小笼包配馄饨"), ("本帮家常菜", "黄鱼面"),
     "https://www.hichinaguide.com/zh/shanghai/where-to-eat/"),
    (("西安",), ("肉夹馍配凉皮", "油泼面"), ("羊肉泡馍", "臊子面"),
     "https://www.mct.gov.cn/wlbphone/wlbydd/xxfb/qglb/sx_9787/202509/t20250909_962096.html"),
    (("厦门",), ("沙茶面", "海蛎煎配花生汤"), ("闽南家常菜配海蛎煎", "沙茶面配花生汤"),
     "https://penang.china-consulate.gov.cn/zytz/202607/P020260721565215173223.pdf#page=9"),
    (("青岛",), ("鲅鱼水饺", "脂渣配家常菜"), ("辣炒蛤蜊", "大虾炒白菜"),
     "https://www.qingdao.gov.cn/zwgk/xxgk/whly/gkml/gzxx/202507/t20250729_9934025.shtml"),
    (("东京", "東京", "tokyo"), ("握寿司", "深川蛤蜊饭"), ("月岛文字烧", "柳川锅"),
     "https://www.gotokyo.org/en/see-and-do/drinking-and-dining/tokyo-local-food/index.html"),
    (("巴黎", "paris"), ("法式火腿芝士热三明治", "法式小馆午间套餐"),
     ("法式洋葱汤配主菜", "法式小馆当日主菜，餐后尝巴黎布雷斯特泡芙"),
     "https://parisjetaime.com/eng/restaurant/brasserie-rosie-lou-p4749"),
)


LESHAN_BLOOD_CURD = "https://www.sohu.com/a/819502128_121117478"
_ALIASES = {
    "新疆维吾尔自治区":"新疆", "大理白族自治州":"大理", "阿勒泰地区":"阿勒泰",
    "喀什地区":"喀什", "禾木村":"禾木", "喀纳斯湖":"喀纳斯",
    "喜洲镇":"喜洲", "双廊镇":"双廊", "東京都":"東京", "东京都":"东京",
    "chengdu":"成都", "beijing":"北京", "shanghai":"上海", "lijiang":"丽江",
}


def _menu(city):
    # Prefixes and arbitrary substrings can incorrectly match 乐山路 or 西安区.
    def normalize(name):
        name = name.strip().casefold().removesuffix("市")
        return _ALIASES.get(name,name)

    region = (city.get("region") or "") + "," + (city.get("province") or "")
    names = [normalize(city["name"])] + [normalize(s) for s in re.split("[，,、·]",region)]
    code = (city.get("country_code") or "").upper()
    for name in names:
        for menu in _FOOD:
            aliases = menu[0]
            expected = {"东京":"JP", "巴黎":"FR"}.get(aliases[0],"CN")
            if code and code != expected:
                continue
            if name in aliases:
                return menu
    return None


def specialties(city: dict) -> list[str]:
    """Return dish names suitable for matching, excluding generic accompaniments."""
    menu = _menu(city)
    if not menu:
        return []
    skip = {"热汤","时蔬","米饭","主菜","家常菜","酸奶","纳西家常菜","白族家常菜",
            "川味家常小炒","本帮家常菜","闽南家常菜","老北京家常菜","法式小馆午间套餐","法式小馆当日主菜"}
    return list(dict.fromkeys(dish for option in menu[1]+menu[2]
                              for dish in re.split("配|和时蔬|，饭后尝|，餐后尝",option)
                              if dish and dish not in skip))


def meal(city: dict, anchor: dict, period: str, day: int) -> dict:
    """Use the adjacent stop or, after a return journey, the base town."""
    if period not in ("lunch", "dinner") or day < 1:
        raise ValueError("用餐需指定午餐或晚餐及有效旅行日。")
    lunch = period == "lunch"
    home = city["name"]
    region = city.get("region") or city.get("province") or ""
    label = anchor.get("name") or ""
    if str(anchor.get("id", "")).startswith("meal-") or (city.get("template") and
                                                        str(anchor.get("id", "")).startswith("idea-")):
        label = ""
    scenic = anchor.get("category") in {"雪山", "山峰", "湖泊", "冰川", "峡谷", "草原", "瀑布", "景区"}
    if scenic and label:
        area = f"{label}游览入口附近"
        tip = "先查入口附近是否供餐。若游线中途不便用餐，可在出发前备好便携午餐。" if lunch else "先确认返程班次和餐厅收餐时间。"
    elif label:
        area = f"{label}附近"
        tip = "优先找步行可达的小馆，吃完顺路去下一站。" if lunch else "沿返回住处的方向找餐厅，先确认最晚点餐时间。"
    else:
        area = f"{home}住处附近"
        tip = "选择住处附近的餐馆，先确认营业时间。"

    dishes = "询问店家当天供应的本地主食" if lunch else "询问店家的招牌菜和当季蔬菜"
    source = None
    code = city.get("country_code") or ""
    menu = _menu(city)
    if menu:
        _, midday, evening, url = menu
        options = midday if lunch else evening
        dishes = options[(day - 1) % len(options)]
        source = LESHAN_BLOOD_CURD if "血旺" in dishes else url
    locality = " ".join(dict.fromkeys(s for s in (home, label) if s))
    if code == "CN" or (not code and "中国" in region):
        if city.get("level") and city["level"] != "城市":
            locality = region.split(",")[0] + " " + locality
        query = locality + (" 游客中心 餐饮" if label and scenic else " 附近美食")
    else:
        query = "restaurants near " + locality
    search = "https://www.google.com/maps/search/?" + urlencode({"api":1, "query":query})
    return dict(area=area, dishes=dishes, tip=tip, search_url=search, source_url=source)
