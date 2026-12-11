from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from . import admin_views, offline_views, views
from .models import Place, Route


urlpatterns = [
    path("", views.workspace, name="workspace"),
    path("login/", LoginView.as_view(template_name="login.html", redirect_authenticated_user=True), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("admin/", admin_views.users, name="admin-users"),
    path("admin/users/add/", admin_views.create_user, name="admin-user-add"),
    path("admin/users/<int:user_id>/", admin_views.profile, name="admin-user"),
    path("admin/users/<int:user_id>/export/", admin_views.export_user, name="admin-user-export"),
    path("admin/users/<int:user_id>/notes/<str:kind>/<int:pk>/", admin_views.note, name="admin-note"),
    path("admin/users/<int:user_id>/notes/<str:kind>/<int:pk>/export/", admin_views.export_record, name="admin-note-export"),
    path("admin/users/<int:user_id>/images/<uuid:pk>/", admin_views.image, name="admin-journal-image"),
    path("api/places/", views.collection, {"model": Place}, name="places"),
    path("api/places/<int:pk>/", views.detail, {"model": Place}, name="place"),
    path("api/routes/", views.collection, {"model": Route}, name="routes"),
    path("api/routes/<int:pk>/", views.detail, {"model": Route}, name="route"),
    path("api/markdown/preview/", views.preview, name="markdown-preview"),
    path("api/markdown/images/", views.upload_image, name="upload-image"),
    path("media/journal/<uuid:pk>/", views.journal_image, name="journal-image"),
    path("api/map-view/", views.save_map_view, name="map-view"),
    path("api/search/", views.search, name="search"),
    path("offline-maps/", offline_views.manage_maps, name="offline-manage"),
    path("offline-maps/<uuid:pk>/delete/", offline_views.delete_map, name="offline-delete"),
    path("api/offline-maps/", offline_views.offline_maps, name="offline-maps"),
    path("api/offline-maps/regions/", offline_views.regions, name="offline-regions"),
    path("api/offline-maps/<uuid:pk>/resume/", offline_views.resume_map, name="offline-resume"),
    path("api/offline-maps/<uuid:pk>/style/", offline_views.style, name="offline-style"),
    path("api/offline-maps/<uuid:pk>/archive/", offline_views.archive, name="offline-archive"),
    path("api/offline-maps/<uuid:pk>/tiles/<int:z>/<int:x>/<int:y>.pbf", offline_views.tile, name="offline-tile"),
]
