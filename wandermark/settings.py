import os
import secrets
from pathlib import Path
from tempfile import NamedTemporaryFile

from django.core.exceptions import ImproperlyConfigured

from .geometry import MAX_LATITUDE


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("WANDERMARK_DATA_DIR", BASE_DIR / ".local")).expanduser().resolve()
DATA_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)


def local_secret():
    path = DATA_DIR / "secret-key"
    if not path.exists():
        with NamedTemporaryFile(mode="w", dir=DATA_DIR, encoding="utf-8") as temporary:
            temporary.write(secrets.token_urlsafe(48))
            temporary.flush()
            try:
                os.link(temporary.name, path)
            except FileExistsError:
                pass
    secret = path.read_text(encoding="utf-8").strip()
    if not secret:
        raise ImproperlyConfigured(f"Local secret key is empty: {path}")
    return secret


SECRET_KEY = os.environ.get("WANDERMARK_SECRET_KEY") or local_secret()
DEBUG = os.environ.get("WANDERMARK_DEBUG") == "1"
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
for host in os.environ.get("WANDERMARK_ALLOWED_HOSTS", "").split(","):
    host = host.strip()
    if host and not host.startswith((".", "*")):
        ALLOWED_HOSTS.append(host)
ROOT_URLCONF = "wandermark.urls"
WSGI_APPLICATION = "wandermark.wsgi.application"

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "wandermark",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
            ],
        },
    },
]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": DATA_DIR / "wandermark.sqlite3"}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "workspace"
LOGOUT_REDIRECT_URL = "login"
CSRF_FAILURE_VIEW = "wandermark.views.csrf_failure"
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
MAP_ASSET_DIRS = {
    "maplibre-gl": BASE_DIR / "node_modules" / "maplibre-gl" / "dist",
}
STATICFILES_DIRS.extend((prefix, directory) for prefix, directory in MAP_ASSET_DIRS.items() if directory.is_dir())
WHITENOISE_USE_FINDERS = True

CAMPUS_POSITION = {"lat": 31.9164367, "lng": 118.7810077}
try:
    latitude = float(os.environ.get("WANDERMARK_MAP_LAT", CAMPUS_POSITION["lat"]))
    longitude = float(os.environ.get("WANDERMARK_MAP_LNG", CAMPUS_POSITION["lng"]))
    zoom = float(os.environ.get("WANDERMARK_MAP_ZOOM", "14.7"))
    if not (-MAX_LATITUDE <= latitude <= MAX_LATITUDE and -180 <= longitude <= 180 and 2 <= zoom <= 19):
        raise ValueError
except ValueError as error:
    raise ImproperlyConfigured("WANDERMARK_MAP_LAT, WANDERMARK_MAP_LNG or WANDERMARK_MAP_ZOOM is out of range.") from error

MAP_CONFIG = {
    "center": [latitude, longitude],
    "zoom": zoom,
    "tileUrl": os.environ.get("WANDERMARK_TILE_URL"),
    "vectorStyleUrl": os.environ.get("WANDERMARK_VECTOR_STYLE_URL", "https://tiles.openfreemap.org/styles/liberty"),
    "attribution": os.environ.get("WANDERMARK_TILE_ATTRIBUTION", "© OpenStreetMap contributors"),
    "attributionUrl": os.environ.get("WANDERMARK_TILE_ATTRIBUTION_URL", "https://www.openstreetmap.org/copyright"),
}
GEOCODER_URL = os.environ.get("WANDERMARK_GEOCODER_URL", "https://photon.komoot.io/api/")
