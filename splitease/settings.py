"""
Django settings for splitease project (Split Expenses App).

This app is designed for private use among a closed group of friends.
Public self-registration is DISABLED on purpose - only an admin
(superuser / staff) can create accounts, either via the Django admin
site or the `createfriend` management command.
"""

from pathlib import Path
import os

AUTHENTICATION_BACKENDS = [
    'expenses.auth_backends.UsernameOrEmailBackend',
    'django.contrib.auth.backends.ModelBackend',
]

BASE_DIR = Path(__file__).resolve().parent.parent

# -----------------------------------------------------------------------
# SECURITY WARNING: keep the secret key used in production secret!
# In real deployment, load this from an environment variable instead.
# -----------------------------------------------------------------------
SECRET_KEY = os.environ.get(
    'DJANGO_SECRET_KEY',
    'django-insecure-CHANGE-ME-before-deploying-this-anywhere-public'
)

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.environ.get('DJANGO_DEBUG', 'True') == 'True'

ALLOWED_HOSTS = ['127.0.0.1']

# CSRF_TRUSTED_ORIGINS = ['https://blueserver.tail2cf6ba.ts.net']


USE_X_FORWARDED_HOST = True

# 3. If Tailscale handles SSL/HTTPS terminating at the edge (recommended)
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# -----------------------------------------------------------------------
# Applications
# -----------------------------------------------------------------------
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    'webpush',
    # Local apps
    'expenses',
]

MIDDLEWARE = [
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    # Custom middleware: forces login on every page except a small allow-list.
    'expenses.middleware.LoginRequiredMiddleware',
]

ROOT_URLCONF = 'splitease.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'expenses.context_processors.pending_invites',
            ],
        },
    },
]

WSGI_APPLICATION = 'splitease.wsgi.application'
ASGI_APPLICATION = 'splitease.asgi.application'

# -----------------------------------------------------------------------
# Database - SQLite as requested
# -----------------------------------------------------------------------
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# -----------------------------------------------------------------------
# Password validation
# -----------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# -----------------------------------------------------------------------
# Internationalization
# -----------------------------------------------------------------------
LANGUAGE_CODE = 'en-us'
TIME_ZONE = os.environ.get('DJANGO_TIME_ZONE', 'UTC')
USE_I18N = True
USE_TZ = True

# -----------------------------------------------------------------------
# Static files
# -----------------------------------------------------------------------
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

STORAGES = {
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}


DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# -----------------------------------------------------------------------
# Auth / login restrictions
# -----------------------------------------------------------------------
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard'
LOGOUT_REDIRECT_URL = 'login'

# Paths that may be accessed WITHOUT being logged in.
# Everything else in the site is blocked by LoginRequiredMiddleware.
# Note: there is intentionally NO public "signup"/"register" URL.
LOGIN_EXEMPT_URLS = [
    r'^accounts/login/$',
    r'^accounts/password-reset.*',
    r'^accounts/reset/.*$',
    r'^admin/.*$',
    r'^static/.*$',
    r'^join/.*$',
    r'^webpush/.*$', 
]

# Sessions: expire on browser close + after 2 weeks of inactivity max.
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14  # 14 days
SESSION_SAVE_EVERY_REQUEST = True

# -----------------------------------------------------------------------
# Email configuration (Gmail via app password)
# -----------------------------------------------------------------------
# Leave these blank and fill them in with environment variables or Django admin settings
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = 'smtp.gmail.com'
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = "blueprogramming0@gmail.com"
EMAIL_HOST_PASSWORD = "hidden"
DEFAULT_FROM_EMAIL = "SplitEase <blueprogramming0@gmail.com>"

# Password reset token settings
PASSWORD_RESET_TIMEOUT = 3600  # 1 hour

# Lock accounts out after repeated failed logins is out of scope for a
# from-scratch app without extra dependencies, but we do disable inactive
# users from logging in (default Django behaviour) and disable the
# public signup flow entirely, satisfying "only admin can create users".

MESSAGE_TAGS = {}


WEBPUSH_SETTINGS = {
    "VAPID_PUBLIC_KEY": "hidden",
    "VAPID_PRIVATE_KEY": "hidden",
    "VAPID_ADMIN_EMAIL": "blueprogramming0@gmail.com",
    "SERVICE_WORKER_URL": "/webpush/webpush.js"
}

