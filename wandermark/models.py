from uuid import uuid4

from django.conf import settings
from django.db import models

from .geometry import COORDINATE_SYSTEM

DEFAULT_ROUTE_COLOR = "#9b4c32"
MAX_RECORD_TAGS = 16
MAX_TAG_LENGTH = 24


class Record(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=120)
    date = models.DateField()
    tags = models.JSONField(default=list, blank=True)
    coordinate_system = models.CharField(max_length=12, default=COORDINATE_SYSTEM)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ["-date", "-id"]


class Place(Record):
    class Category(models.TextChoices):
        SHOP = "shop", "店铺"
        PARK = "park", "公园"
        ATTRACTION = "attraction", "景区"
        OTHER = "other", "其他"

    class Icon(models.TextChoices):
        AUTO = "auto", "跟随地点类型"
        PIN = "pin", "普通图钉"
        FOOD = "food", "餐饮"
        SHOP = "shop", "商店"
        BOOK = "book", "书店"
        SCHOOL = "school", "学校"
        PARK = "park", "公园"
        VIEW = "view", "景点"
        STATION = "station", "交通"
        COFFEE = "coffee", "咖啡馆"
        BAKERY = "bakery", "烘焙甜点"
        BAR = "bar", "酒吧"
        HOTEL = "hotel", "住宿"
        MUSEUM = "museum", "博物馆"
        CAMERA = "camera", "拍照点"
        MOUNTAIN = "mountain", "山峰"
        WATER = "water", "湖泊水岸"
        BIKE = "bike", "骑行"
        WALK = "walk", "徒步"
        SPORT = "sport", "运动"
        MUSIC = "music", "音乐现场"
        ART = "art", "艺术展馆"
        MARKET = "market", "市集"
        PHARMACY = "pharmacy", "药店"
        HOSPITAL = "hospital", "医院"
        PARKING = "parking", "停车场"
        PET = "pet", "宠物友好"
        CAMP = "camp", "露营"
        FLOWER = "flower", "花园"

    category = models.CharField(max_length=12, choices=Category.choices, default=Category.OTHER)
    icon = models.CharField(max_length=12, choices=Icon.choices, default=Icon.AUTO)
    latitude = models.FloatField()
    longitude = models.FloatField()
    markdown = models.TextField(blank=True)


class Route(Record):
    points = models.JSONField()
    color = models.CharField(max_length=7, default=DEFAULT_ROUTE_COLOR)


class MapView(models.Model):
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    latitude = models.FloatField()
    longitude = models.FloatField()
    zoom = models.FloatField()


class JournalImage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    data = models.BinaryField()


class OfflineMap(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=80)
    bounds = models.JSONField()
    zoom = models.PositiveSmallIntegerField()
    state = models.CharField(max_length=12, default="queued")
    tiles_total = models.PositiveIntegerField(default=0)
    tiles_done = models.PositiveIntegerField(default=0)
    size = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=180, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
