from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.conf import settings
from django.views.static import serve

from wol_app.login import OwnerLoginView, google_callback, google_start


def static_asset(request, path):
    response = serve(request, path, document_root=settings.BASE_DIR / "wol_app" / "static")
    # Windows file associations can label JavaScript as text/plain; keep nosniff enabled.
    suffix = path.rsplit(".", 1)[-1].lower()
    content_type = {"js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8", "woff2": "font/woff2"}.get(suffix)
    if content_type:
        response["Content-Type"] = content_type
    return response


urlpatterns = [
    # shortcut: a small personal service; use a reverse proxy for higher static traffic.
    path("static/<path:path>", static_asset),
    path("login/", OwnerLoginView.as_view(), name="login"),
    path("login/google/", google_start, name="google_start"),
    path("login/google/callback/", google_callback, name="google_callback"),
    # Route the built-in admin login (including direct POSTs) through the same gate.
    path("admin/login/", OwnerLoginView.as_view()),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("admin/", admin.site.urls),
    path("", include("wol_app.urls")),
]
