import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

# BASE_DIR is RAG/rag_project/
BASE_DIR = Path(__file__).resolve().parent.parent

# Load RAG/.env (one level above BASE_DIR)
load_dotenv(BASE_DIR.parent / ".env", encoding="utf-8")


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, "").split(",") if item.strip()]


def _env_set(name: str, default: str, *, fallback_if_blank: bool = True) -> set[str]:
    raw = os.getenv(name)
    if raw is None or (fallback_if_blank and not raw.strip()):
        raw = default
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def _parse_choices(env_val: str) -> list[tuple[str, str]]:
    choices: list[tuple[str, str]] = []
    for item in env_val.split(","):
        item = item.strip()
        if not item:
            continue
        if ":" in item:
            val, label = item.split(":", 1)
            choices.append((val.strip(), label.strip()))
        else:
            choices.append((item, item))
    return choices


# Core Django security settings (fail closed in production)
DEBUG = _env_bool("DJANGO_DEBUG", default=False)

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "").strip()
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-only-insecure-key-do-not-use-in-prod"
    else:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY must be set when DJANGO_DEBUG=False."
        )

ALLOWED_HOSTS = _env_list("DJANGO_ALLOWED_HOSTS") or ["127.0.0.1", "localhost"]

# Document classification & local/cloud routing policy (read by rag_app/rag_service.py)
RAW_SOURCE_TYPES = (
    os.getenv("SOURCE_TYPE_CHOICES", "").strip()
    or "public:一般資料,faq:常見問答,internal:內部資料,restricted:受限資料,confidential:機密資料"
)
SOURCE_TYPE_CHOICES = _parse_choices(RAW_SOURCE_TYPES)
DEFAULT_SOURCE_TYPE = os.getenv("DEFAULT_SOURCE_TYPE", "").strip() or "public"

DEFAULT_SENSITIVE_SOURCE_TYPES = _env_set(
    "DEFAULT_SENSITIVE_SOURCE_TYPES",
    "internal,restricted,confidential",
    fallback_if_blank=True,
)
LOCAL_ONLY_SOURCE_TYPES = _env_set(
    "LOCAL_ONLY_SOURCE_TYPES",
    "internal,restricted,confidential",
    fallback_if_blank=True,
)
# An explicit empty string blocks all cloud routing (fail closed)
CLOUD_ALLOWED_SOURCE_TYPES = _env_set(
    "CLOUD_ALLOWED_SOURCE_TYPES",
    "public,faq",
    fallback_if_blank=False,
)
# Sensitive/local-only classifications always override cloud allowlists
CLOUD_ALLOWED_SOURCE_TYPES -= LOCAL_ONLY_SOURCE_TYPES | DEFAULT_SENSITIVE_SOURCE_TYPES

STRICT_SOURCE_TYPE_VALIDATION = _env_bool(
    "STRICT_SOURCE_TYPE_VALIDATION", default=True
)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rag_app",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "rag_project.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "rag_project.wsgi.application"

# Database configuration (defaults to SQLite; no hardcoded DB passwords)
DB_ENGINE = os.getenv("DB_ENGINE", "sqlite").strip().lower() or "sqlite"
if DB_ENGINE == "postgresql":
    _db_name = os.getenv("DB_NAME", "").strip()
    _db_user = os.getenv("DB_USER", "").strip()
    _db_password = os.getenv("DB_PASSWORD", "")
    if not (_db_name and _db_user and _db_password):
        raise ImproperlyConfigured(
            "DB_NAME, DB_USER, and DB_PASSWORD must be set when DB_ENGINE=postgresql."
        )
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": _db_name,
            "USER": _db_user,
            "PASSWORD": _db_password,
            "HOST": os.getenv("DB_HOST", "127.0.0.1").strip() or "127.0.0.1",
            "PORT": os.getenv("DB_PORT", "5432").strip() or "5432",
        }
    }
elif DB_ENGINE == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
else:
    raise ImproperlyConfigured(
        f"Unsupported DB_ENGINE '{DB_ENGINE}'. Use 'sqlite' or 'postgresql'."
    )

LANGUAGE_CODE = "zh-hant"
TIME_ZONE = "Asia/Hong_Kong"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"] if (BASE_DIR / "static").exists() else []
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

RAG_CONFIG = {
    "LLM_MODE": os.getenv("LLM_MODE", "cloud").strip().lower() or "cloud",
    "EMBEDDING_MODE": os.getenv("EMBEDDING_MODE", "local").strip().lower() or "local",
    "EMBEDDING_DIM": int(os.getenv("EMBEDDING_DIM", "").strip() or "768"),
    "CLOUD_API_KEY": os.getenv("CLOUD_API_KEY", "").strip(),
    "CLOUD_BASE_URL": os.getenv("CLOUD_BASE_URL", "https://openrouter.ai/api/v1").strip(),
    "CLOUD_CHAT_MODEL": os.getenv("CLOUD_CHAT_MODEL", "deepseek/deepseek-v4.1-flash").strip(),
    "CLOUD_EMBED_MODEL": os.getenv("CLOUD_EMBED_MODEL", "text-embedding-3-small").strip(),
    "LOCAL_BASE_URL": os.getenv("LOCAL_BASE_URL", "http://127.0.0.1:11434/v1").strip(),
    "LOCAL_API_KEY": os.getenv("LOCAL_API_KEY", "ollama").strip(),
    "LOCAL_CHAT_MODEL": os.getenv("LOCAL_CHAT_MODEL", "qwen2.5:7b").strip(),
    "LOCAL_EMBED_MODEL": os.getenv("LOCAL_EMBED_MODEL", "nomic-embed-text").strip(),
    "SOURCE_TYPE_CHOICES": SOURCE_TYPE_CHOICES,
    "DEFAULT_SOURCE_TYPE": DEFAULT_SOURCE_TYPE,
    "DEFAULT_SENSITIVE_SOURCE_TYPES": DEFAULT_SENSITIVE_SOURCE_TYPES,
}

# Cross-origin settings: populate explicit origins in .env only when frontend runs on a separate origin.
# Never combine CORS_ALLOW_CREDENTIALS=True with CORS_ALLOW_ALL_ORIGINS=True.
CORS_ALLOWED_ORIGINS = _env_list("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = _env_bool("CORS_ALLOW_CREDENTIALS", default=False)

CSRF_TRUSTED_ORIGINS = _env_list("CSRF_TRUSTED_ORIGINS")

# Enable only in HTTPS production deployments (keep False for local HTTP demos)
if _env_bool("ENABLE_HTTPS_SECURITY", default=False):
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    # Uncomment if deployed behind Nginx or Cloudflare Tunnel terminating TLS:
    # SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
