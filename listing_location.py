"""Occasional public-landmark search for a single-process classroom demo."""
import json
import os
import time
from threading import Lock
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from services import location

_cache = {}
_lock = Lock()
_last = -100.0

def lookup(query):
    global _last
    endpoint = os.getenv("PHOTON_URL", "https://photon.komoot.io/api/").strip()
    if not endpoint.startswith("https://"):
        raise OSError("Search disabled")
    key = query.casefold()
    with _lock:
        now = time.monotonic()
        if key in _cache and now - _cache[key][0] < 3600:
            return _cache[key][1]
        if now - _last < 2:
            return None
        _last = now
    url = endpoint + "?" + urlencode({"q": query, "limit": 5, "lang": "en"})
    req = Request(url, headers={"User-Agent": "FindPartner-MCA-Demo/1.0", "Accept":"application/json"})
    with urlopen(req, timeout=15) as response:
        data = json.loads(response.read(250000))
    if not isinstance(data, dict) or not isinstance(data.get("features"), list):
        raise ValueError("Invalid search response")
    items = []
    for feature in data["features"][:5]:
        try:
            x, y = feature["geometry"]["coordinates"]
            lat, lng = location(y, x)
            if lat is None:
                continue
            props = feature["properties"]
            parts = [props.get(k) for k in ("name","street","district","city","county","state","postcode","country")]
            label = ", ".join(dict.fromkeys(str(v) for v in parts if v))
            if label:
                items.append(dict(label=label[:300], lat=lat, lng=lng))
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            continue
    with _lock:
        if len(_cache) >= 128:
            _cache.pop(next(iter(_cache)))
        _cache[key] = (now, items)
    return items
