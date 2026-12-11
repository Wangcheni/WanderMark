from datetime import date

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from wandermark.models import JournalImage, Place, Route


class AdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.staff = User.objects.create_user(username="manager", is_staff=True)
        cls.reader = User.objects.create_user(username="reader", first_name="小明", email="reader@example.test")
        cls.other = User.objects.create_user(username="other")
        cls.image = JournalImage.objects.create(owner=cls.reader, data=b"journal-thumbnail")
        path = reverse("journal-image", args=[cls.image.pk])
        cls.place = Place.objects.create(
            owner=cls.reader, date=date(2026, 12, 10), name="河岸 [观景台]", category="park",
            latitude=31.92, longitude=118.78, tags=["散步", "摄影"],
            markdown=f"# 到访\n\n靠窗的位置。\n\n补充\n----\n\n![照片]({path})\n\n```text\n# 示例\n```",
        )
        cls.route = Route.objects.create(
            owner=cls.reader, date=date(2026, 12, 11), name="晚风路线",
            points=[
                {"lat": 31.92, "lng": 118.78, "place_id": cls.place.pk, "note": "集合"},
                {"lat": 31.93, "lng": 118.82, "note": "河边结束"},
            ],
        )
        Place.objects.create(
            owner=cls.other, date=date(2026, 12, 12), name="另一个人的日志",
            latitude=31.93, longitude=118.78, markdown="另一份内容",
        )

    def urls(self):
        uid, pk = self.reader.pk, self.place.pk
        return (
            reverse("admin-users"), reverse("admin-user-add"), reverse("admin-user", args=[uid]),
            reverse("admin-note", args=[uid, "places", pk]), reverse("admin-note-export", args=[uid, "places", pk]),
            reverse("admin-user-export", args=[uid]), reverse("admin-journal-image", args=[uid, self.image.pk]),
        )

    def test_admin_pages_exports_and_media_require_staff(self):
        for url in self.urls():
            self.assertRedirects(self.client.get(url), f"/login/?next={url}", fetch_redirect_response=False)
        self.client.force_login(self.reader)
        for url in self.urls():
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertNotContains(self.client.get("/"), 'aria-label="管理后台"')

    def test_staff_can_find_accounts_and_create_a_regular_user_with_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)
        listing = client.get(reverse("admin-users"), {"q": "reader@example.test"})
        self.assertContains(listing, "reader@example.test")
        self.assertNotContains(listing, ">other<")
        self.assertContains(client.get("/"), 'aria-label="管理后台"')
        url = reverse("admin-user-add")
        self.assertEqual(client.get(url).status_code, 200)
        csrf = client.cookies["csrftoken"].value
        data = {
            "username": "new-walker", "first_name": "小文", "last_name": "李", "email": "walker@example.test",
            "password1": "walking-around-7", "password2": "walking-around-7", "is_staff": "True", "is_superuser": "True",
        }
        self.assertEqual(client.post(url, data).status_code, 403)
        self.assertEqual(client.post(url, {**data, "password2": "other-password"}, headers={"X-CSRFToken": csrf}).status_code, 200)
        self.assertFalse(get_user_model().objects.filter(username=data["username"]).exists())
        response = client.post(url, data, headers={"X-CSRFToken": csrf})
        account = get_user_model().objects.get(username=data["username"])
        self.assertRedirects(response, reverse("admin-user", args=[account.pk]))
        self.assertTrue(account.check_password(data["password1"]))
        self.assertFalse(account.is_staff or account.is_superuser)
        self.assertContains(client.get(response.url), "walker@example.test")
        self.assertEqual(client.post(url, data, headers={"X-CSRFToken": csrf}).status_code, 200)
        self.assertEqual(get_user_model().objects.filter(username=data["username"]).count(), 1)

    def test_staff_views_records_and_only_their_matching_journal_images(self):
        self.client.force_login(self.staff)
        uid = self.reader.pk
        profile = reverse("admin-user", args=[uid])
        self.assertContains(self.client.get(profile), self.place.name)
        self.assertContains(self.client.get(profile, {"kind": "routes"}), self.route.name)
        self.assertNotContains(self.client.get(profile), "另一个人的日志")
        route = reverse("admin-note", args=[uid, "routes", self.route.pk])
        self.assertContains(self.client.get(route), "集合")
        note = reverse("admin-note", args=[uid, "places", self.place.pk])
        image = reverse("admin-journal-image", args=[uid, self.image.pk])
        self.assertContains(self.client.get(note), f'src="{image}"')
        self.assertEqual(self.client.get(image).content, self.image.data)
        self.assertEqual(self.client.get(reverse("journal-image", args=[self.image.pk])).status_code, 404)
        other_image = reverse("admin-journal-image", args=[self.other.pk, self.image.pk])
        self.assertEqual(self.client.get(other_image).status_code, 404)
        for name in ("admin-note", "admin-note-export"):
            self.assertEqual(self.client.get(reverse(name, args=[self.other.pk, "places", self.place.pk])).status_code, 404)

    def test_markdown_exports_share_format_and_keep_note_content(self):
        self.client.force_login(self.staff)
        uid = self.reader.pk
        response = self.client.get(reverse("admin-note-export", args=[uid, "places", self.place.pk]))
        self.assertEqual(response.headers["Content-Type"], "text/markdown; charset=utf-8")
        self.assertIn("attachment;", response.headers["Content-Disposition"])
        self.assertIn(".md", response.headers["Content-Disposition"])
        self.assertIn("no-store", response.headers["Cache-Control"])
        markdown = response.content.decode()
        self.assertTrue(markdown.startswith("# 河岸 \\[观景台\\]\n\n- 日期：2026-12-10\n- 类型：地点 · 公园\n- 标签：散步、摄影"))
        self.assertIn("## 笔记\n\n### 到访\n\n靠窗的位置。\n\n#### 补充", markdown)
        self.assertIn("```text\n# 示例\n```", markdown)
        image = reverse("admin-journal-image", args=[uid, self.image.pk])
        self.assertIn(f"![照片](http://testserver{image})", markdown)

        all_notes = self.client.get(reverse("admin-user-export", args=[uid])).content.decode()
        self.assertTrue(all_notes.startswith("# reader的探索记录\n\n## 晚风路线"))
        self.assertIn("### 路线节点\n\n1. 31.920000, 118.780000 · 河岸 \\[观景台\\] · 集合", all_notes)
        self.assertIn("### 笔记\n\n#### 到访", all_notes)
        self.assertNotIn("另一个人的日志", all_notes)
        self.assertEqual(Place.objects.get(pk=self.place.pk).markdown, self.place.markdown)

        Place.objects.create(
            owner=self.reader, date=date(2026, 12, 12), name="代码笔记",
            latitude=31.93, longitude=118.78, markdown="```text\n# 保留示例",
        )
        all_notes = self.client.get(reverse("admin-user-export", args=[uid])).content.decode()
        self.assertIn("```text\n# 保留示例\n```\n\n## 晚风路线", all_notes)
