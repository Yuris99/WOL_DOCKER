import json
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("WOL_DATA_DIR", BASE_DIR / ".local"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DEBUG = os.environ.get("WOL_DEBUG", "0") == "1"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    key_file = DATA_DIR / "secret-key"
    try:
        with key_file.open("x", encoding="utf-8") as output:
            output.write(secrets.token_urlsafe(64))
        key_file.chmod(0o600)
    except FileExistsError:
        pass
    SECRET_KEY = key_file.read_text(encoding="utf-8").strip()

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("WOL_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [h for h in os.environ.get("WOL_TRUSTED_ORIGINS", "").split(",") if h]
INSTALLED_APPS = ["django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
                  "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles", "wol_app"]
MIDDLEWARE = ["django.middleware.security.SecurityMiddleware", "django.contrib.sessions.middleware.SessionMiddleware",
              "django.middleware.common.CommonMiddleware", "django.middleware.csrf.CsrfViewMiddleware",
              "django.contrib.auth.middleware.AuthenticationMiddleware", "wol_app.auth.OperatorSessionMiddleware",
              "django.contrib.messages.middleware.MessageMiddleware",
              "django.middleware.clickjacking.XFrameOptionsMiddleware"]
ROOT_URLCONF = "wol_docker.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [], "APP_DIRS": True,
              "OPTIONS": {"context_processors": ["django.template.context_processors.request",
               "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages"]}}]
WSGI_APPLICATION = "wol_docker.wsgi.application"
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": DATA_DIR / "db.sqlite3", "OPTIONS": {"timeout": 15, "transaction_mode": "IMMEDIATE"}}}
AUTHENTICATION_BACKENDS = ["wol_app.auth.OperatorBackend"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "ko-kr"
TIME_ZONE = "Asia/Seoul"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = DATA_DIR / "static"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "login"
SESSION_COOKIE_HTTPONLY = True
# Google returns via a top-level GET. Mutating views still require CSRF or the device key.
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Strict"
SESSION_COOKIE_SECURE = os.environ.get("WOL_HTTPS", "0") == "1"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
DATA_UPLOAD_MAX_MEMORY_SIZE = 128 * 1024
WOL_PREVIEW = os.environ.get("WOL_PREVIEW", "0") == "1"

if SESSION_COOKIE_SECURE:
    SESSION_COOKIE_NAME = "__Host-wol-session"
    CSRF_COOKIE_NAME = "__Host-wol-csrf"

# A missing or invalid login configuration must not stop the agent or the scheduler.
WOL_OWNER_ID = os.environ.get("WOL_OWNER_ID", "").strip()
WOL_PASSWORD_LOGIN = os.environ.get("WOL_PASSWORD_LOGIN", "0") == "1"
WOL_GOOGLE_CLIENT_ID = os.environ.get("WOL_GOOGLE_CLIENT_ID", "").strip()
WOL_GOOGLE_CLIENT_SECRET = os.environ.get("WOL_GOOGLE_CLIENT_SECRET", "").strip()
try:
    WOL_GOOGLE_ALLOWED_ACCOUNTS = json.loads(os.environ.get("WOL_GOOGLE_ALLOWED_ACCOUNTS", "{}"))
except ValueError:
    WOL_GOOGLE_ALLOWED_ACCOUNTS = {}
