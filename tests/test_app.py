from io import BytesIO
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from PIL import Image


class AppTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="explorer", password="test-user-password")
        self.client.force_login(self.user)
        self.place = {
            "name": "  河边公园  ",
            "date": "2026-12-10",
            "coordinate_system": "WGS84",
            "category": "park",
            "position": {"lat": 31.2, "lng": 121.4},
            "markdown": "# 河边\n\n- 长椅\n- 步道",
        }

    def test_login_logout_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        self.assertRedirects(client.get("/"), "/login/?next=/")
        self.assertEqual(client.get(reverse("places")).status_code, 401)
        self.assertContains(client.get("/login/"), "登录探索地图")
        self.assertEqual(client.post("/login/", {"username": "explorer", "password": "wrong"}).status_code, 403)
        token = client.cookies["csrftoken"].value
        response = client.post("/login/", {
            "username": "explorer", "password": "test-user-password", "csrfmiddlewaretoken": token,
        })
        self.assertRedirects(response, "/")
        self.assertContains(client.get("/"), "探索记录")
        self.assertEqual(client.post(reverse("places"), self.place, content_type="application/json").status_code, 403)
        token = client.cookies["csrftoken"].value
        response = client.post(reverse("places"), self.place, content_type="application/json", headers={"X-CSRFToken": token})
        self.assertEqual(response.status_code, 201)
        self.assertRedirects(client.post("/logout/", {"csrfmiddlewaretoken": token}), "/login/")
        self.assertEqual(client.get(reverse("places")).status_code, 401)

    def test_place_create_edit_preview_and_delete(self):
        response = self.client.post(reverse("places"), self.place, content_type="application/json")
        self.assertEqual(response.status_code, 201)
        result = response.json()
        self.assertEqual(result["name"], "河边公园")
        self.assertIn("<h1>河边</h1>", result["html"])
        self.assertIn("<li>长椅</li>", result["html"])
        self.assertNotIn("markdown", self.client.get(reverse("places")).json()["items"][0])

        url = reverse("place", args=[result["id"]])
        revised = {**self.place, "markdown": "**晚饭后** [游记](https://example.com) <u>步道</u> ![照片](https://example.com/photo)"}
        preview = self.client.post(reverse("markdown-preview"), revised, content_type="application/json").json()["html"]
        self.assertIn("<strong>晚饭后</strong>", preview)
        self.assertIn('href="https://example.com"', preview)
        self.assertNotIn("<u>", preview)
        self.assertNotIn("<img", preview)
        response = self.client.put(url, revised, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(url).json()["html"], preview)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_owner_isolation(self):
        place = self.client.post(reverse("places"), self.place, content_type="application/json").json()
        other = get_user_model().objects.create_user(username="other")
        self.client.force_login(other)
        url = reverse("place", args=[place["id"]])
        self.assertEqual(self.client.get(reverse("places")).json(), {"items": []})
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.put(url, self.place, content_type="application/json").status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)

    def test_route_persistence_and_failed_edit(self):
        points = [{"lat": 31.1 + point / 10, "lng": 121.4} for point in range(3)]
        route = {key: self.place[key] for key in ("name", "date", "coordinate_system")}
        route["points"] = points
        response = self.client.post(reverse("routes"), route, content_type="application/json")
        self.assertEqual(response.status_code, 201)
        url = reverse("route", args=[response.json()["id"]])
        self.assertEqual(self.client.get(url).json()["points"], points)
        response = self.client.put(url, {**route, "points": points[:1]}, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("points", response.json()["fields"])
        self.assertEqual(self.client.get(url).json()["points"], points)
        response = self.client.put(url, {**route, "points": list(reversed(points))}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(url).json()["points"], list(reversed(points)))
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(reverse("routes")).json(), {"items": []})

    def test_invalid_fields_do_not_create_records(self):
        fields = {
            "name": "",
            "date": "2026-02-31",
            "category": "unknown",
            "coordinate_system": "GCJ02",
            "position": {"lat": 31.2, "lng": 190},
            "markdown": ["not a string"],
        }
        response = self.client.post(reverse("places"), fields, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["fields"].keys(), fields.keys())
        self.assertEqual(self.client.get(reverse("places")).json(), {"items": []})

    def test_marker_icon_and_route_color_persist_without_breaking_existing_clients(self):
        place = self.client.post(reverse("places"), {**self.place, "icon": "food"}, content_type="application/json")
        self.assertEqual(place.json()["icon"], "food")
        place_url = reverse("place", args=[place.json()["id"]])
        self.assertEqual(self.client.put(place_url, self.place, content_type="application/json").json()["icon"], "food")
        route = {
            "name": "书店路线",
            "date": self.place["date"],
            "coordinate_system": "WGS84",
            "points": [self.place["position"], {"lat": 31.3, "lng": 121.5}],
            "color": "#0055AA",
        }
        response = self.client.post(reverse("routes"), route, content_type="application/json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["color"], "#0055aa")
        route["color"] = "#bad-color"
        self.assertEqual(self.client.post(reverse("routes"), route, content_type="application/json").status_code, 400)

    def test_uploaded_images_render_in_journal_for_owner_only(self):
        output = BytesIO()
        Image.new("RGB", (12, 8), "green").save(output, "PNG")
        image = SimpleUploadedFile("photo.png", output.getvalue(), "image/png")
        result = self.client.post(reverse("upload-image"), {"image": image})
        self.assertEqual(result.status_code, 201)
        url = result.json()["url"]
        markdown = f"![图片]({url}) ![跟踪图](https://example.com/remote.png)"
        preview = self.client.post(reverse("markdown-preview"), {"markdown": markdown}, content_type="application/json")
        self.assertIn(f'src="{url}"', preview.json()["html"])
        self.assertNotIn("example.com", preview.json()["html"])
        self.assertEqual(self.client.get(url).headers["Content-Type"], "image/webp")
        self.assertEqual(self.client.post(reverse("upload-image"), {"image": SimpleUploadedFile("bad.png", b"invalid")}).status_code, 400)
        self.client.force_login(get_user_model().objects.create_user(username="second-account"))
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_place_and_route_tags_survive_legacy_edits_and_can_be_cleared(self):
        tags = [" 周末 ", "散步", "周末"]
        route = {
            "name": "河边路线",
            "date": self.place["date"],
            "coordinate_system": "WGS84",
            "points": [self.place["position"], {"lat": 31.3, "lng": 121.5}],
        }
        for collection, item, fields in [("places", "place", self.place), ("routes", "route", route)]:
            with self.subTest(record=item):
                created = self.client.post(reverse(collection), {**fields, "tags": tags}, content_type="application/json")
                self.assertEqual(created.status_code, 201)
                url = reverse(item, args=[created.json()["id"]])
                listing = self.client.get(reverse(collection)).json()["items"]
                self.assertEqual(listing[0]["tags"], ["周末", "散步"])
                edited = self.client.put(url, fields, content_type="application/json")
                self.assertEqual(edited.json()["tags"], ["周末", "散步"])
                for invalid in ("周末", [" "], ["字" * 25], ["标签"] * 17, ["周末，散步"]):
                    response = self.client.put(url, {**fields, "tags": invalid}, content_type="application/json")
                    self.assertEqual(response.status_code, 400)
                    self.assertIn("tags", response.json()["fields"])
                self.assertEqual(self.client.get(url).json()["tags"], ["周末", "散步"])
                cleared = self.client.put(url, {**fields, "tags": []}, content_type="application/json")
                self.assertEqual(cleared.json()["tags"], [])

    def test_home_view_is_saved_for_this_account_only(self):
        start = self.client.get("/")
        self.assertContains(start, str(settings.MAP_CONFIG["center"][0]))
        response = self.client.put(reverse("map-view"), {"position": {"lat": 30, "lng": 120}, "zoom": 15.25}, content_type="application/json")
        self.assertEqual(response.json(), {"center": [30, 120], "zoom": 15.25})
        self.assertContains(self.client.get("/"), "15.25")
        self.client.force_login(get_user_model().objects.create_user(username="second-account"))
        self.assertNotContains(self.client.get("/"), "15.25")

    @patch("wandermark.views.search_geocoder", return_value=([], "unavailable"))
    def test_search_returns_owned_landmarks_and_campus_when_service_unavailable(self, geocoder):
        self.client.post(reverse("places"), self.place, content_type="application/json")
        response = self.client.get(reverse("search"), {"q": "河边"})
        self.assertEqual(response.json()["items"][0]["name"], self.place["name"].strip())
        response = self.client.get(reverse("search"), {"q": "河海大学江宁校区"})
        self.assertEqual(response.json()["items"][0]["position"], settings.CAMPUS_POSITION)
        self.assertEqual(response.json()["onlineStatus"], "unavailable")
