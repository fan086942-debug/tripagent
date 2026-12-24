"""Find landscape photographs around a resolved destination, independently of planning."""
import html
import logging
import re
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from math import cos, radians
from time import monotonic
from urllib.parse import urlencode, urlsplit

from boundaries import country_at, province_at, within_area
from scenic import distance
from map_cache import hourly_cache
from places import fetch_json

_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="cover")
LOCAL_KM = 10
SURROUNDING_KM = 24
REGIONAL_KM = 60
logger = logging.getLogger(__name__)


@hourly_cache(maxsize=96)
def nearby(lat, lon, geo=False, *, radius=SURROUNDING_KM):
    search = dict(generator="search", gsrnamespace=6, gsrlimit=50,
        gsrsearch=f"nearcoord:{radius}km,{lat},{lon} filetype:bitmap -station -train -tram -airport -interior "
                  "(panorama OR landscape OR skyline OR mountain OR lake OR river OR beach OR horizon "
                  "OR valley OR waterfall OR sunset OR grassland OR 全景 OR 风光 OR 雪山 OR 草原 OR 古城 "
                  "OR 峡谷 OR 湖畔 OR 湿地 OR 远眺 OR 夜景 OR 日落)")
    query = urlencode(dict(
        action="query", prop="imageinfo|coordinates", colimit=50, iiprop="url|size|extmetadata", iiurlwidth=1280,
        iiextmetadatafilter="LicenseShortName|Artist|DateTimeOriginal",
        format="json", formatversion=2))
    api = "https://commons.wikimedia.org/w/api.php?" + query + "&"
    if geo:
        search = dict(generator="geosearch", ggsnamespace=6, ggscoord=f"{lat}|{lon}",
                      ggsradius=LOCAL_KM * 1000, ggslimit=50)
    data = fetch_json(api + urlencode(search), timeout=3)
    if "error" in data:
        raise ValueError("Commons search unavailable")
    return data.get("query", {}).get("pages", [])


def local_photo(city, lat, lon, *, radius=SURROUNDING_KM):
    km = distance(city, dict(latitude=lat, longitude=lon))
    if km > radius:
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


