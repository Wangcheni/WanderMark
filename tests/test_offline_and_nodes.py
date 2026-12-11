import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from wandermark import offline
from wandermark.models import OfflineMap
from wandermark.placesearch import keywords


class OfflineAndNodeTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="explorer")
        self.client.force_login(self.user)

    def test_linked_node_follows_moved_pin_and_keeps_note_when_detached(self):
        fields = {"name": "起点", "date": "2026-12-10", "coordinate_system": "WGS84"}
        place = {**fields, "position": {"lat": 31.9, "lng": 118.8}, "category": "other"}
        place_id = self.client.post(reverse("places"), place, content_type="application/json").json()["id"]
        nodes = [{"lat": 31.91, "lng": 118.81, "place_id": place_id, "note": "校门集合"}, {"lat": 32, "lng": 118.8}]
        route = self.client.post(reverse("routes"), {**fields, "points": nodes}, content_type="application/json")
        self.assertEqual(route.status_code, 201)
        route_url = reverse("route", args=[route.json()["id"]])
        place_url = reverse("place", args=[place_id])
        self.assertEqual(route.json()["points"][0]["lat"], 31.9)
        place["position"]["lat"] = 31.95
        self.assertEqual(self.client.put(place_url, place, content_type="application/json").status_code, 200)
        self.assertEqual(self.client.get(route_url).json()["points"][0]["lat"], 31.95)
        self.assertEqual(self.client.delete(place_url).status_code, 204)
        self.assertEqual(self.client.get(route_url).json()["points"][0], {"lat": 31.95, "lng": 118.8, "note": "校门集合"})

    def test_search_retries_simplified_supermarket_name_and_passes_center(self):
        position = {"lat": 31.9538484, "lng": 118.8134944}
        match = {"name": "大润发", "subtitle": "南京市", "position": position}
        with patch("wandermark.placesearch.query_photon", side_effect=[[], [match]]) as search:
            data = self.client.get(reverse("search"), {"q": "大润发超市", "lat": 31.91644, "lng": 118.78101}).json()
        self.assertEqual(data["items"], [match])
        self.assertEqual([call.args[1] for call in search.call_args_list], ["大润发超市", "大润发"])
        self.assertEqual(search.call_args.args[2], {"lat": 31.91644, "lng": 118.78101})
        self.assertTrue(search.call_args.args[3])
        self.assertEqual(keywords("超市"), ["超市"])

    def test_region_search_normalizes_extents_and_recommends_download_levels(self):
        region = {
            "properties": {"name": "浦东新区", "state": "上海市", "type": "district", "osm_key": "place",
                           "extent": [121.42, 31.38, 122.04, 30.84]},
            "geometry": {"coordinates": [121.59, 31.2]},
        }
        point_only = {
            "properties": {"name": "海边公园", "type": "other", "osm_key": "leisure"},
            "geometry": {"coordinates": [121.55, 31.24]},
        }
        broad = {
            "properties": {"name": "大区域", "type": "state", "osm_key": "boundary", "extent": [85, 45, 135, 15]},
            "geometry": {"coordinates": [110, 30]},
        }
        with patch("wandermark.placesearch.photon_features", side_effect=[[], [region, point_only, broad]]) as lookup:
            response = self.client.get(reverse("offline-regions"), {"q": "上海浦东", "lat": 31.9, "lng": 118.8})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([call.args[1]["q"] for call in lookup.call_args_list], ["上海浦东", "上海 浦东"])
        self.assertEqual(lookup.call_args.args[1]["lat"], 31.9)
        self.assertEqual(response.json()["onlineStatus"], "ready")
        district, large, nearby = response.json()["items"]
        self.assertEqual(district["name"], "浦东新区")
        self.assertEqual(district["bounds"], [121.42, 30.84, 122.04, 31.38])
        self.assertIsNone(district["radiusKm"])
        self.assertEqual(district["levels"][0]["tiles"], offline.tile_count(district["bounds"], district["levels"][0]["zoom"]))
        self.assertEqual(large["levels"], [])
        self.assertEqual(nearby["radiusKm"], 2)
        self.assertLess(nearby["bounds"][0], 121.55)
        self.assertEqual(nearby["levels"][0]["zoom"], 14)
        self.assertEqual(OfflineMap.objects.count(), 0)

    def test_offline_pack_persists_tiles_and_archive_for_owner(self):
        with TemporaryDirectory() as directory, override_settings(DATA_DIR=Path(directory)):
            with patch("wandermark.offline.schedule"):
                created = self.client.post(reverse("offline-maps"), {
                    "area": "viewport", "name": "校区", "bounds": [118.781, 31.916, 118.782, 31.917], "zoom": 10,
                }, content_type="application/json")
            self.assertEqual(created.status_code, 202)
            self.assertEqual(created.json()["minZoom"], offline.MIN_ZOOM)
            pack = OfflineMap.objects.get(pk=created.json()["id"])
            metadata = {"minzoom": 8, "maxzoom": 14, "vector_layers": []}
            template = "https://tiles.openfreemap.org/planet/snapshot/{z}/{x}/{y}.pbf"
            data = gzip.compress(b"sample vector tile")
            with (
                patch("wandermark.offline.load_source", return_value=(template, metadata)),
                patch("wandermark.offline.download_tile", return_value=data) as download,
            ):
                offline.download(pack.pk)
                pack.refresh_from_db()
                self.assertEqual(pack.state, "ready")
                self.assertEqual(pack.tiles_done, pack.tiles_total)
                self.assertEqual(pack.size, len(data) * pack.tiles_total)
                old_requests = download.call_count
                offline.build_pack(pack)
                self.assertEqual(download.call_count, old_requests)
            z, x, y = next(offline.tile_indices(pack.bounds, pack.zoom, offline.MIN_ZOOM))
            url = reverse("offline-tile", args=[pack.pk, z, x, y])
            result = self.client.get(url)
            self.assertEqual(result.content, data)
            self.assertEqual(result.headers["Content-Encoding"], "gzip")
            style = self.client.get(reverse("offline-style", args=[pack.pk])).json()
            self.assertIn("/{z}/{x}/{y}.pbf", style["sources"]["openmaptiles"]["tiles"][0])
            archive = self.client.get(reverse("offline-archive", args=[pack.pk]))
            self.assertIn(".mbtiles", archive.headers["Content-Disposition"])
            archive.close()
            self.client.force_login(get_user_model().objects.create_user(username="second"))
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.get(reverse("offline-maps")).json()["items"], [])

    def test_large_offline_request_is_rejected_before_download(self):
        with patch("wandermark.offline.schedule") as schedule:
            response = self.client.post(reverse("offline-maps"), {
                "area": "viewport", "name": "全球", "bounds": [-180, -80, 180, 80], "zoom": 14,
            }, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        schedule.assert_not_called()

    def test_offline_manager_confirms_and_only_deletes_an_inactive_owned_pack(self):
        with TemporaryDirectory() as directory, override_settings(DATA_DIR=Path(directory)):
            bounds = [118.78, 31.91, 118.8, 31.93]
            own = OfflineMap.objects.create(owner=self.user, name="校区离线包", bounds=bounds, zoom=14, state="ready")
            other = get_user_model().objects.create_user(username="other")
            foreign = OfflineMap.objects.create(owner=other, name="他人离线包", bounds=bounds, zoom=14, state="ready")
            own_path = offline.storage_path(own.pk)
            foreign_path = offline.storage_path(foreign.pk)
            own_path.parent.mkdir()
            own_path.write_bytes(b"local tile data")
            foreign_path.write_bytes(b"other account tile data")
            manager = reverse("offline-manage")
            delete_url = reverse("offline-delete", args=[own.pk])
            response = self.client.get(manager)
            self.assertContains(response, "校区离线包")
            self.assertNotContains(response, "他人离线包")
            self.assertEqual(self.client.post(reverse("offline-delete", args=[foreign.pk])).status_code, 404)
            self.assertContains(self.client.get(delete_url), "确认删除")
            self.assertTrue(own_path.exists())

            client = Client(enforce_csrf_checks=True)
            client.force_login(self.user)
            self.assertEqual(client.post(delete_url).status_code, 403)
            client.get(delete_url)
            token = client.cookies["csrftoken"].value
            with patch.object(offline, "active", {own.pk}):
                self.assertEqual(client.post(delete_url, {"csrfmiddlewaretoken": token}).status_code, 409)
                self.assertTrue(own_path.exists())
            response = client.post(delete_url, {"csrfmiddlewaretoken": token}, follow=True)
            self.assertContains(response, "离线地图已删除")
            self.assertNotContains(response, "校区离线包")
            self.assertFalse(OfflineMap.objects.filter(pk=own.pk).exists())
            self.assertFalse(own_path.exists())
            self.assertTrue(foreign_path.exists())
