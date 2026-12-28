"""Discover photos by nearby encyclopedia articles and optional Flickr geotags."""
from concurrent.futures import ThreadPoolExecutor, wait
import os
import re
from urllib.parse import urlencode

from covers import rank, REGIONAL_KM
from places import fetch_json
from map_cache import hourly_cache

_sources = ThreadPoolExecutor(max_workers=4, thread_name_prefix="photo-source")


@hourly_cache(96)
def article_photos(lat, lon):
    params = dict(action="query", generator="geosearch", ggscoord=f"{lat}|{lon}",
                  ggsradius=10000, ggslimit=50, prop="pageimages", piprop="name",
                  pilimit=50, pilicense="free", format="json", formatversion=2)
    result = fetch_json("https://en.wikipedia.org/w/api.php?"+urlencode(params),timeout=2)
    names = list(dict.fromkeys(p["pageimage"] for p in result.get("query",{}).get("pages",[])
                               if re.search(r"\.(jpg|jpeg|png|webp)$", p.get("pageimage",""),re.I)
                               and not re.search(r"station|flag|map\b|logo|portrait|车站|地图",p["pageimage"],re.I)))
    if not names:
        return []
    # Article coordinates do not establish where a picture was taken.
    # Fetch original file coordinates, dates and author independently.
    params = dict(action="query", titles="|".join("File:"+n for n in names[:15]),
                  prop="imageinfo|coordinates", colimit=50, iiprop="url|size|extmetadata",
                  iiurlwidth=1280,iiextmetadatafilter="LicenseShortName|Artist|DateTimeOriginal",
                  format="json",formatversion=2)
    return fetch_json("https://commons.wikimedia.org/w/api.php?"+urlencode(params),
                      timeout=2).get("query",{}).get("pages",[])


@hourly_cache(64, fallback=list)
def flickr_photos(lat,lon):
    # Keep the credential server-side and out of exception logging.
    params = dict(method="flickr.photos.search",api_key=os.environ["TRIPAGENT_FLICKR_KEY"],
                  lat=lat,lon=lon,radius=32,radius_units="km",media="photos",content_type=1,
                  safe_search=1,license="4,5",has_geo=1,sort="interestingness-desc",
                  extras="license,date_taken,owner_name,geo,url_l",per_page=40,format="json",nojsoncallback=1)
    response = fetch_json("https://www.flickr.com/services/rest/?"+urlencode(params),timeout=3)
    if response.get("stat") == "fail":
        raise ValueError("Flickr unavailable")
    result = []
    for row in response["photos"]["photo"]:
        try:
            license_name = {"4":"CC BY 2.0","5":"CC BY-SA 2.0"}[str(row["license"])]
            if int(row["accuracy"])<11 or not row["title"] or str(row.get("datetakenunknown"))=="1":
                continue
            info = dict(width=int(row["width_l"]),height=int(row["height_l"]),url=row["url_l"],
                        extmetadata=dict(Artist=dict(value=row["ownername"]),LicenseShortName=dict(value=license_name),
                                         DateTimeOriginal=dict(value=row["datetaken"])))
            point = dict(lat=float(row["latitude"]),lon=float(row["longitude"]))
            result.append(dict(pageid=row["id"],owner=row["owner"],title=row["title"]+".jpg",
                               coordinates=[point],imageinfo=[info]))
        except (KeyError,ValueError,TypeError):
            continue
    return result


def additional_photos(lat,lon,month,country):
    city = dict(latitude=lat,longitude=lon,country_code=country)
    coords = round(lat,4),round(lon,4)
    jobs = {_sources.submit(article_photos,*coords):False}
    if os.getenv("TRIPAGENT_FLICKR_KEY"):
        jobs[_sources.submit(flickr_photos,*coords)] = True
    done,pending = wait(jobs,timeout=3.8)
    for job in pending:
        job.cancel()
    picks = {}
    for job in done:
        if job.exception():
            continue
        for page in job.result():
            try:
                hit = rank(page,city,month,radius=REGIONAL_KM,flickr=jobs[job])
                if hit:
                    score,photo = hit
                    picks[photo["src"]] = (score,photo)
            except (KeyError,IndexError,ValueError,AttributeError,TypeError):
                continue
    ranked = sorted(picks.values(),key=lambda pair:("distance_km" in pair[1],-pair[0],pair[1]["src"]))
    return [photo for _,photo in ranked[:3]]