def rank(page, city, month, *, radius=SURROUNDING_KM, flickr=False):
    title = page["title"].removeprefix("File:")
    # Match the subject, never an import suffix or the uploader's name.
    subject = re.split(r"\s+-\s+panoramio\b", title.replace("_", " "), flags=re.I)[0]
    if not re.search(r"\.(?:jpe?g|png|webp)$", title, re.I) or re.search(
            r"portrait|statue|train|tram|airport|station|interior|diagram|map\b|bird|museum|"
            r"platform|railway|billboard|postcard|construction|butterfly|bus\b|signboard|mailbox|"
            r"wildfire|smog|smoke haze|disaster|flood damage|landslide|山火|火灾|烟霾|雾霾|灾后|洪灾|滑坡|"
            r"illustration|generated|rendering|satellite|montage|screenshot|drawing|chart|拼图|卫星|示意图|标本|塑像|地图|站|列车|机场|室内|公交|标志|"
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
    km = distance(city, dict(latitude=point["lat"], longitude=point["lon"]))
    # A panorama of another town must not stand in for the destination.
    if km > SURROUNDING_KM and (not nature or landmark):
        return
    if not local_photo(city, point["lat"], point["lon"], radius=radius):
        return
    info = page["imageinfo"][0]
    ratio = info["width"] / max(info["height"], 1)
    if info["width"] < 960 or not 1.25 <= ratio <= 5:
        return
    url = info.get("thumburl") or info["url"]
    parsed = urlsplit(url)
    if parsed.scheme != "https":
        return
    if flickr:
        if parsed.netloc != "live.staticflickr.com" or not re.fullmatch(r"/\d+/\d+_[a-zA-Z0-9_]+\.jpg",parsed.path):
            return
    elif parsed.netloc not in ("thumb.wikimedia.org","upload.wikimedia.org") or not parsed.path.startswith("/wikipedia/commons/"):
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
    photo = dict(src=url.split("?")[0], title=title, author=author, license=license_name,
                 source=f"https://commons.wikimedia.org/?curid={int(page['pageid'])}", taken=taken)
    if flickr:
        if not re.fullmatch(r"[0-9]+@N[0-9]+",page["owner"]):
            return
        photo.update(source=f"https://www.flickr.com/photos/{page['owner']}/{int(page['pageid'])}/",
                     title=title.removesuffix(".jpg"))
    if km > LOCAL_KM:
        photo["distance_km"] = round(km, 1)
    return score, photo


def _ranked(pages, city, month, *, radius=SURROUNDING_KM):
    choices = []
    for page in pages:
        try:
            result = rank(page, city, month, radius=radius)
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            continue
        if result:
            choices.append(result)
    # Keep local scenery first, even if a regional panorama scores higher.
    choices.sort(key=lambda item: ("distance_km" in item[1], -item[0], item[1].get("distance_km", 0)))
    return [item for _, item in choices[:3]]


def _regional_centers(city):
    """Probe at most two additional 10 km circles when full text is unavailable."""
    lat, lon = city["latitude"], city["longitude"]
    step = 31 / 111.2
    east = step / max(.01, cos(radians(lat)))
    centers = []
    for dy, dx in ((step, 0), (0, east), (-step, 0), (0, -east)):
        y, x = round(lat + dy, 4), round((lon + dx + 180) % 360 - 180, 4)
        if abs(y) < 90 and within_area(city, y, x):
            centers.append((y, x))
        if len(centers) == 2:
            break
    return centers


def covers(lat, lon, month, country, *, timeout=6.0, secondary=None):
    """Prefer local landscapes and bound total wait, including executor queueing.

    secondary(lat, lon, month, country) returns a list of already vetted photo
    dictionaries. The provider must check location, source URL and licensing.
    """
    end = monotonic() + timeout
    city = dict(latitude=lat, longitude=lon, country_code=country)
    coords = round(lat, 4), round(lon, 4)
    pending = {}
    throttled = False
    busy = False

    def collect(seconds):
        nonlocal busy, throttled
        until = min(end, monotonic() + seconds)
        regional = []
        candidates = []
        while pending and (remaining := until - monotonic()) > 0:
            done, _ = wait(pending, timeout=remaining, return_when=FIRST_COMPLETED)
            for job in done:
                source = pending.pop(job)
                try:
                    pages = job.result()
                    if source == "secondary":
                        if pages:
                            return pages[:3]
                    elif source == "regional":
                        regional.extend(pages)
                    else:
                        photos = _ranked(pages, city, month)
                        if photos:
                            return photos
                except (OSError, ValueError) as exc:
                    if getattr(exc, "code", None) == 429:
                        throttled = True
                    if source == "text":
                        busy = True
                    logger.debug("Cover provider %s unavailable: %s", source, exc)
                except Exception:
                    logger.exception("Unexpected %s cover search failure", source)
            if regional:
                candidates = _ranked(regional, city, month, radius=REGIONAL_KM)
                if candidates:
                    # Give an adjacent probe a brief chance to offer a better
                    # seasonal match without waiting for the slowest provider.
                    until = min(until, monotonic() + .18)
            if throttled:
                break
        return candidates

    try:
        if timeout <= 0:
            return []
        pending[_pool.submit(nearby, *coords, False)] = "text"
        photos = collect(.8)
        if photos or throttled or monotonic() >= end:
            return photos
        pending[_pool.submit(nearby, *coords, True)] = "geo"
        photos = collect(.9)
        if photos or throttled or monotonic() >= end:
            return photos
        if secondary:
            pending[_pool.submit(secondary, lat, lon, month, country)] = "secondary"
        if not busy and "text" not in pending.values():
            pending[_pool.submit(nearby, *coords, False, radius=REGIONAL_KM)] = "regional"
            photos = collect(1.2)
            if photos or throttled or monotonic() >= end:
                return photos
        for center in _regional_centers(city):
            if monotonic() < end:
                pending[_pool.submit(nearby, *center, True)] = "regional"
        return collect(timeout)
    finally:
        for job in pending:
            job.cancel()
