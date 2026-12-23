"""Date-specific planning hints. Unavailable data never implies a venue is open."""
from datetime import date, timedelta
from functools import lru_cache
from urllib.parse import urlencode
from dataclasses import replace
import os
import re

from map_cache import hourly_cache
from places import fetch_json

WEEK = "Mo Tu We Th Fr Sa Su".split()


@lru_cache(maxsize=2048)
def windows(note, weekday):
    """Return None for unsupported rules, () for closed, otherwise time intervals."""
    if not note:
        return None
    if note == "24/7":
        return ((0,1440),)
    result = ()
    for part in note.split(";"):
        fields = part.strip().split(maxsplit=1)
        if not fields:
            return None
        hours = fields[-1]
        days = set()
        if len(fields)==2:
            for span in fields[0].split(","):
                pair = span.split("-")
                if len(pair)>2 or not all(d in WEEK for d in pair):
                    return None
                a,b = WEEK.index(pair[0]), WEEK.index(pair[-1])
                days.update((a+i)%7 for i in range((b-a)%7+1))
        intervals = []
        if hours not in ("off","closed"):
            for slot in hours.split(","):
                m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-4]):([0-5]\d)",slot.strip())
                if not m:
                    return None
                h,mn,h2,mn2 = map(int,m.groups())
                a,b = h*60+mn,h2*60+mn2
                if not a<b<=1440:
                    return None
                intervals.append((a,b))
        elif not days:
            return None
        if not days or weekday in days:
            result = tuple(intervals)
    return result


def hours_for(p,weekday):
    if weekday in p.closed:
        return ()
    if p.opening:
        return (p.opening,)
    return windows(p.opening_note,weekday)


@hourly_cache(64)
def mapped_hours(lat,lon):
    endpoint = os.getenv("TRIPAGENT_OVERPASS_URL","https://overpass-api.de/api/interpreter")
    if not endpoint:
        return {}
    query = (f'[out:json][timeout:5];nwr(around:15000,{lat},{lon})["opening_hours"]["name"]'
             '[~"^(tourism|leisure|amenity)$"~"^(attraction|gallery|museum|park|garden|zoo|aquarium|theme_park|marketplace|viewpoint)$"];out center 200;')
    try:
        rows = fetch_json(endpoint+"?"+urlencode({"data":query}), timeout=4)["elements"]
        result = {}
        for row in rows:
            tags = row["tags"]
            loc = row.get("center",row)
            for name in {tags.get("name:zh"),tags.get("name")} - {None}:
                result.setdefault(name,[]).append((loc["lat"],loc["lon"],tags["opening_hours"],f'https://www.openstreetmap.org/{row["type"]}/{row["id"]}'))
        return result
    except (OSError,KeyError,TypeError,AttributeError,ValueError):
        return {}


def enrich_hours(city,places):
    if city.get("latitude") is None or not city.get("country_code"):
        return places
    rows = mapped_hours(round(city["latitude"],4),round(city["longitude"],4))
    def enrich(p):
        if p.opening or p.opening_note or p.latitude is None:
            return p
        matches = [(note,url) for lat,lon,note,url in rows.get(p.name,[])
                   if abs(lat-p.latitude)<.002 and abs(lon-p.longitude)<.002]
        if len(matches)==1:
            return replace(p,opening_note=matches[0][0],hours_url=matches[0][1])
        return p
    return tuple(map(enrich,places))


@hourly_cache(64)
def forecast(lat,lon,today):
    query = urlencode(dict(latitude=lat,longitude=lon,timezone="auto",forecast_days=16,
                           daily="precipitation_probability_max,sunrise,sunset"))
    try:
        data = fetch_json("https://api.open-meteo.com/v1/forecast?"+query,timeout=3)["daily"]
        result = {}
        for day,rain,rise,setting in zip(data["time"],data["precipitation_probability_max"],data["sunrise"],data["sunset"]):
            if type(rain) not in (int,float) or not 0<=rain<=100:
                continue
            hint = {"rain":round(rain)}
            if rise and setting:
                for k,v in (("sunrise",rise),("sunset",setting)):
                    h,m = map(int,v.split("T")[1].split(":")[:2])
                    hint[k]=h*60+m
            result[day]=hint
        return result
    except (OSError,ValueError,IndexError,TypeError,KeyError):
        return {}


def travel_weather(city,trip):
    today = date.today()
    if (city.get("latitude") is None or trip.start>today+timedelta(days=15)
            or trip.start+timedelta(days=trip.days)<=today):
        return {}
    return forecast(round(city["latitude"],3),round(city["longitude"],3),today)
