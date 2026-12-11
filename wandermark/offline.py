import gzip
import json
import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPSConnection, HTTPException
from math import asinh, floor, pi, radians, tan
from threading import Lock
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from django.conf import settings
from django.db import close_old_connections

from .geometry import MAX_LATITUDE
from .models import OfflineMap


LOG = logging.getLogger(__name__)
HOST = "tiles.openfreemap.org"
TILEJSON = f"https://{HOST}/planet"
USER_AGENT = "WanderMark/1.2 (local personal map; user-initiated offline areas)"
ATTRIBUTION = 'OpenFreeMap · © OpenMapTiles · © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'
NANJING = [118.55, 31.78, 119.08, 32.25]
MIN_ZOOM = 8
MIN_DOWNLOAD_ZOOM = 10
MAX_ZOOM = 14
MAX_TILES = 3000
MAX_BYTES = 50_000_000
active = set()
lock = Lock()
executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="offline-map")


class DownloadInProgress(Exception):
    pass


def storage_path(pk):
    return settings.DATA_DIR / "offline" / f"{pk}.mbtiles"


def validate_bounds(bounds):
    if not isinstance(bounds, list) or len(bounds) != 4 or any(type(value) not in (float, int) for value in bounds):
        raise ValueError("请选择有效的地图范围。")
    west, south, east, north = (round(value, 6) for value in bounds)
    if not (-180 <= west < east <= 180 and -MAX_LATITUDE <= south < north <= MAX_LATITUDE):
        raise ValueError("请缩小范围并避免跨越日期变更线。")
    return [west, south, east, north]


def tile_ranges(bounds, zoom):
    west, south, east, north = bounds
    n = 2**zoom

    def column(lng):
        return min(n - 1, max(0, floor((lng + 180) / 360 * n)))

    def row(lat):
        return min(n - 1, max(0, floor((1 - asinh(tan(radians(lat))) / pi) / 2 * n)))

    return range(column(west), column(east) + 1), range(row(north), row(south) + 1)


def tile_count(bounds, zoom, minimum=MIN_ZOOM):
    count = 0
    for level in range(minimum, zoom + 1):
        columns, rows = tile_ranges(bounds, level)
        count += len(columns) * len(rows)
    return count


def download_levels(bounds):
    levels = []
    for zoom in range(MIN_DOWNLOAD_ZOOM, MAX_ZOOM + 1):
        count = tile_count(bounds, zoom)
        if count > MAX_TILES:
            break
        levels.append({"zoom": zoom, "tiles": count})
    return levels[::-1]


def tile_indices(bounds, zoom, minimum):
    for level in range(minimum, zoom + 1):
        columns, rows = tile_ranges(bounds, level)
        for x in columns:
            for y in rows:
                yield level, x, y


def load_source():
    with urlopen(Request(TILEJSON, headers={"User-Agent": USER_AGENT}), timeout=8) as response:
        metadata = json.loads(response.read(500_000))
    template = metadata["tiles"][0]
    parsed = urlsplit(template)
    if parsed.scheme != "https" or parsed.netloc != HOST or not all(part in template for part in ("{z}", "{x}", "{y}")):
        raise ValueError("地图供应方返回了不可识别的瓦片地址。")
    return template, metadata


