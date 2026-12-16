
"""
Django settings for config project.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


# SECURITY SETTINGS
# Set DJANGO_SECRET_KEY in the environment for any shared/deployed setup.
# The fallback below is for local development only.
SECRET_KEY = os.environ.get(
    'DJANGO_SECRET_KEY',
    'django-insecure-woxm4zi@-!+%ijt8ek=ao&ok@9*voq45_lg9@pxc0id88)=^l!'
)

# Set DJANGO_DEBUG=False when the system is used by real users.
DEBUG = os.environ.get('DJANGO_DEBUG', 'True') == 'True'


def _env_list(name):
    """Read a comma-separated environment variable as a list."""

    return [
        item.strip()
        for item in os.environ.get(name, '').split(',')
        if item.strip()
    ]


# Hosts this system may be opened from.
ALLOWED_HOSTS = [
    "127.0.0.1",
    "localhost",
    "10.106.77.171",
    "192.168.137.1",
    "desktop-72ndcg3.tail314379.ts.net",
] + _env_list('DJANGO_ALLOWED_HOSTS')


# Full origins trusted for form submissions.
CSRF_TRUSTED_ORIGINS = [
    "http://10.106.77.171:8000",
    "http://192.168.137.1:8000",
    "https://desktop-72ndcg3.tail314379.ts.net",
] + _env_list('DJANGO_CSRF_TRUSTED_ORIGINS')


# APPLICATION DEFINITION
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    'slc_authentication',
    'slc_members',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# DATABASE
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}


# PASSWORD VALIDATION
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# INTERNATIONALIZATION
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Manila'
USE_I18N = True
USE_TZ = True


# STATIC FILES
STATIC_URL = 'static/'

STATICFILES_DIRS = [
    BASE_DIR / 'Static',
]


# EMAIL
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'


# AUTHENTICATION
LOGIN_URL = 'login'


# SESSIONS
# People sign out automatically after 8 hours or when the browser closes.
SESSION_COOKIE_AGE = 8 * 60 * 60
SESSION_EXPIRE_AT_BROWSER_CLOSE = True


# Turn on ONLY when the system is served over HTTPS.
if os.environ.get('DJANGO_SECURE_COOKIES', 'False') == 'True':
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
