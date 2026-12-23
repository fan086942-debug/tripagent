"""Find landscape photographs around a resolved destination, independently of planning."""
import html
import re
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from urllib.parse import urlencode, urlsplit

from boundaries import country_at, province_at, within_area
from scenic import distance
from map_cache import hourly_cache
from places import fetch_json

_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="cover")


@hourly_cache(maxsize=96)
def nearby(lat, lon, geo=False):
    search = dict(generator="search", gsrnamespace=6, gsrlimit=50,
        gsrsearch=f"nearcoord:10km,{lat},{lon} filetype:bitmap -station -train -tram -airport -interior "
                  "(panorama OR landscape OR skyline OR mountain OR lake OR river OR beach OR horizon "
                  "OR valley OR 全景 OR 风光 OR 雪山 OR 草原 OR 古城)")
    query = urlencode(dict(
        action="query", prop="imageinfo|coordinates", colimit=50, iiprop="url|size|extmetadata", iiurlwidth=1280,
        iiextmetadatafilter="LicenseShortName|Artist|DateTimeOriginal",
        format="json", formatversion=2))
    api = "https://commons.wikimedia.org/w/api.php?" + query + "&"
    if geo:
        search = dict(generator="geosearch", ggsnamespace=6, ggscoord=f"{lat}|{lon}",
                      ggsradius=10000, ggslimit=50)
    data = fetch_json(api + urlencode(search), timeout=8)
    if "error" in data:
        raise ValueError("Commons search unavailable")
    return data.get("query", {}).get("pages", [])


def local_photo(city, lat, lon):
    km = distance(city, dict(latitude=lat, longitude=lon))
    if km > 10:
        return False
    if within_area(city, lat, lon):
        return True
    # The coarse coastline omits portions of islands. Only accept very close
    # shots when every mapped shoreline around both points agrees.
    country = city["country_code"]
    if km > 2 or not country:
        return False
    regions = set()
    for x, y in ((city["latitude"], city["longitude"]), (lat, lon)):
        for dx, dy in ((0, 0), (.03, 0), (-.03, 0), (0, .03), (0, -.03)):
            code = country_at(x+dx, y+dy)
            if code:
                regions.add((code, province_at(x+dx, y+dy) if code == "CN" else code))
    return len(regions) == 1 and all(code == country and region for code, region in regions)


def capture_month(value):
    if "upload" in value.lower():
        return None
    match = re.match(r"^\d{4}[-:](0[1-9]|1[0-2])\b", value)
    if match:
        return int(match[1])
    written = re.search(r"\b\d{1,2}\s+([A-Za-z]{3})[a-z]*\s+\d{4}\b", value)
    months = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    if written and written[1].lower() in months:
        return months.index(written[1].lower()) + 1


