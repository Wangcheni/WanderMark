import json
import re
from datetime import date
from functools import wraps
from io import BytesIO

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import RequestDataTooBig
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.csrf import csrf_failure as default_csrf_failure
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from PIL import Image, ImageOps, UnidentifiedImageError

from . import offline
from .geometry import COORDINATE_SYSTEM, MAX_LATITUDE, MAX_ROUTE_POINTS, ensure_distinct, point, route_points
from .markdown import MAX_MARKDOWN_LENGTH, journal
from .models import DEFAULT_ROUTE_COLOR, MAX_RECORD_TAGS, MAX_TAG_LENGTH, JournalImage, MapView, Place, Route
from .placesearch import keywords, local_distance, search_geocoder


ROUTE_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
MAX_IMAGE_SIZE = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000


@login_required
@never_cache
@require_GET
def workspace(request):
    home = MapView.objects.filter(owner=request.user).first()
    config = {
        **settings.MAP_CONFIG,
        "coordinateSystem": COORDINATE_SYSTEM,
        "maxLatitude": MAX_LATITUDE,
        "maxRoutePoints": MAX_ROUTE_POINTS,
        "categories": dict(Place.Category.choices),
        "icons": dict(Place.Icon.choices),
        "defaultRouteColor": DEFAULT_ROUTE_COLOR,
        "maxTags": MAX_RECORD_TAGS,
        "maxTagLength": MAX_TAG_LENGTH,
        "offlineMinDownloadZoom": offline.MIN_DOWNLOAD_ZOOM,
        "offlineMaxZoom": offline.MAX_ZOOM,
    }
    if home:
        config.update(center=[home.latitude, home.longitude], zoom=home.zoom)
    return render(request, "workspace.html", {"map_config": config})


def api_error(message, status, fields=None):
    return JsonResponse({"message": message, "fields": fields or {}}, status=status)


def csrf_failure(request, reason=""):
    if request.path.startswith("/api/"):
        return api_error("会话校验失败，请重新登录后重试。", 403)
    return default_csrf_failure(request, reason=reason)


