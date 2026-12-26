"""Shared name evidence for map discovery, encyclopedia pages and day trips."""
import re
import unicodedata
from functools import lru_cache

# Fold common geographic spellings only. No fuzzy substring equivalence.
_FOLD = str.maketrans(dict((
    "園园 濱滨 鐵铁 爾尔 廣广 場场 國国 歷历 紀纪 藝艺 術术 館馆 橋桥 風风 區区 觀观 臺台 門门 宮宫 樓楼 廟庙 "
    "鎮镇 遺遗 產产 聖圣 華华 東东 賽赛 書书 淺浅 維维 納纳 閣阁 舊旧 車车 黃黄 陽阳 蘭兰 頤颐 賞赏 臨临 樂乐 "
    "內内 應应 頭头 萬万 長长 嶺岭 關关 雲云 藍蓝 灣湾 島岛 遊游 湧涌 龍龙 鳳凤 鳥鸟 獅狮 馬马 魚鱼 銅铜 銀银 "
    "錦锦 牆墙 後后 飛飞 會会 報报 賓宾 購购 寶宝 遠远 壯壮 題题 澤泽 亞亚 開开 鄉乡 懸悬 崗岗 廳厅 陳陈 廠厂 "
    "窯窑 碼码 濕湿 導导 見见 雙双 靈灵 積积 動动 類类 專专 講讲 劇剧 齋斋 寧宁 線线 圍围 戰战 塚冢 艦舰 壇坛 "
    "蘇苏 衛卫 總总 機机 湯汤 醫医 學学 節节 慶庆 連连 義义 峽峡 邊边 廬庐 體体 驛驿 賣卖 傳传 漢汉 銘铭 羅罗 "
    "樹树 鎖锁 崙仑 懷怀 繡绣 檢检 資资 統统 貨货 點点 覽览 護护 詞词 爭争 鐘钟 還还 議议 劍剑 鶴鹤 閉闭 貝贝"
).split()))


@lru_cache(maxsize=8192)
def folded(name):
    return unicodedata.normalize("NFKC", name).strip().translate(_FOLD).casefold()


# An independently named visitor venue inside a commercial complex can be
# valid. Reversing the words (e.g. "博物馆大酒店") is not equivalent.
VENUE = re.compile(r"(?:博物馆|博物院|艺术馆|美术馆|纪念馆|展览馆|科技馆|历史馆|"
                   r"\b(?:museum|gallery|exhibition hall))$")
_ANCHOR = re.compile(r"(?:出入口|入口|出口|停车场|售票[处厅点]?|检票口|游客中心|服务中心|卫生间|"
                     r"\b(?:parking(?: lot)?|ticket office|entrance|exit|visitor cent(?:er|re)))"
                     r"(?:\s*[（(]?[a-z0-9东西南北\-]+[）)]?)?$")
_NON_VISIT = re.compile(r"(?:酒店|饭店|宾馆|民宿|旅馆|商店|超市|便利店|旅行社|派出所|地铁站|公交站|"
                        r"停车库|餐厅|烧烤店|文创店|纪念品店|行业协会|行业商会|管理处|办事处|\b(?:hotel|restaurant|hostel|supermarket))$")


def anchor(name):
    return bool(_ANCHOR.search(folded(name)))


_REGION = frozenset(("朝鲜半岛","韩半岛","한반도","korean peninsula","中南半岛","阿拉伯半岛",
                      "欧洲","亚洲","东南亚","东亚","北美洲","南美洲","非洲","大洋洲","南极洲"))


def non_visit(name):
    label = folded(name)
    return bool(label in _REGION or label.endswith("区域") or _ANCHOR.search(label) or _NON_VISIT.search(label))

