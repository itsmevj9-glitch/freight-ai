"""Production settings. Use them by setting this environment variable before starting the server:

    DJANGO_SETTINGS_MODULE=config.settings_production

Everything secret comes from environment variables, never from this file (see .env.example).
It starts from your normal settings.py and only changes what must be different when real people use it."""
import os
from datetime import timedelta

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F401,F403  (start from the development settings)


def env(name, default=None, required=False):
    value = os.environ.get(name, default)
    if required and not value:
        raise ImproperlyConfigured(f'Set the {name} environment variable.')
    return value


def env_bool(name, default):
    return str(os.environ.get(name, default)).lower() in ('1', 'true', 'yes', 'on')


def env_list(name, required=False):
    return [x.strip() for x in (env(name, '', required) or '').split(',') if x.strip()]


# ---- the basics
DEBUG = False
SECRET_KEY = env('SECRET_KEY', required=True)          # long and random; see .env.example for one way to make it
ALLOWED_HOSTS = env_list('ALLOWED_HOSTS', required=True)
CORS_ALLOWED_ORIGINS = env_list('CORS_ALLOWED_ORIGINS', required=True)   # the address the React site is served from
CSRF_TRUSTED_ORIGINS = env_list('CSRF_TRUSTED_ORIGINS')
TIME_ZONE = 'Asia/Kolkata'                             # default dispatch times and alert times are local

# ---- HTTPS (turn off SECURE_SSL_REDIRECT only for a local test without HTTPS)
SECURE_SSL_REDIRECT = env_bool('SECURE_SSL_REDIRECT', True)
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https') if env_bool('BEHIND_PROXY', False) else None
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
# Start with a short HSTS time. Raise it (to 31536000, one year) only once you are sure HTTPS works everywhere.
SECURE_HSTS_SECONDS = int(env('SECURE_HSTS_SECONDS', 3600))
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool('SECURE_HSTS_INCLUDE_SUBDOMAINS', False)
SECURE_HSTS_PRELOAD = env_bool('SECURE_HSTS_PRELOAD', False)      # hard to undo: leave off until you are sure
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'

# ---- database: only override what is given, so this works with your existing settings
_db = DATABASES['default']  # noqa: F405
for key, var in (('NAME', 'DB_NAME'), ('USER', 'DB_USER'), ('PASSWORD', 'DB_PASSWORD'), ('HOST', 'DB_HOST'), ('PORT', 'DB_PORT')):
    if os.environ.get(var):
        _db[key] = os.environ[var]

# ---- login sessions. The React app does not renew tokens yet, so keep a working-day length.
SIMPLE_JWT = {**globals().get('SIMPLE_JWT', {}), 'ACCESS_TOKEN_LIFETIME': timedelta(hours=int(env('ACCESS_TOKEN_HOURS', 8)))}

# ---- email. The app does not send email today, but Django requires a real mailer in production.
MAILERS = {'default': {
    'BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
    'OPTIONS': {'host': env('EMAIL_HOST', 'localhost'), 'port': int(env('EMAIL_PORT', 587)),
                'username': env('EMAIL_USER', ''), 'password': env('EMAIL_PASSWORD', ''),
                'use_tls': env_bool('EMAIL_USE_TLS', True)},
}}

# ---- payments. The demo gateway is refused when DEBUG is off, so online payment stays off until a real gateway is wired in.
PAYMENT_GATEWAY = env('PAYMENT_GATEWAY', 'disabled')
PAYMENT_TOKEN_PERCENT = int(env('PAYMENT_TOKEN_PERCENT', 20))
CANCELLATION_FREE_HOURS = int(env('CANCELLATION_FREE_HOURS', 48))
PAYMENT_TOKEN_DUE_HOURS = int(env('PAYMENT_TOKEN_DUE_HOURS', 48))
PAYMENT_TAX_RATE = env('PAYMENT_TAX_RATE', required=True)         # the rate that really applies to you. There is no safe default
PAYMENT_ONLINE_MAX = int(env('PAYMENT_ONLINE_MAX', 200000))
# Customers are told to send money to this account, so it must be real. The sample details are never used in production.
PAYMENT_BANK_DETAILS = {'account_name': env('BANK_ACCOUNT_NAME', required=True), 'bank': env('BANK_NAME', required=True),
                        'branch': env('BANK_BRANCH', ''), 'account_number': env('BANK_ACCOUNT_NUMBER', required=True),
                        'ifsc': env('BANK_IFSC', required=True), 'note': env('BANK_NOTE', '')}

LOGGING = {'version': 1, 'disable_existing_loggers': False,
           'handlers': {'console': {'class': 'logging.StreamHandler'}},
           'root': {'handlers': ['console'], 'level': env('LOG_LEVEL', 'WARNING')}}
