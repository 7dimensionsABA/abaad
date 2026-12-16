"""
إعدادات منصة أبعاد.
القيم الحساسة تُقرأ من متغيرات البيئة (انظر README.md و .env.example).
"""
import os
import sys
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = os.environ.get("DEBUG", "1") == "1"
if not DEBUG and SECRET_KEY.startswith("dev-only"):
    raise RuntimeError("SECRET_KEY must be set in production")
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp.plugins.otp_static",
    "axes",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.TwoFactorMiddleware",
    "core.middleware.CenterMiddleware",
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"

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
                "core.context.app_context",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# DATABASE_URL أولاً، ثم DB_URL الذي تضيفه Sevalla تلقائياً عند الربط الداخلي بقاعدة البيانات
_db_url = os.environ.get("DATABASE_URL") or os.environ.get("DB_URL")
DATABASES = {
    "default": dj_database_url.parse(_db_url, conn_max_age=600, conn_health_checks=True)
    if _db_url
    else dj_database_url.config(default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}", conn_max_age=600)
}

AUTH_USER_MODEL = "core.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ar"
LANGUAGES = [("ar", "العربية"), ("en", "English")]
TIME_ZONE = "Asia/Riyadh"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage" if not DEBUG else "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "login"
PASSWORD_RESET_TIMEOUT = 60 * 60  # رابط استعادة كلمة المرور صالح لساعة

# أمان الإنتاج
SESSION_COOKIE_AGE = 60 * 60 * 10
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = os.environ.get("SECURE_SSL_REDIRECT", "1") == "1"
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
FORMAT_MODULE_PATH = ["config.formats"]


# ---------------------------------------------------------------- الحماية
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",  # يجب أن يكون الأول
    "django.contrib.auth.backends.ModelBackend",
    "core.backends.PhoneEmailBackend",  # الدخول برقم الجوال أو البريد
]
# قفل الدخول بعد 5 محاولات خاطئة لنفس اسم المستخدم من نفس العنوان لمدة ساعة
from datetime import timedelta  # noqa: E402
AXES_FAILURE_LIMIT = int(os.environ.get("AXES_FAILURE_LIMIT", "5"))
AXES_COOLOFF_TIME = timedelta(hours=1)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = "core/locked.html"
AXES_IPWARE_META_PRECEDENCE_ORDER = ["HTTP_X_FORWARDED_FOR", "REMOTE_ADDR"]

# التحقق الثنائي: إلزامي لهذه الأدوار، واختياري لغيرها
REQUIRE_2FA_ROLES = [r.strip() for r in os.environ.get("REQUIRE_2FA_ROLES", "platform,center_admin,supervisor").split(",") if r.strip()]
OTP_TOTP_ISSUER = "أبعاد"
SESSION_COOKIE_HTTPONLY = True

# طباعة الأخطاء في سجلات الخادم (Runtime logs) حتى يمكن تشخيصها في الإنتاج
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
        "core": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}

# البريد: إذا ضُبط EMAIL_HOST تُرسل دعوات أولياء الأمور تلقائياً، وإلا يفتح برنامج البريد برسالة جاهزة
EMAIL_HOST = os.environ.get("EMAIL_HOST", "").strip()
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587").strip() or "587")
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "").strip()
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "").strip()
if EMAIL_HOST.endswith("gmail.com"):  # كلمة مرور تطبيق Google تُعرض بمسافات، والخادم يريدها بدونها
    EMAIL_HOST_PASSWORD = EMAIL_HOST_PASSWORD.replace(" ", "")
EMAIL_TIMEOUT = 20  # لا تعلق الصفحة إذا لم يرد خادم البريد
# المنفذ 465 يستخدم SSL مباشرة، و587 يستخدم STARTTLS
EMAIL_USE_SSL = os.environ.get("EMAIL_USE_SSL", "1" if EMAIL_PORT == 465 else "0").strip() == "1"
EMAIL_USE_TLS = not EMAIL_USE_SSL and os.environ.get("EMAIL_USE_TLS", "1").strip() == "1"
# بديل عبر HTTPS إذا منعت الاستضافة منافذ SMTP: مفتاح Brevo يكفي
BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "").strip()

# المساعد الذكي (اختياري): بدون المفتاح لا تظهر أزراره
ANTHROPIC_API_KEY = "" if "test" in sys.argv else os.environ.get("ANTHROPIC_API_KEY", "").strip()
AI_MODEL = os.environ.get("AI_MODEL", "claude-sonnet-5-5").strip()
# رابط التطبيق: يظهر في صفحة الدخول ورسائل البريد
APP_URL = os.environ.get("APP_URL", "https://app.abadc.com.sa").strip().rstrip("/")
PLATFORM_NOTIFY_EMAIL = os.environ.get("PLATFORM_NOTIFY_EMAIL", "info@abadc.com.sa")
# روابط شروط الاستخدام وسياسة الخصوصية: تظهر عند خانة الموافقة في صفحة التسجيل
TERMS_URL = os.environ.get("TERMS_URL", "https://www.abadc.com.sa/abaad-terms/").strip()
PRIVACY_URL = os.environ.get("PRIVACY_URL", "https://www.abadc.com.sa/privacy-policy/").strip()
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "").strip() or EMAIL_HOST_USER or "no-reply@abadc.com.sa"
if BREVO_API_KEY and "test" not in sys.argv:
    EMAIL_BACKEND = "core.mail_backends.BrevoBackend"
    EMAIL_HOST = EMAIL_HOST or "api.brevo.com"  # يفعّل الإرسال التلقائي في الصفحات
elif not EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend" if "test" in sys.argv else "django.core.mail.backends.console.EmailBackend"
