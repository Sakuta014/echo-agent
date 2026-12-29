"""Server-side lookups. Only fixed endpoints receive queries, never result URLs."""
import json
import os
import re
import xml.etree.ElementTree as ET
from functools import partial

import aiohttp

from packages.harness.tools import Tool

TAVILY = "https://api.tavily.com/search"
BING = "https://www.bing.com/search"
GEO = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
# Avoid an extra round trip for common cities. Other locations use GeoNames.
CITIES = {"北京": (39.90, 116.41), "上海": (31.23, 121.47), "广州": (23.13, 113.26),
          "深圳": (22.54, 114.06), "杭州": (30.27, 120.15), "成都": (30.57, 104.07),
          "伦敦": (51.51, -0.13), "纽约": (40.71, -74.01), "东京": (35.68, 139.69),
          "香港": (22.32, 114.17), "台北": (25.03, 121.56), "新加坡": (1.35, 103.82),
          "西安": (34.26, 108.94), "天津": (39.13, 117.20), "长沙": (28.23, 112.94),
          "武汉": (30.59, 114.30), "南京": (32.06, 118.80), "重庆": (29.56, 106.55)}


async def fetch(http, url, **params):
    async with http.get(url, params=params, allow_redirects=False,
                        timeout=aiohttp.ClientTimeout(total=4)) as response:
        if response.status != 200:
            raise RuntimeError("查询服务不可用")
        data = bytearray()
        async for block in response.content.iter_chunked(16384):
            data.extend(block)
            if len(data) > 512000:
                raise ValueError("响应过大")
        return bytes(data)


async def web_search(http, query):
    query = query.strip()
    if not query:
        return "搜索关键词为空。"
    if key := os.getenv("TAVILY_API_KEY"):
        async with http.post(TAVILY, allow_redirects=False,
                             timeout=aiohttp.ClientTimeout(total=7),
                             headers={"Authorization": f"Bearer {key}"},
                             json={"query": query, "max_results": 3, "search_depth": "basic"}) as response:
            if response.status != 200:
                raise RuntimeError("搜索服务不可用")
            items = (await response.json())["results"]
            results = [{"title": item["title"][:120], "url": item["url"][:500],
                        "summary": item["content"][:300]} for item in items[:3]]
            return json.dumps(results, ensure_ascii=False) if results else "未找到相关网页。"
    data = await fetch(http, BING, q=query, format="rss")
    if b"<!DOCTYPE" in data.upper():
        raise ValueError("无效搜索响应")
    root = ET.fromstring(data)
    if root.tag != "rss":
        raise ValueError("无效搜索响应")
    # RSS sometimes returns a generic or unrelated feed. Require some lexical overlap.
    tokens = set(re.findall(r"[a-z0-9]+|[一-鿿]", query.casefold()))
    results = []
    for item in root.findall("./channel/item"):
        link = item.findtext("link", "")
        haystack = " ".join([link, item.findtext("title", ""), item.findtext("description", "")]).casefold()
        if tokens and not any(token in haystack for token in tokens):
            continue
        if link.startswith(("https://", "http://")) and len(link) <= 500:
            results.append({"title": item.findtext("title", "")[:120], "url": link,
                            "summary": item.findtext("description", "")[:260]})
        if len(results) == 3:
            break
    return json.dumps(results, ensure_ascii=False) if results else "没有可靠的搜索结果，请尝试其他关键词。"


def condition(code):
    if code in (0, 1, 2, 3):
        return ("晴", "大部晴朗", "多云", "阴")[code]
    if code in (45, 48):
        return "雾"
    if code in (56, 57, 66, 67):
        return "冻雨"
    if 51 <= code <= 55:
        return "毛毛雨"
    if code in (61, 63, 65):
        return {61: "小雨", 63: "中雨", 65: "大雨"}[code]
    if 71 <= code <= 77 or code in (85, 86):
        return "雪"
    if code in (80, 81, 82):
        return "阵雨"
    if code in (95, 96, 99):
        return "雷暴"
    return "天气现象未知"


async def get_weather(http, city, day=0):
    city = city.strip().removesuffix("市")
    day = int(day)
    if city in CITIES:
        lat, lon = CITIES[city]
    else:
        found = json.loads(await fetch(http, GEO, name=city, language="zh", count=1))
        if not found.get("results"):
            return "未找到城市，请补充城市名称。"
        loc = found["results"][0]
        lat, lon = loc["latitude"], loc["longitude"]
        city = " ".join(loc.get(key, "") for key in ("country", "admin1", "name"))
    data = json.loads(await fetch(http, FORECAST, latitude=lat, longitude=lon, timezone="auto",
        current="temperature_2m,weather_code", forecast_days=3,
        daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"))
    daily = data["daily"]
    result = {"来源": "Open-Meteo", "地点": city, "日期": daily["time"][day],
              "预报": condition(daily["weather_code"][day]),
              "最低℃": daily["temperature_2m_min"][day], "最高℃": daily["temperature_2m_max"][day],
              "最高降水概率%": daily["precipitation_probability_max"][day]}
    if day == 0:
        now = data["current"]
        result["当前"] = [now["time"], condition(now["weather_code"]), now["temperature_2m"], "℃"]
    return json.dumps(result, ensure_ascii=False)


def online_tools(http):
    return (
        Tool("web_search", "搜索公开网页，返回标题、链接和摘要。禁止提交私人信息。",
             {"type":"object", "properties":{"query":{"type":"string", "minLength":1, "maxLength":180}},
              "required":["query"], "additionalProperties":False}, partial(web_search, http)),
        Tool("get_weather", "查询城市当前天气或未来两天天气。day 为今天 0、明天 1、后天 2。",
             {"type":"object", "properties":{"city":{"type":"string","minLength":1,"maxLength":60},
              "day":{"type":"integer","minimum":0,"maximum":2}},
              "required":["city"], "additionalProperties":False}, partial(get_weather, http)),
    )
