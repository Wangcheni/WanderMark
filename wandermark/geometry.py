MAX_LATITUDE = 85.05112878
COORDINATE_SYSTEM = "WGS84"
MAX_ROUTE_POINTS = 5000
MAX_NODE_NOTE = 500


def point(value):
    if not isinstance(value, dict):
        raise ValueError("请在地图上选择位置。")
    lat, lng = value.get("lat"), value.get("lng")
    if type(lat) not in (int, float) or not -MAX_LATITUDE <= lat <= MAX_LATITUDE:
        raise ValueError("纬度超出地图范围。")
    if type(lng) not in (int, float) or not -180 <= lng <= 180:
        raise ValueError("经度超出地图范围。")
    return {"lat": lat, "lng": lng}


def route_points(value):
    if not isinstance(value, list) or len(value) < 2:
        raise ValueError("请在地图上选择至少两个不同的点。")
    if len(value) > MAX_ROUTE_POINTS:
        raise ValueError(f"每条路线最多可以有 {MAX_ROUTE_POINTS} 个点。")
    points = [route_node(position) for position in value]
    return ensure_distinct(points)


def ensure_distinct(points):
    if len({(p["lat"], -180 if p["lng"] == 180 else p["lng"]) for p in points}) < 2:
        raise ValueError("请在地图上选择至少两个不同的点。")
    return points


def route_node(value):
    position = point(value)
    note = value.get("note", "")
    if not isinstance(note, str) or len(note) > MAX_NODE_NOTE:
        raise ValueError(f"每个节点的批注最多 {MAX_NODE_NOTE} 个字符。")
    try:
        note.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError("节点批注包含无效字符。") from error
    if note.strip():
        position["note"] = note.strip()
    place_id = value.get("place_id")
    if place_id is not None:
        if type(place_id) is not int or not 1 <= place_id <= 2**63 - 1:
            raise ValueError("节点关联的图钉无效。")
        position["place_id"] = place_id
    return position