def rank(page, city, month):
    title = page["title"].removeprefix("File:")
    # Match the subject, never an import suffix or the uploader's name.
    subject = re.split(r"\s+-\s+panoramio\b", title.replace("_", " "), flags=re.I)[0]
    if not re.search(r"\.jpe?g$", title, re.I) or re.search(
            r"portrait|statue|train|tram|airport|station|interior|diagram|map\b|bird|museum|"
            r"platform|railway|billboard|postcard|construction|butterfly|bus\b|signboard|mailbox|"
            r"illustration|generated|rendering|标本|塑像|地图|站|列车|机场|室内|公交|标志|"
            r"\b(?:street|road|lane|avenue|shop|hotel|office|hospital|restaurant|store|school|"
            r"entrance|gate|banner|poster|sign|facade|building|market|sculpture|closeup|logo|plaque)s?\b|"
            r"路|街|巷|门头|门面|入口|大门|横幅|广告|招牌|标牌|门牌|海报|雕塑|特写|"
            r"店|酒楼|旅馆|饭馆|鱼馆|餐厅|医院|诊所|防疫|学校|政府|中心|机关|办公|超市|商场|厂|局",
            subject, re.I):
        return
    panorama = re.search(r"\b(?:panorama|panoramic|skyline|landscape|cityscape|horizon|aerial view)\b|"
                         r"全景|远眺|眺望|风光|俯瞰|天际线|风景", subject, re.I)
    landmark = re.search(r"\b(?:skyline|nightscape|harbou?r|pagoda|castle|palace|cathedral|opera house)\b|"
                         r"天际线|夜景|古塔|城堡|宫殿|教堂|大桥|古镇|古城|钟楼|城墙", subject, re.I)
    nature = re.search(
        r"\b(?:mountains?|lake|river|beach|valley|coast(?:line)?|sunset|sunrise|ski resort|"
        r"ice and snow world|waterfront|bay|waterfalls?|glacier|grassland|meadow|peaks?)\b|"
        r"雪山|山脉|山峦|山谷|山峰|湖畔|湖景|河畔|江畔|海岸|草原|峡谷|日落|雪景|海滩|湿地|江边|瀑布|冰雪大世界",
        subject, re.I)
    if not (panorama or landmark or nature):
        return
    point = page["coordinates"][0]
    if not local_photo(city, point["lat"], point["lon"]):
        return
    info = page["imageinfo"][0]
    ratio = info["width"] / max(info["height"], 1)
    if info["width"] < 960 or not 1.25 <= ratio <= 5:
        return
    url = info.get("thumburl") or info["url"]
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.netloc not in ("thumb.wikimedia.org", "upload.wikimedia.org")
            or not parsed.path.startswith("/wikipedia/commons/")):
        return
    meta = info["extmetadata"]
    license_name = meta["LicenseShortName"]["value"]
    if not re.fullmatch(r"CC BY(?:-SA)? [1-4]\.0|CC BY(?:-SA)? 2\.5|CC0|Public domain", license_name):
        return
    author = html.unescape(re.sub("<[^>]+>", "", meta["Artist"]["value"])).strip()
    if not author or len(author) > 140:
        return
    # Compare actual capture months directly. This works in both hemispheres.
    date = meta.get("DateTimeOriginal", {}).get("value", "")
    taken = capture_month(date)
    score = (10 if panorama else 0) + (6 if nature else 0) + min(ratio, 2.5)
    seasonal = re.search(r"snow|winter|autumn|spring|summer|fall foliage|雪景|冰雪|冬|秋|春|夏|樱花", subject, re.I)
    if taken:
        gap = abs(taken - month)
        gap = min(gap, 12 - gap)
        if gap > 1 and (taken % 12)//3 != (month % 12)//3:
            if not landmark or seasonal:
                return
            score -= 8
        else:
            score += (22, 15, 6)[gap]
    elif seasonal:
        return
    return score, dict(src=url.split("?")[0], title=title, author=author, license=license_name,
                       source=f"https://commons.wikimedia.org/?curid={int(page['pageid'])}", taken=taken)


def _ranked(pages, city, month):
    choices = []
    for page in pages:
        try:
            result = rank(page, city, month)
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            continue
        if result:
            choices.append(result)
    choices.sort(key=lambda item: item[0], reverse=True)
    return [item for _, item in choices[:3]]


def covers(lat, lon, month, country):
    city = dict(latitude=lat, longitude=lon, country_code=country)
    coords = round(lat, 4), round(lon, 4)
    pending = {_pool.submit(nearby, *coords, False)}
    # Start the geographic fallback only when full-text search is slow or misses.
    fallback = False
    while pending:
        done, pending = wait(pending, timeout=None if fallback else 1.5, return_when=FIRST_COMPLETED)
        for job in done:
            try:
                photos = _ranked(job.result(), city, month)
            except (OSError, ValueError) as exc:
                if getattr(exc, "code", None) == 429:
                    return []
                continue
            if photos:
                for other in pending:
                    other.cancel()
                return photos
        if not fallback:
            pending.add(_pool.submit(nearby, *coords, True))
            fallback = True
    return []
