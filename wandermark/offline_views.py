import gzip
import sqlite3
from contextlib import closing
from math import cos, radians

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import DatabaseError
from django.http import FileResponse, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from . import offline
from .geometry import MAX_LATITUDE, point
from .models import OfflineMap
from .placesearch import search_geocoder
from .views import api_error, json_body, signed_in_api, valid_text


EMPTY_TILE = gzip.compress(b"", mtime=0)
STATUS_LABELS = {
    "queued": "排队中",
    "running": "正在下载",
    "ready": "已保存",
    "error": "下载中断",
    "paused": "等待续传",
}
CENTER_RADII = {"city": 12, "county": 8, "district": 4}


@login_required
@never_cache
@require_GET
def manage_maps(request):
    packs = list(OfflineMap.objects.filter(owner=request.user))
    items = []
    for pack in packs:
        item = serialize(pack)
        item["label"] = STATUS_LABELS[item["state"]]
        item["size_mb"] = pack.size / 1_000_000
        item["created_at"] = pack.created_at
        item["busy"] = item["state"] in {"queued", "running"}
        items.append(item)
    return render(request, "offline_manage.html", {
        "items": items,
        "ready_count": sum(item["state"] == "ready" for item in items),
        "total_mb": sum(pack.size for pack in packs) / 1_000_000,
        "deleted": request.GET.get("deleted") == "1",
    })


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def delete_map(request, pk):
    pack = get_object_or_404(OfflineMap, pk=pk, owner=request.user)
    context = {"pack": pack, "busy": offline.status(pack) in {"queued", "running"}}
    if request.method == "GET":
        return render(request, "offline_delete.html", context)
    try:
        offline.remove_pack(pack)
    except offline.DownloadInProgress:
        context["busy"] = True
        return render(request, "offline_delete.html", context, status=409)
    except (OSError, DatabaseError):
        context["error"] = "暂时无法完成删除，请返回列表刷新后再试。"
        return render(request, "offline_delete.html", context, status=500)
    return HttpResponseRedirect(reverse("offline-manage") + "?deleted=1")


def serialize(pack):
    return {
        "id": str(pack.pk), "name": pack.name, "bounds": pack.bounds, "zoom": pack.zoom, "minZoom": offline.MIN_ZOOM,
        "state": offline.status(pack), "total": pack.tiles_total, "done": pack.tiles_done,
        "size": pack.size, "error": pack.error,
    }


def region_option(result):
    bounds = None
    try:
        west, north, east, south = result["extent"]
        bounds = offline.validate_bounds([west, south, east, north])
    except (ValueError, TypeError):
        pass
    radius = None
    if bounds is None:
        radius = CENTER_RADII.get(result["kind"], 2)
        lat, lng = result["position"]["lat"], result["position"]["lng"]
        span = radius / 111
        width = span / cos(radians(lat))
        bounds = offline.validate_bounds([
            max(-180, lng - width), max(-MAX_LATITUDE, lat - span),
            min(180, lng + width), min(MAX_LATITUDE, lat + span),
        ])
    return {
        "name": result["name"], "subtitle": result["subtitle"], "bounds": bounds,
        "radiusKm": radius, "levels": offline.download_levels(bounds),
    }


@signed_in_api
@require_GET
def regions(request):
    query = request.GET.get("q", "").strip()
    if not valid_text(query, 120) or not query or "\x00" in query:
        return api_error("请输入 1 至 120 个字符的地名。", 400)
    center = settings.CAMPUS_POSITION
    if "lat" in request.GET or "lng" in request.GET:
        try:
            center = point({field: float(request.GET.get(field, "")) for field in ("lat", "lng")})
        except ValueError as error:
            return api_error(str(error), 400)
    results, status = search_geocoder(query, center, "regions")
    return JsonResponse({"items": [region_option(result) for result in results], "onlineStatus": status})


@signed_in_api
@require_http_methods(["GET", "POST"])
def offline_maps(request):
    if request.method == "GET":
        return JsonResponse({"items": [serialize(pack) for pack in OfflineMap.objects.filter(owner=request.user)]})
    try:
        data = json_body(request)
        bounds = offline.NANJING if data.get("area") == "nanjing" else offline.validate_bounds(data.get("bounds"))
        zoom = data.get("zoom", offline.MAX_ZOOM)
        name = data.get("name", "")
        if type(zoom) is not int or not offline.MIN_DOWNLOAD_ZOOM <= zoom <= offline.MAX_ZOOM:
            raise ValueError(f"请选择 {offline.MIN_DOWNLOAD_ZOOM} 至 {offline.MAX_ZOOM} 级的地图细节。")
        if not valid_text(name, 80) or not name.strip() or "\x00" in name:
            raise ValueError("请输入 1 至 80 个字符的区域名称。")
        total = offline.tile_count(bounds, zoom)
        if total > offline.MAX_TILES:
            raise ValueError(f"预计需要 {total} 张瓦片，超过单包 3000 张上限，请缩小范围或降低细节。")
    except ValueError as error:
        return api_error(str(error), 400)
    pack = OfflineMap.objects.create(owner=request.user, name=name.strip(), bounds=bounds, zoom=zoom, tiles_total=total)
    offline.schedule(pack.pk)
    return JsonResponse(serialize(pack), status=202)


