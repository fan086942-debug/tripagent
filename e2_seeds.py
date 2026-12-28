"""Search leads only, transcribed from the UNESCO China list (local Chinese names).
No coordinates, rankings, admissions or itinerary targets. Verify with a map result.
"""
SOURCE = "https://whc.unesco.org/en/statesparties/cn/"
# Independent of test data. Serial properties can be represented by multiple local names.
_HERITAGE = {
    "北京": ("天坛", "颐和园", "故宫博物院", "周口店北京人遗址"),
    "沈阳": ("沈阳故宫",), "曲阜": ("孔庙", "孔林", "孔府"),
    "泰安": ("泰山",), "大同": ("云冈石窟",), "平遥": ("平遥古城",),
    "西安": ("秦始皇陵",), "敦煌": ("莫高窟",), "安阳": ("殷墟",),
    "洛阳": ("龙门石窟",), "登封": ("天地之中历史建筑群",),
    "苏州": ("苏州古典园林",), "杭州": ("西湖", "良渚古城遗址"),
    "黄山": ("黄山风景区",), "黟县": ("西递", "宏村"),
    "武夷山": ("武夷山风景区",), "厦门": ("鼓浪屿",),
    "开平": ("开平碉楼",), "九江": ("庐山风景名胜区",),
    "丽江": ("丽江古城",), "拉萨": ("布达拉宫", "大昭寺", "罗布林卡"),
    "都江堰": ("青城山", "都江堰水利工程"), "乐山": ("乐山大佛",),
    "峨眉山": ("峨眉山风景区",), "张家界": ("武陵源风景名胜区",),
    "九寨沟": ("九寨沟风景名胜区",), "松潘": ("黄龙风景名胜区",),
    "十堰": ("武当山古建筑群",), "大足": ("大足石刻",),
}


def seed_names(city: dict) -> list[str]:
    if city.get("country_code") != "CN":
        return []
    name = (city.get("name") or "").strip().removesuffix("市")
    return list(_HERITAGE.get(name) or _HERITAGE.get(name.removesuffix("县"), ()))
