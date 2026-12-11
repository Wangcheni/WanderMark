import json
import re
from hashlib import sha256
from math import cos, radians, sqrt
from threading import Lock
from time import monotonic, sleep
from unicodedata import normalize
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache

from .geometry import point


search_lock = Lock()
last_query = None
NEARBY_KM = 30
REGION_LAYERS = ("locality", "district", "city", "county", "state", "other")
REGION_LANDMARKS = {"leisure", "natural", "tourism", "water", "waterway"}


def keywords(query):
    original = normalize("NFKC", query).strip()
    short = re.sub(r"(?:超级市场|购物广场|超市)$", "", original).strip()
    return [original, short] if len(short) >= 2 and short != original else [original]


def local_distance(position, center):
    lat_delta = position["lat"] - center["lat"]
    lng_delta = (position["lng"] - center["lng"] + 180) % 360 - 180
    return 111 * sqrt(lat_delta**2 + (lng_delta * cos(radians(center["lat"])))**2)


def photon_features(endpoint, params):
    global last_query
    if last_query is not None:
        sleep(max(0, 1 - (monotonic() - last_query)))
    last_query = monotonic()
    request = Request(f"{endpoint}?{urlencode(params, doseq=True)}", headers={"User-Agent": "WanderMark/1.2 personal map search"})
    with urlopen(request, timeout=4) as response:
        return json.loads(response.read(1_000_000))["features"][:12]


def query_photon(endpoint, term, center, nearby):
    lat, lng = center["lat"], center["lng"]
    params = {"q": term, "limit": 12, "lat": lat, "lon": lng, "zoom": 12, "location_bias_scale": .15}
    if nearby:
        span = NEARBY_KM / 111
        width = span / max(.08, cos(radians(lat)))
        if -180 <= lng - width and lng + width <= 180:
            params["bbox"] = f"{lng-width:.4f},{max(-85,lat-span):.4f},{lng+width:.4f},{min(85,lat+span):.4f}"
    items = []
    seen = set()
    for result in photon_features(endpoint, params):
        properties = result["properties"]
        result_lng, result_lat = result["geometry"]["coordinates"]
        position = point({"lat": result_lat, "lng": result_lng})
        if nearby and local_distance(position, center) > NEARBY_KM:
            continue
        name = properties.get("name") or properties.get("street") or properties.get("city") or "地图地点"
        address = dict.fromkeys(properties.get(field) for field in ("street", "district", "city", "state", "country"))
        subtitle = " · ".join(part for part in address if part and part != name)
        key = (name, round(result_lat, 4), round(result_lng, 4))
        if key not in seen:
            items.append({"name": name, "subtitle": subtitle, "position": position})
            seen.add(key)
    if nearby:
        items.sort(key=lambda item: local_distance(item["position"], center))
    return items[:8]


def regional_terms(query):
    original = normalize("NFKC", query).strip()
    match = re.fullmatch(r"([\u4e00-\u9fff]{2,5}[市州])([\u4e00-\u9fff]{2,})", original)
    if not match:
        match = re.fullmatch(r"([\u4e00-\u9fff]{2})([\u4e00-\u9fff]{2,})", original)
    return [original, " ".join(match.groups())] if match else [original]


def region_matches(results):
    for result in results:
        try:
            properties = result["properties"]
            name = properties["name"]
            lng, lat = result["geometry"]["coordinates"]
            position = point({"lat": lat, "lng": lng})
        except (KeyError, TypeError, ValueError):
            continue
        if not isinstance(name, str) or not name.strip():
            continue
        address = dict.fromkeys(properties[field] for field in ("district", "city", "county", "state", "country")
                                if isinstance(properties.get(field), str) and properties[field] != name)
        category = properties.get("osm_key")
        yield {
            "name": name, "subtitle": " · ".join(address), "position": position,
            "extent": properties.get("extent"), "kind": properties.get("type"),
            "administrative": category in {"place", "boundary"},
            "landmark": category in REGION_LANDMARKS,
        }


def query_regions(endpoint, query, center):
    params = {"limit": 12, "lat": center["lat"], "lon": center["lng"], "zoom": 10,
              "location_bias_scale": .35, "layer": REGION_LAYERS}
    items = []
    terms = regional_terms(query)
    for term in terms:
        items.extend(region_matches(photon_features(endpoint, {**params, "q": term})))
        if any(item["administrative"] for item in items):
            break
    if not items:
        params.pop("layer")
        items.extend(region_matches(photon_features(endpoint, {**params, "q": terms[0]})))
    geographic = [item for item in items if item["administrative"] or item["landmark"]]
    unique = {}
    for item in sorted(geographic or items, key=lambda item: not item["administrative"]):
        position = item["position"]
        key = (item["name"], round(position["lat"], 3), round(position["lng"], 3))
        unique.setdefault(key, item)
    return list(unique.values())[:8]


def search_geocoder(query, center, scope):
    endpoint = settings.GEOCODER_URL
    if not endpoint or scope == "saved":
        return [], "disabled"
    nearby = scope == "nearby"
    identity = f"{endpoint}|{query.casefold()}|{center['lat']:.3f},{center['lng']:.3f}|{scope}"
    cache_key = "photon:" + sha256(identity.encode()).hexdigest()
    items = cache.get(cache_key)
    if items is not None:
        return items, "ready"
    if not search_lock.acquire(blocking=False):
        return [], "busy"
    try:
        if scope == "regions":
            items = query_regions(endpoint, query, center)
        else:
            for term in keywords(query):
                items = query_photon(endpoint, term, center, nearby)
                if items:
                    break
    except (OSError, ValueError, KeyError, TypeError):
        return [], "unavailable"
    finally:
        search_lock.release()
    cache.set(cache_key, items, timeout=12 * 60 * 60)
    return items, "ready"