@signed_in_api
@require_POST
def resume_map(request, pk):
    pack = OfflineMap.objects.filter(owner=request.user, pk=pk).first()
    if not pack:
        return api_error("离线地图不存在。", 404)
    if pack.state != "ready":
        offline.schedule(pack.pk)
    return JsonResponse(serialize(pack))


def ready_pack(request, pk):
    return OfflineMap.objects.filter(owner=request.user, pk=pk, state="ready").first()


@signed_in_api
@require_GET
def archive(request, pk):
    pack = ready_pack(request, pk)
    if pack is None:
        return api_error("离线地图尚不可用。", 404)
    try:
        file = offline.storage_path(pack.pk).open("rb")
    except FileNotFoundError:
        return api_error("找不到保存的地图文件。", 404)
    return FileResponse(file, as_attachment=True, filename=f"{pack.name}.mbtiles", content_type="application/vnd.sqlite3")


@signed_in_api
@require_GET
def tile(request, pk, z, x, y):
    if not offline.MIN_ZOOM <= z <= offline.MAX_ZOOM or not (0 <= x < 2**z and 0 <= y < 2**z):
        return HttpResponse(status=404)
    pack = ready_pack(request, pk)
    if pack is None or z > pack.zoom:
        return HttpResponse(status=404)
    try:
        with closing(offline.open_pack(pk, read_only=True)) as db:
            row = db.execute(
                "SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                (z, x, 2**z - 1 - y),
            ).fetchone()
    except sqlite3.Error:
        return HttpResponse(status=404)
    return HttpResponse(
        row[0] if row else EMPTY_TILE,
        content_type="application/vnd.mapbox-vector-tile",
        headers={"Content-Encoding": "gzip"},
    )


@signed_in_api
@require_GET
def style(request, pk):
    pack = ready_pack(request, pk)
    if pack is None:
        return api_error("离线地图尚不可用。", 404)
    url = request.build_absolute_uri(reverse("offline-tile", args=[pk, 0, 0, 0]))
    tiles = url.removesuffix("0/0/0.pbf") + "{z}/{x}/{y}.pbf"
    return JsonResponse(local_style(pack, tiles))


def local_style(pack, tiles):
    def layer(id, kind, source_layer, paint, *, zoom=0, layout=None):
        result = {"id": id, "type": kind, "source": "openmaptiles", "source-layer": source_layer, "minzoom": zoom, "paint": paint}
        if layout:
            result["layout"] = layout
        return result

    def text(id, source_layer, size, zoom, placement="point"):
        return layer(id, "symbol", source_layer, {
            "text-color": "#334541", "text-halo-color": "#fffcf4", "text-halo-width": 1.35,
        }, zoom=zoom, layout={
            "text-field": ["coalesce", ["get", "name:zh"], ["get", "name:zh-CN"], ["get", "name"], ["get", "name:en"], ""],
            "text-font": ["Noto Sans CJK SC", "PingFang SC", "Microsoft YaHei", "Arial"],
            "text-size": size, "symbol-placement": placement,
        })

    road_width = ["interpolate", ["linear"], ["zoom"], 8, .5, 13, 2.6, 17, 8]
    casing_width = ["interpolate", ["linear"], ["zoom"], 8, 1.9, 13, 4, 17, 9.4]
    road_color = ["match", ["get", "class"], ["motorway", "trunk", "primary"], "#e8af64", ["secondary", "tertiary"], "#ebca88", "#fdfbf5"]
    return {
        "version": 8,
        "name": pack.name,
        "sources": {"openmaptiles": {
            "type": "vector", "tiles": [tiles], "bounds": pack.bounds, "minzoom": offline.MIN_ZOOM,
            "maxzoom": pack.zoom, "attribution": offline.ATTRIBUTION,
        }},
        "layers": [
            {"id": "paper", "type": "background", "paint": {"background-color": "#f4f1e8"}},
            layer("landcover", "fill", "landcover", {"fill-color": "#dfebd8", "fill-opacity": .8}),
            layer("park", "fill", "park", {"fill-color": "#d5e7cb"}),
            layer("water", "fill", "water", {"fill-color": "#a5cadd"}),
            layer("waterway", "line", "waterway", {"line-color": "#95bfd3", "line-width": 1.3}, zoom=10),
            layer("building", "fill", "building", {"fill-color": "#d9d4c8", "fill-outline-color": "#c9c2b5"}, zoom=13),
            layer("road-casing", "line", "transportation", {"line-color": "#d6ceb9", "line-width": casing_width}),
            layer("road", "line", "transportation", {"line-color": road_color, "line-width": road_width}),
            text("water-label", "water_name", 12, 11),
            text("road-label", "transportation_name", 11, 13, "line"),
            text("place-label", "place", 13, 8),
            text("poi-label", "poi", 11, 14),
        ],
    }
