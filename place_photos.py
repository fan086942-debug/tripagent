"""Only exact POI photos or a geochecked article image. No additional AMap calls."""
from collections import OrderedDict
from html import unescape
import re
from threading import Lock
from urllib.parse import urlencode

from map_cache import hourly_cache

_photos = OrderedDict()
_lock = Lock()


def remember_poi(place, photos):
    if not isinstance(photos, list):
        return
    urls = []
    for row in photos[:5]:
        url = row.get("url") if isinstance(row, dict) else None
        if not isinstance(url, str) or len(url) > 2048:
            continue
        if not re.match(r"^https?://[a-z0-9.-]+\.(?:amap\.com|autonavi\.com|isearch\.com\.cn|autonavi\.com\.cn)/", url, re.I):
            continue
        urls.append(dict(src="https:"+url.split(":", 1)[1], title=place["name"],
                         source=place["source_url"], author="高德地图"))
    if urls:
        with _lock:
            _photos[place["id"]] = (place["name"], place["latitude"], place["longitude"], urls[:2])
            _photos.move_to_end(place["id"])
            if len(_photos) > 2048:
                _photos.popitem(last=False)


def place_photos(name, pid, lat, lon, country):
    with _lock:
        poi = _photos.get(pid)
    photos = []
    if poi and poi[0] == name and abs(poi[1]-lat) < .001 and abs(poi[2]-lon) < .001:
        photos.extend(poi[3])
    if name and "|" not in name:
        photos.extend(article_image(name, pid, round(lat, 5), round(lon, 5), country))
    return photos


@hourly_cache(384, fallback=list)
def article_image(name, pid, lat, lon, country):
    from places import fetch_json
    from scenic import distance

    match = re.fullmatch(r"(wiki-|enwiki-|wiki-[a-z]{2,3}-)([1-9]\d{0,10})", pid)
    language = "zh" if country in ("CN", "TW", "HK", "MO") or re.search("[一-鿿]", name) else "en"
    target = dict(titles=name)
    if match:
        prefix, page_id = match.groups()
        language = {"wiki-": "zh", "enwiki-": "en"}.get(prefix, prefix[5:-1])
        target = dict(pageids=page_id)
    params = dict(action="query", prop="coordinates|pageimages", piprop="name",
                  pilicense="free", redirects=1, converttitles=1, format="json", formatversion=2, **target)
    data = fetch_json(f"https://{language}.wikipedia.org/w/api.php?"+urlencode(params), timeout=2)
    page = data["query"]["pages"][0]
    filename = page.get("pageimage", "")
    if not re.search(r"\.(jpe?g|webp|png)$", filename, re.I) or re.search(
            r"flag|logo|\bmap\b|portrait|地图|示意图|标志|徽章", filename, re.I):
        return []
    coords = page["coordinates"][0]
    if distance(dict(latitude=lat, longitude=lon),
                dict(latitude=coords["lat"], longitude=coords["lon"])) > 1:
        return []
    params = dict(action="query", titles="File:"+filename, prop="imageinfo",
                  iiprop="url|extmetadata", iiurlwidth=640, iiextmetadatafilter="Artist|LicenseShortName",
                  format="json", formatversion=2)
    data = fetch_json("https://commons.wikimedia.org/w/api.php?"+urlencode(params), timeout=2)
    info = data["query"]["pages"][0]["imageinfo"][0]
    src, source = info["thumburl"], info["descriptionurl"]
    if not (src.startswith(("https://upload.wikimedia.org/", "https://thumb.wikimedia.org/"))
            and source.startswith("https://commons.wikimedia.org/")):
        return []
    meta = info["extmetadata"]
    author = unescape(re.sub("<[^>]*>", "", meta["Artist"]["value"])).strip()
    license_name = meta["LicenseShortName"]["value"]
    if not author or not license_name:
        return []
    return [dict(src=src, source=source, title=filename, author=author, license=license_name)]