def signed_in_api(view):
    @wraps(view)
    @never_cache
    def authenticated(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return api_error("登录已失效，请登录后重试。", 401)
        return view(request, *args, **kwargs)

    return authenticated


def json_body(request):
    if request.content_type != "application/json":
        raise ValueError("请求必须使用 JSON。")
    try:
        data = json.loads(request.body)
    except (ValueError, RecursionError, RequestDataTooBig) as error:
        raise ValueError("请求内容不是有效的 JSON，或超过大小限制。") from error
    if not isinstance(data, dict):
        raise ValueError("请求必须是 JSON 对象。")
    return data


def valid_text(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def linked_route_points(raw_points, owner):
    points = route_points(raw_points)
    ids = {node["place_id"] for node in points if "place_id" in node}
    places = Place.objects.filter(owner=owner, coordinate_system=COORDINATE_SYSTEM).in_bulk(ids)
    if ids - places.keys():
        raise ValueError("路线关联的图钉已不存在，请重新选择。")
    for node in points:
        place = places.get(node.get("place_id"))
        if place:
            node.update(lat=place.latitude, lng=place.longitude)
    return ensure_distinct(points)


def update_linked_routes(place, detach=False):
    for route in Route.objects.filter(owner_id=place.owner_id, coordinate_system=COORDINATE_SYSTEM):
        linked = [node for node in route.points if node.get("place_id") == place.pk]
        if not linked:
            continue
        for node in linked:
            node.update(lat=place.latitude, lng=place.longitude)
            if detach:
                node.pop("place_id")
        route.save(update_fields=["points", "updated_at"])


def record_fields(data, model, owner, record=None):
    errors = {}
    values = {}
    name = data.get("name")
    if valid_text(name, 120) and name.strip() and "\x00" not in name:
        values["name"] = name.strip()
    else:
        errors["name"] = "请输入 1 至 120 个字符的名称。"

    try:
        value = data.get("date")
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        values["date"] = parsed
    except (TypeError, ValueError):
        errors["date"] = "请选择有效的日期。"

    if data.get("coordinate_system") == COORDINATE_SYSTEM:
        values["coordinate_system"] = COORDINATE_SYSTEM
    else:
        errors["coordinate_system"] = "请使用 WGS 84 地图坐标。"

    tags = data.get("tags", record.tags if record else [])
    if isinstance(tags, list) and len(tags) <= MAX_RECORD_TAGS and all(
        isinstance(tag, str) and valid_text(tag.strip(), MAX_TAG_LENGTH) and tag.strip()
        and not re.search(r"[\x00\r\n,，、]", tag) for tag in tags
    ):
        values["tags"] = list(dict.fromkeys(tag.strip() for tag in tags))
    else:
        errors["tags"] = f"最多可添加 {MAX_RECORD_TAGS} 个标签，每个标签最多 {MAX_TAG_LENGTH} 个字符。"

    if model is Place:
        category = data.get("category")
        if category in Place.Category.values:
            values["category"] = category
        else:
            errors["category"] = "请选择地点类型。"
        icon = data.get("icon", record.icon if record else Place.Icon.AUTO)
        if icon in Place.Icon.values:
            values["icon"] = icon
        else:
            errors["icon"] = "请选择有效的图钉样式。"
        markdown = data.get("markdown", "")
        if valid_text(markdown, MAX_MARKDOWN_LENGTH):
            values["markdown"] = markdown
        else:
            errors["markdown"] = f"Markdown 日志最多可以有 {MAX_MARKDOWN_LENGTH} 个字符。"
        try:
            position = point(data.get("position"))
            values.update(latitude=position["lat"], longitude=position["lng"])
        except ValueError as error:
            errors["position"] = str(error)
    else:
        color = data.get("color", record.color if record else DEFAULT_ROUTE_COLOR)
        if isinstance(color, str) and ROUTE_COLOR.fullmatch(color):
            values["color"] = color.lower()
        else:
            errors["color"] = "路线颜色应为六位十六进制色值。"
        try:
            values["points"] = linked_route_points(data.get("points"), owner)
        except ValueError as error:
            errors["points"] = str(error)
    return values, errors


def serialize(record, detail=False):
    result = {
        "id": record.pk,
        "name": record.name,
        "date": record.date.isoformat(),
        "tags": record.tags,
        "coordinate_system": record.coordinate_system,
        "created_at": record.created_at.isoformat(),
        "updated_at": record.updated_at.isoformat(),
    }
    if isinstance(record, Place):
        result.update(category=record.category, icon=record.icon, position={"lat": record.latitude, "lng": record.longitude})
        if detail:
            result.update(markdown=record.markdown, html=journal.render(record.markdown))
    else:
        result.update(points=record.points, color=record.color)
    return result


@signed_in_api
@require_http_methods(["GET", "POST"])
@transaction.atomic
def collection(request, model):
    if request.method == "GET":
        records = model.objects.filter(owner=request.user, coordinate_system=COORDINATE_SYSTEM)
        if model is Place:
            records = records.defer("markdown")
        return JsonResponse({"items": [serialize(record) for record in records]})
    try:
        values, errors = record_fields(json_body(request), model, request.user)
    except ValueError as error:
        return api_error(str(error), 400)
    if errors:
        return api_error("请检查表单内容。", 400, errors)
    record = model.objects.create(owner=request.user, **values)
    return JsonResponse(serialize(record, detail=True), status=201)


@signed_in_api
@require_http_methods(["GET", "PUT", "DELETE"])
@transaction.atomic
def detail(request, model, pk):
    records = model.objects.filter(owner=request.user, coordinate_system=COORDINATE_SYSTEM, pk=pk)
    record = records.first()
    if record is None:
        return api_error("记录不存在。", 404)
    if request.method == "DELETE":
        if model is Place:
            update_linked_routes(record, detach=True)
        records.delete()
        return HttpResponse(status=204)
    if request.method == "PUT":
        try:
            values, errors = record_fields(json_body(request), model, request.user, record)
        except ValueError as error:
            return api_error(str(error), 400)
        if errors:
            return api_error("请检查表单内容。", 400, errors)
        values["updated_at"] = timezone.now()
        if not records.update(**values):
            return api_error("记录不存在。", 404)
        moved = model is Place and (record.latitude, record.longitude) != (values["latitude"], values["longitude"])
        for field, value in values.items():
            setattr(record, field, value)
        if moved:
            update_linked_routes(record)
    return JsonResponse(serialize(record, detail=True))


@signed_in_api
@require_POST
def preview(request):
    try:
        markdown = json_body(request).get("markdown")
    except ValueError as error:
        return api_error(str(error), 400)
    if not valid_text(markdown, MAX_MARKDOWN_LENGTH):
        return api_error(f"请输入不超过 {MAX_MARKDOWN_LENGTH} 个字符的 Markdown。", 400)
    return JsonResponse({"html": journal.render(markdown)})


@signed_in_api
@require_http_methods(["PUT"])
def save_map_view(request):
    try:
        data = json_body(request)
        position = point(data.get("position"))
        zoom = data.get("zoom")
        if type(zoom) not in (float, int) or not 2 <= zoom <= 19:
            raise ValueError("请选择地图支持的缩放级别。")
    except ValueError as error:
        return api_error(str(error), 400)
    MapView.objects.update_or_create(
        owner=request.user,
        defaults={"latitude": position["lat"], "longitude": position["lng"], "zoom": zoom},
    )
    return JsonResponse({"center": [position["lat"], position["lng"]], "zoom": zoom})


@signed_in_api
@require_GET
def search(request):
    query = request.GET.get("q", "").strip()
    if not valid_text(query, 120) or not query or "\x00" in query:
        return api_error("请输入 1 至 120 个字符的地名、道路或店铺名称。", 400)
    scope = request.GET.get("scope", "nearby")
    if scope not in {"nearby", "all", "saved"}:
        return api_error("请选择有效的搜索范围。", 400)
    center = settings.CAMPUS_POSITION
    if "lat" in request.GET or "lng" in request.GET:
        try:
            center = point({field: float(request.GET.get(field, "")) for field in ("lat", "lng")})
        except ValueError as error:
            return api_error(str(error), 400)
    match = Q()
    for term in keywords(query):
        match |= Q(name__icontains=term)
    places = Place.objects.filter(match, owner=request.user).defer("markdown")
    local = [{
        "id": place.pk,
        "name": place.name,
        "subtitle": "我的地点",
        "position": {"lat": place.latitude, "lng": place.longitude},
    } for place in places]
    local.sort(key=lambda result: local_distance(result["position"], center))
    local = local[:6]
    compact = "".join(query.split())
    if compact in {"河海大学", "河海大学江宁", "河海大学江宁校区", "河海大学(江宁校区)", "佛城西路8号"}:
        local.append({"name": "河海大学江宁校区", "subtitle": "佛城西路 8 号", "position": settings.CAMPUS_POSITION})
    online, status = search_geocoder(query, center, scope)
    if local and local[-1]["position"] == settings.CAMPUS_POSITION:
        online = [result for result in online if result["position"] != settings.CAMPUS_POSITION]
    return JsonResponse({"items": local + online, "onlineStatus": status})


@signed_in_api
@require_POST
def upload_image(request):
    uploaded = request.FILES.get("image")
    if uploaded is None or not 0 < uploaded.size <= MAX_IMAGE_SIZE:
        return api_error("请选择一张 8 MB 以内的 JPG、PNG 或 WebP 图片。", 400)
    try:
        with Image.open(uploaded, formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                return api_error("图片最多可以有 2500 万像素。", 400)
            normalized = ImageOps.exif_transpose(image)
            normalized.thumbnail((3200, 3200))
            mode = "RGBA" if normalized.has_transparency_data else "RGB"
            output = BytesIO()
            normalized.convert(mode).save(output, format="WEBP", quality=88)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return api_error("图片无法读取。请选择有效的 JPG、PNG 或 WebP 图片。", 400)
    image = JournalImage.objects.create(owner=request.user, data=output.getvalue())
    return JsonResponse({"url": reverse("journal-image", args=[image.pk])}, status=201)


@signed_in_api
@require_GET
def journal_image(request, pk):
    image = JournalImage.objects.filter(owner=request.user, pk=pk).first()
    if image is None:
        return HttpResponse(status=404)
    return HttpResponse(image.data, content_type="image/webp")