def download_tile(connection, template, z, x, y, remaining):
    path = urlsplit(template.format(z=z, x=x, y=y))
    target = path.path + (f"?{path.query}" if path.query else "")
    connection.request("GET", target, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
    with connection.getresponse() as response:
        if response.status == 204:
            return gzip.compress(b"", mtime=0)
        if response.status != 200:
            raise ValueError(f"地图供应方返回 HTTP {response.status}，可以续传。")
        if response.getheader("Content-Type", "").startswith(("text/", "application/json")):
            raise ValueError("地图供应方返回了不可读取的瓦片。")
        data = response.read(remaining + 1)
    if len(data) > remaining:
        raise ValueError("这个区域超过 50 MB，请分成更小的区域下载。")
    return data if data.startswith(b"\x1f\x8b") else gzip.compress(data, mtime=0)


def open_pack(pk, read_only=False):
    path = storage_path(pk)
    return sqlite3.connect(path.as_uri() + "?mode=ro" if read_only else path, uri=read_only)


def build_pack(pack):
    path = storage_path(pack.pk)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(open_pack(pack.pk)) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS metadata (name TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tiles (
                zoom_level INTEGER NOT NULL, tile_column INTEGER NOT NULL,
                tile_row INTEGER NOT NULL, tile_data BLOB NOT NULL,
                PRIMARY KEY (zoom_level, tile_column, tile_row)
            );
        """)
        stored = dict(db.execute("SELECT name,value FROM metadata"))
        if stored:
            template, minimum, maximum = stored["wm_tile_url"], int(stored["minzoom"]), int(stored["maxzoom"])
        else:
            template, metadata = load_source()
            minimum = max(MIN_ZOOM, int(metadata.get("minzoom", 0)))
            maximum = min(pack.zoom, int(metadata.get("maxzoom", MAX_ZOOM)))
            if minimum > maximum or tile_count(pack.bounds, maximum, minimum) > MAX_TILES:
                raise ValueError("区域超出瓦片上限，请缩小范围或降低细节等级。")
            values = {
                "name": pack.name,
                "type": "baselayer",
                "version": "1",
                "description": "OpenFreeMap vector basemap saved by WanderMark",
                "format": "pbf",
                "bounds": ",".join(map(str, pack.bounds)),
                "minzoom": minimum,
                "maxzoom": maximum,
                "attribution": ATTRIBUTION,
                "json": json.dumps({"vector_layers": metadata.get("vector_layers", [])}),
                "wm_tile_url": template,
            }
            db.executemany("INSERT INTO metadata VALUES (?,?)", values.items())
            db.commit()
        seen = set(db.execute("SELECT zoom_level,tile_column,tile_row FROM tiles"))
        size = db.execute("SELECT COALESCE(sum(length(tile_data)),0) FROM tiles").fetchone()[0]
        total = tile_count(pack.bounds, maximum, minimum)
        pack.tiles_total, pack.zoom, pack.tiles_done, pack.size = total, maximum, len(seen), size
        pack.save(update_fields=["tiles_total", "zoom", "tiles_done", "size"])
        connection = HTTPSConnection(HOST, timeout=12)
        try:
            for index, (z, x, y) in enumerate(tile_indices(pack.bounds, maximum, minimum), start=1):
                key = (z, x, 2**z - 1 - y)
                if key in seen:
                    continue
                remaining = MAX_BYTES - size
                if remaining <= 0:
                    raise ValueError("这个区域超过 50 MB，请分成更小的区域下载。")
                data = download_tile(connection, template, z, x, y, remaining)
                if len(data) > remaining:
                    raise ValueError("这个区域超过 50 MB，请分成更小的区域下载。")
                db.execute("INSERT INTO tiles VALUES (?,?,?,?)", (*key, data))
                pack.tiles_done += 1
                size += len(data)
                pack.size = size
                if index % 10 == 0:
                    db.commit()
                    pack.save(update_fields=["tiles_done", "size"])
        finally:
            connection.close()
            db.commit()
            pack.save(update_fields=["tiles_done", "size"])


def download(pk):
    close_old_connections()
    try:
        pack = OfflineMap.objects.get(pk=pk)
        pack.state, pack.error = "running", ""
        pack.save(update_fields=["state", "error"])
        try:
            build_pack(pack)
        except ValueError as error:
            OfflineMap.objects.filter(pk=pk).update(state="error", error=str(error)[:180])
        except (OSError, HTTPException, sqlite3.Error, KeyError):
            LOG.warning("Offline map download was interrupted for %s", pk, exc_info=True)
            OfflineMap.objects.filter(pk=pk).update(state="error", error="下载暂时中断，可以续传已下载的部分。")
        else:
            pack.state = "ready"
            pack.save(update_fields=["state"])
    finally:
        with lock:
            active.discard(pk)
        close_old_connections()


def schedule(pk):
    with lock:
        if pk in active or not OfflineMap.objects.filter(pk=pk).exists():
            return False
        active.add(pk)
        executor.submit(download, pk)
    return True


def status(pack):
    with lock:
        if pack.state in {"queued", "running"} and pack.pk not in active:
            return "paused"
    return pack.state


def remove_pack(pack):
    with lock:
        if pack.pk in active:
            raise DownloadInProgress
        path = storage_path(pack.pk)
        staged = path.with_suffix(".deleting")
        try:
            path.replace(staged)
        except FileNotFoundError:
            pass
        try:
            pack.delete()
        except Exception:
            if staged.exists():
                staged.replace(path)
            raise
        staged.unlink(missing_ok=True)
