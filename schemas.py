from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

THEMES = ("自然", "文化", "美食", "摄影")
MAX_DAYS = 15
Transport = Literal["待定","飞机","火车","高铁","自驾","大巴","当地出发"]


class RouteStop(BaseModel):
    city: str = Field(min_length=2, max_length=100)
    days: int = Field(ge=1, le=MAX_DAYS)
    transport: Literal["智能推荐","高铁","自驾","飞机","大巴","火车"] = "智能推荐"

    @field_validator("city")
    @classmethod
    def clean_city(cls, value):
        if len(value.strip()) < 2:
            raise ValueError("请输入城市名")
        return value.strip()


class TripInput(BaseModel):
    stops: list[RouteStop] = Field(default_factory=list, max_length=MAX_DAYS)
    origin: str = Field(default="", max_length=100)
    return_to: str = Field(default="", max_length=100)
    destination: str = Field(min_length=2, max_length=100)
    start: date
    days: int = Field(ge=1, le=MAX_DAYS)
    travelers: int = Field(ge=1, le=12)
    budget: int = Field(ge=1, le=1000000)
    stay: Literal["智能推荐","经济酒店","舒适酒店","民宿","青旅","度假酒店","已安排"] = "智能推荐"
    rooms: int = Field(default=1, ge=1, le=12)
    nightly: int | None = Field(default=None, ge=1, le=1000000)
    arrival: Transport = "待定"
    departure: Transport = "待定"
    mobility: Literal["智能推荐","公共交通","打车","自驾"] = "智能推荐"
    fare: int | None = Field(default=None, ge=0, le=1000000)
    themes: list[Literal["自然", "文化", "美食", "摄影"]] = Field(default_factory=list, max_length=4)
    landscape: Literal["雪山", "湖泊", "瀑布", "草原", "冰川", "峡谷", ""] = ""
    pace: Literal["慢游", "适中", "充实"] = "适中"
    walk_limit: float | None = Field(default=None, ge=0, le=40)
    must: list[str] = Field(default_factory=list, max_length=15)
    avoid: list[str] = Field(default_factory=list, max_length=15)

    @field_validator("destination")
    @classmethod
    def clean_destination(cls, value):
        value = value.strip()
        if len(value) < 2:
            raise ValueError("请输入城市名")
        return value

    @field_validator("must", "avoid")
    @classmethod
    def clean_places(cls, values):
        return list(dict.fromkeys(value.strip()[:100] for value in values if value.strip()))

    @model_validator(mode="after")
    def check_dates(self):
        if self.stops:
            names = [s.city.removesuffix("市") for s in self.stops]
            if len(names)<2 or len(names)!=len(set(names)):
                raise ValueError("多城路线至少需要两个不同的城市")
            if self.stops[0].city != self.destination or sum(s.days for s in self.stops)!=self.days:
                raise ValueError("请核对首站与各城市天数合计")
        if self.fare is not None and self.fare > self.budget:
            raise ValueError("往返交通预算不能超过全团预算")
        if self.days > 1 and self.stay != "已安排" and self.rooms > self.travelers:
            raise ValueError("房间数不能超过人数")
        if (date.max - self.start).days < self.days - 1:
            raise ValueError("出行日期超出可用范围")
        return self


class Prompt(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    destination: str = Field(default="", max_length=100)


class Revision(BaseModel):
    base_version: str
    day: int = Field(ge=1, le=MAX_DAYS)
    text: str = Field(min_length=1, max_length=400)
    locks: list[str] = Field(default_factory=list, max_length=MAX_DAYS * 5)
